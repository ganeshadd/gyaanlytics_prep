"""Documents: validate, extract, chunk, embed, search."""
import io
import multiprocessing as mp
import re
import threading
import time
import zipfile
from contextlib import nullcontext
from datetime import timedelta
from pathlib import PurePath

from qdrant_client import QdrantClient
from qdrant_client import models as qm
from qdrant_client.http.exceptions import ApiException, UnexpectedResponse
from sqlalchemy import delete, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .access import visible_documents
from .config import get_settings
from .db import SessionLocal
from .errors import AppError
from .extract import Unreadable, child
from .inference import ModelUnavailable, engine
from .models import Document, DocumentChunk, KnowledgeBase, User, now
from .storage import storage

settings = get_settings()
ZIPPED = {"docx": "word/document.xml", "pptx": "ppt/presentation.xml", "xlsx": "xl/workbook.xml"}
INDEX_ERRORS = (ApiException, OSError)
KINDS = {"pdf", "txt", "md", *ZIPPED}


def clean_filename(name: str) -> str:
    name = PurePath((name or "document").replace("\\", "/")).name
    return re.sub(r"[\x00-\x1f\x7f<>\"|?*:\u202a-\u202e\u2066-\u2069]", "", name).strip(". ")[:200] or "document"


def check_upload(filename: str, data: bytes) -> str:
    """Trust the bytes, not the file name or the browser's content type."""
    kind = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if kind not in KINDS:
        raise AppError(415, "file_type", "That file type isn't supported. Use PDF, DOCX, PPTX, XLSX, TXT or MD.")
    if not data.strip():
        raise AppError(422, "empty_file", "That file is empty.")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise AppError(413, "file_size", f"That file is larger than {settings.max_upload_mb} MB.")
    wrong = AppError(415, "file_mismatch", f"This file isn't a valid {kind.upper()}. Export it again and retry.")
    if kind == "pdf" and b"%PDF-" not in data[:1024]:
        raise wrong
    if kind in ZIPPED:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                infos = z.infolist()
                if ZIPPED[kind] not in z.namelist():
                    raise wrong
                if len(infos) > 10000 or sum(i.file_size for i in infos) > 250 * 1024 * 1024:
                    raise AppError(413, "file_size", "That file expands to more than we can process. Split it and retry.")
        except zipfile.BadZipFile:
            raise wrong
    if kind in ("txt", "md"):
        if b"\x00" in data[:8192]:
            raise wrong
    return kind


def extract_safely(kind, data):
    ctx = mp.get_context("spawn")
    ours, theirs = ctx.Pipe()
    p = ctx.Process(target=child, args=(theirs, kind, data, settings.max_document_pages), daemon=True)
    p.start()
    theirs.close()
    try:
        if not ours.poll(150):
            raise Unreadable("This file took too long to read. Split it into smaller files.")
        state, value = ours.recv()
    except EOFError:
        raise Unreadable("This file needs too much memory to read. Split it into smaller files.")
    finally:
        p.kill()
        p.join()
    if state != "ok":
        raise Unreadable(value)
    return value


