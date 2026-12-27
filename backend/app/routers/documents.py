import uuid

from fastapi import APIRouter, Depends, Form, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import store
from ..access import current_subscription, get_wallet, visible_documents
from ..config import get_settings
from ..db import get_db
from ..deps import audit, current_user, org_access, owner_admin
from ..errors import AppError, not_found
from ..models import Document, KnowledgeBase, Membership, User
from ..rag import check_upload, clean_filename, delete_document
from ..storage import storage

router = APIRouter(tags=["Documents"])
settings = get_settings()


def out(d: Document) -> dict:
    return {"id": d.id, "filename": d.filename, "kind": d.kind, "size_bytes": d.size_bytes, "status": d.status, "error": d.error, "pages": d.pages,
            "collection_id": d.knowledge_base_id, "organization_id": d.organization_id, "created_at": d.created_at}


def quota(db: Session, user_id=None, org_id=None) -> dict:
    sub = current_subscription(db, user_id, org_id)
    where = Document.user_id == user_id if user_id else Document.organization_id == org_id
    count, size = db.execute(select(func.count(), func.coalesce(func.sum(Document.size_bytes), 0)).where(where)).one()
    return {"used": count, "max": sub.plan.max_documents if sub else 0, "used_bytes": int(size), "max_bytes": (sub.plan.storage_mb if sub else 0) * 1024 * 1024}