def chunk(parts, size=1100, overlap=150) -> list[tuple[str, str]]:
    out = []
    for location, text in parts:
        text = re.sub(r"[ \t\u00a0]+", " ", text.replace("\x00", ""))
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        start = 0
        while start < len(text):
            end = min(start + size, len(text))
            if end < len(text):
                cut = max(text.rfind("\n", start + size // 2, end), text.rfind(". ", start + size // 2, end) + 1)
                end = cut if cut > start else end
            piece = text[start:end].strip()
            if piece:
                out.append((location, piece))
            if end >= len(text):
                break
            start = max(end - overlap, start + 1)
            space = text.find(" ", start, end)  # begin on a whole word
            start = space + 1 if space > 0 else start
    return out


class VectorIndex:
    def __init__(self):
        memory = settings.qdrant_url == ":memory:"
        self.client = QdrantClient(":memory:") if memory else QdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key or None, timeout=30, check_compatibility=False)
        self.lock = threading.Lock() if memory else nullcontext()

    def _name(self, dim: int) -> str:
        # Vectors from different models can't be compared, so each model has its own collection.
        return re.sub(r"\W+", "_", f"chunks_{engine.embed_identity()}_{dim}")

    def add(self, owner: str, document_id: str, ids: list[str], vectors):
        name = self._name(len(vectors[0]))
        with self.lock:
            if not self.client.collection_exists(name):
                try:
                    self.client.create_collection(name, vectors_config=qm.VectorParams(size=len(vectors[0]), distance=qm.Distance.COSINE))
                except UnexpectedResponse:  # another worker created it a moment ago
                    if not self.client.collection_exists(name):
                        raise
                if settings.qdrant_url != ":memory:":
                    for field in ("owner", "document_id"):
                        self.client.create_payload_index(name, field, qm.PayloadSchemaType.KEYWORD)
            self.client.upsert(name, [qm.PointStruct(id=i, vector=v, payload={"owner": owner, "document_id": document_id}) for i, v in zip(ids, vectors)], wait=True)

    def search(self, vector, owners: list[str], document_ids: list[str], top=6) -> list[tuple[str, float]]:
        only = qm.Filter(must=[qm.FieldCondition(key="owner", match=qm.MatchAny(any=owners)), qm.FieldCondition(key="document_id", match=qm.MatchAny(any=document_ids))])
        name = self._name(len(vector))
        with self.lock:
            if not self.client.collection_exists(name):
                return []
            return [(str(p.id), p.score) for p in self.client.query_points(name, query=vector, query_filter=only, limit=top).points]

    def remove(self, document_id: str):
        only = qm.Filter(must=[qm.FieldCondition(key="document_id", match=qm.MatchValue(value=document_id))])
        with self.lock:
            for c in self.client.get_collections().collections:
                if c.name.startswith("chunks_"):
                    self.client.delete(c.name, points_selector=qm.FilterSelector(filter=only), wait=True)

    def healthy(self) -> bool:
        try:
            self.client.get_collections()
            return True
        except INDEX_ERRORS:
            return False


index = VectorIndex()


def owner_key(doc: Document) -> str:
    return f"u:{doc.user_id}" if doc.user_id else f"o:{doc.organization_id}" if doc.organization_id else "platform"


def process_next() -> bool:
    """Claim one queued document and process it. Several workers can run side by side."""
    with SessionLocal() as db:
        db.execute(update(Document).where(Document.status == "processing", Document.started_at < now() - timedelta(minutes=15)).values(status="queued"))
        doc = db.scalar(select(Document).where(Document.status == "queued").order_by(Document.created_at).limit(1).with_for_update(skip_locked=True))
        if not doc:
            db.commit()
            return False
        if doc.attempts >= 3:
            doc.status, doc.error = "failed", "Processing failed three times. Delete this file and upload it again."
            db.commit()
            return True
        doc.status, doc.started_at, doc.attempts = "processing", now(), doc.attempts + 1
        db.commit()
        doc_id = doc.id
        try:
            parts = extract_safely(doc.kind, storage.get(doc.storage_key))
            pieces = chunk(parts)
            if not pieces:
                raise Unreadable("No text found. If this is a scan, run it through OCR first.")
            db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
            rows = [DocumentChunk(document_id=doc.id, position=i, location=loc, content=text) for i, (loc, text) in enumerate(pieces)]
            db.add_all(rows)
            db.flush()
            index.remove(doc.id)
            for i in range(0, len(rows), 32):
                batch = rows[i:i + 32]
                index.add(owner_key(doc), doc.id, [r.id for r in batch], engine.embed([r.content for r in batch]))
            doc.status, doc.error, doc.pages, doc.chunk_count = "ready", None, len(parts), len(rows)
            db.commit()
        except Unreadable as e:
            db.rollback()
            doc.status, doc.error = "failed", str(e)[:300]
            db.commit()
        except (ModelUnavailable, *INDEX_ERRORS):
            db.rollback()
            doc.status = "queued"  # a service is down; attempts limits the retries
            db.commit()
            time.sleep(0 if settings.env == "test" else 5 * doc.attempts)
        except SQLAlchemyError:
            db.rollback()  # deleted while being read, or the database went away; a stale claim is retried later
        # The owner may have deleted the document while it was being indexed.
        db.expire_all()
        if not db.scalar(select(Document.id).where(Document.id == doc_id)):
            index.remove(doc_id)
        return True


def delete_document(db: Session, doc: Document):
    """Vectors and file go first. If either fails, the record stays so deletion can be retried."""
    try:
        index.remove(doc.id)
        storage.delete(doc.storage_key)
    except INDEX_ERRORS:
        raise AppError(503, "delete_failed", "We couldn't delete this file completely. Try again in a minute.")
    db.delete(doc)


def retrieve(db: Session, user: User, question: str, document_ids: list[str], knowledge_base_id: str | None) -> list[dict]:
    allowed = {d.id: d for d in db.scalars(visible_documents(db, user).where(Document.id.in_(document_ids), Document.status == "ready"))} if document_ids else {}
    if knowledge_base_id:
        # Attached to an assistant by a platform administrator, so it must be platform content.
        kb = db.get(KnowledgeBase, knowledge_base_id)
        if kb and not kb.user_id and not kb.organization_id:
            allowed |= {d.id: d for d in db.scalars(select(Document).where(Document.knowledge_base_id == kb.id, Document.status == "ready"))}
    if not allowed:
        return []
    try:
        hits = index.search(engine.embed([question], query=True)[0], sorted({owner_key(d) for d in allowed.values()}), list(allowed))
    except (ModelUnavailable, *INDEX_ERRORS):
        raise AppError(503, "search_unavailable", "Document search isn't available right now. Your credits were not used. Try again shortly.")
    chunks = {c.id: c for c in db.scalars(select(DocumentChunk).where(DocumentChunk.id.in_([h[0] for h in hits])))}
    out = []
    for chunk_id, score in hits:
        c = chunks.get(chunk_id)
        if c and c.document_id in allowed and score > 0.08:  # checked again here, not only in the vector filter
            out.append({"n": len(out) + 1, "document_id": c.document_id, "document": allowed[c.document_id].filename,
                        "location": c.location, "text": c.content, "platform": owner_key(allowed[c.document_id]) == "platform"})
    return out