@router.get("/documents")
def documents(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(visible_documents(db, user).order_by(Document.created_at.desc()))
    org_ids = list(db.scalars(select(Membership.organization_id).where(Membership.user_id == user.id)))
    collections = db.scalars(select(KnowledgeBase).where(or_(KnowledgeBase.user_id == user.id, KnowledgeBase.organization_id.in_(org_ids))).order_by(KnowledgeBase.name))
    return {"documents": [out(d) for d in rows], "quota": quota(db, user_id=user.id), "max_upload_mb": settings.max_upload_mb,
            "collections": [{"id": k.id, "name": k.name, "organization_id": k.organization_id} for k in collections]}


@router.post("/documents/upload", status_code=201)
async def upload(request: Request, file: UploadFile, organization_id: str = Form(""), collection_id: str = Form(""),
                 user: User = Depends(current_user), db: Session = Depends(get_db)):
    # Read in pieces and stop early: the declared size can't be trusted.
    data = bytearray()
    while part := await file.read(1024 * 1024):
        data += part
        if len(data) > settings.max_upload_mb * 1024 * 1024:
            raise AppError(413, "file_size", f"That file is larger than {settings.max_upload_mb} MB.")
    from fastapi.concurrency import run_in_threadpool
    return await run_in_threadpool(_save, db, request, user, clean_filename(file.filename or ""), bytes(data), organization_id, collection_id)


def _save(db, request, user, filename, data, organization_id, collection_id):
    store.limit("upload", user.id, 40, 3600)
    owner = {"organization_id": organization_id} if organization_id else {"user_id": user.id}
    if organization_id:
        org_access(db, user, organization_id, "admin", "trainer")
    if collection_id:
        kb = db.get(KnowledgeBase, collection_id)
        if not kb or (kb.organization_id != organization_id if organization_id else kb.user_id != user.id):
            raise not_found("That collection")
    get_wallet(db, None if organization_id else user.id, organization_id or None, lock=True)  # one upload at a time per owner, so quotas hold
    q = quota(db, None if organization_id else user.id, organization_id or None)
    if q["max"] == 0:
        raise AppError(402, "plan_required", "Your plan doesn't include documents. Upgrade to upload your own.")
    if q["used"] >= q["max"]:
        raise AppError(409, "document_quota", f"You've reached the limit of {q['max']} documents. Delete one, or upgrade.")
    if q["used_bytes"] + len(data) > q["max_bytes"]:
        raise AppError(409, "storage_quota", "You don't have enough storage left for this file. Delete something, or upgrade.")
    return out(store_document(db, request, user, filename, data, collection_id or None, owner))


def store_document(db, request, user, filename, data, collection_id, owner) -> Document:
    kind = check_upload(filename, data)
    doc = Document(filename=filename, kind=kind, size_bytes=len(data), storage_key=f"documents/{uuid.uuid4().hex}", uploaded_by=user.id, knowledge_base_id=collection_id, **owner)
    storage.put(doc.storage_key, data)
    db.add(doc)
    if not owner.get("user_id"):
        audit(db, request, user, "document.uploaded", "document", filename, org_id=owner.get("organization_id"))
    db.commit()
    return doc


@router.delete("/documents/{document_id}")
def delete(document_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    doc = db.scalar(visible_documents(db, user).where(Document.id == document_id))
    if not doc:
        raise not_found("That document")
    if doc.organization_id:
        org_access(db, user, doc.organization_id, "admin", "trainer")
        audit(db, request, user, "document.deleted", "document", doc.filename, org_id=doc.organization_id)
    delete_document(db, doc)
    db.commit()
    return {"ok": True}


class CollectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    organization_id: str | None = Field(None, max_length=36)


class MoveIn(BaseModel):
    collection_id: str | None = Field(None, max_length=36)


@router.post("/collections", status_code=201)
def create_collection(body: CollectionIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.organization_id:
        org_access(db, user, body.organization_id, "admin", "trainer")
    kb = KnowledgeBase(name=body.name.strip(), user_id=None if body.organization_id else user.id, organization_id=body.organization_id)
    db.add(kb)
    db.commit()
    return {"id": kb.id, "name": kb.name}


def editable_collection(db, user, collection_id) -> KnowledgeBase:
    kb = db.get(KnowledgeBase, collection_id)
    if kb and kb.organization_id:
        org_access(db, user, kb.organization_id, "admin", "trainer")
        return kb
    if not kb or kb.user_id != user.id:
        raise not_found("That collection")
    return kb


@router.delete("/collections/{collection_id}")
def delete_collection(collection_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(editable_collection(db, user, collection_id))  # its documents stay
    db.commit()
    return {"ok": True}


@router.patch("/documents/{document_id}")
def move(document_id: str, body: MoveIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    doc = db.scalar(visible_documents(db, user).where(Document.id == document_id))
    if not doc:
        raise not_found("That document")
    if doc.organization_id:
        org_access(db, user, doc.organization_id, "admin", "trainer")
    if body.collection_id:
        kb = editable_collection(db, user, body.collection_id)
        if (kb.user_id, kb.organization_id) != (doc.user_id, doc.organization_id):
            raise not_found("That collection")
    doc.knowledge_base_id = body.collection_id
    db.commit()
    return out(doc)


# ---------- platform knowledge, attached to assistants ----------
@router.get("/admin/knowledge", tags=["Admin"])
def knowledge(user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    kbs = db.scalars(select(KnowledgeBase).where(KnowledgeBase.user_id.is_(None), KnowledgeBase.organization_id.is_(None)).order_by(KnowledgeBase.name)).all()
    docs = db.scalars(select(Document).where(Document.user_id.is_(None), Document.organization_id.is_(None))).all()
    return [{"id": k.id, "name": k.name, "documents": [out(d) for d in docs if d.knowledge_base_id == k.id]} for k in kbs]


@router.post("/admin/knowledge", status_code=201, tags=["Admin"])
def create_knowledge(body: CollectionIn, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    kb = KnowledgeBase(name=body.name.strip())
    db.add(kb)
    db.flush()
    audit(db, request, user, "knowledge.created", "knowledge_base", kb.id, name=kb.name)
    db.commit()
    return {"id": kb.id, "name": kb.name}


@router.post("/admin/knowledge/{kb_id}/documents", status_code=201, tags=["Admin"])
def upload_knowledge(kb_id: str, request: Request, file: UploadFile, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    kb = db.get(KnowledgeBase, kb_id)
    if not kb or kb.user_id or kb.organization_id:
        raise not_found("That knowledge base")
    data = file.file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    return out(store_document(db, request, user, clean_filename(file.filename or ""), data, kb.id, {}))


@router.delete("/admin/knowledge/documents/{document_id}", tags=["Admin"])
def delete_knowledge(document_id: str, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    doc = db.get(Document, document_id)
    if not doc or doc.user_id or doc.organization_id:
        raise not_found("That document")
    audit(db, request, user, "document.deleted", "document", doc.filename)
    delete_document(db, doc)
    db.commit()
    return {"ok": True}
