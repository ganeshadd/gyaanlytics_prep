"""Where the models run: hosted providers, the models themselves, and document search."""
import json
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .. import inference, store
from ..config import get_settings
from ..db import get_db
from ..deps import audit, owner_admin
from ..errors import AppError, not_found
from ..inference import HostedEngine, InferenceError, OllamaEngine, model_status
from ..models import Document, LlmModel, Provider, UsageRecord, User
from ..security import decrypt, encrypt
from ..site import forget as forget_site
from ..site import private_row, save_row

router = APIRouter(prefix="/admin", tags=["Admin"])
settings = get_settings()

NO_THINKING = {"chat_template_kwargs": {"enable_thinking": False}}
PRESETS = [
    {"key": "deepinfra", "name": "DeepInfra", "kind": "openai", "base_url": "https://api.deepinfra.com/v1/openai", "site": "https://deepinfra.com",
     "role": "Main provider", "chat_model": "Qwen/Qwen3.5-9B", "price_in": 0.10, "price_out": 0.15, "embed_model": "Qwen/Qwen3-Embedding-0.6B",
     "extra": NO_THINKING, "privacy_note": "doesn't store questions or answers, and doesn't train on them",
     "about": "Lowest price for Qwen 3.5 9B. Doesn't store requests or train on them. Allows 200 replies at once per model."},
    {"key": "together", "name": "Together AI", "kind": "openai", "base_url": "https://api.together.xyz/v1", "site": "https://www.together.ai",
     "role": "Backup provider", "chat_model": "Qwen/Qwen3.5-9B", "price_in": 0.10, "price_out": 0.15, "embed_model": "",
     "extra": NO_THINKING, "privacy_note": "doesn't store questions or answers when zero data retention is on, and doesn't train on them",
     "about": "Same model and price. New accounts start with zero data retention on. Check it in Organization settings > Privacy."},
    {"key": "openrouter", "name": "OpenRouter", "kind": "openai", "base_url": "https://openrouter.ai/api/v1", "site": "https://openrouter.ai",
     "role": "Optional: one key, many providers", "chat_model": "qwen/qwen3.5-9b", "price_in": 0.10, "price_out": 0.15, "embed_model": "",
     "extra": {"reasoning": {"enabled": False}, "provider": {"zdr": True, "data_collection": "deny"}},
     "privacy_note": "only sends questions to providers that don't store them",
     "about": "Routes to whichever provider is up. Adds a middleman, so the settings here limit it to providers that don't keep data."},
    {"key": "ollama", "name": "Another Ollama server", "kind": "ollama", "base_url": "http://", "site": "",
     "role": "Your own GPU", "chat_model": "qwen3.5:9b", "price_in": 0, "price_out": 0, "embed_model": "nomic-embed-text",
     "extra": {}, "privacy_note": "", "about": "A GPU server you run, such as the kit in deploy/gpu."},
    {"key": "custom", "name": "", "kind": "openai", "base_url": "https://", "site": "",
     "role": "Any OpenAI-compatible service", "chat_model": "", "price_in": 0, "price_out": 0, "embed_model": "",
     "extra": {}, "privacy_note": "", "about": "Fireworks, Groq, a vLLM server or anything else with an OpenAI-style API."},
]
RESERVED = {"model", "messages", "stream", "stream_options", "temperature", "max_tokens"}


def key_hint(enc: str) -> str:
    if not enc:
        return ""
    try:
        key = decrypt(enc)
    except Exception:
        return "unreadable: enter it again"
    return f"ending {key[-4:]}" if len(key) > 8 else "saved"


def provider_out(p: Provider, used: int) -> dict:
    return {"id": p.id, "name": p.name, "kind": p.kind, "base_url": p.base_url, "key": key_hint(p.api_key), "extra": p.extra,
            "privacy_note": p.privacy_note, "is_enabled": p.is_enabled, "models": used}


def check_url(url: str, kind: str) -> str:
    url = url.strip().rstrip("/")
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or u.query or u.fragment:
        raise AppError(422, "bad_url", "Enter the address as https://host/path, without a password or ? in it.")
    local = u.hostname in ("localhost", "127.0.0.1", "::1") or u.hostname.endswith(".internal")
    if kind == "openai" and u.scheme != "https" and not (local and settings.env != "production"):
        raise AppError(422, "bad_url", "Hosted providers must use https, so the key isn't sent in the clear.")
    return url


# ---------- Providers ----------
class NewModel(BaseModel):
    api_model: str = Field(min_length=1, max_length=120, pattern=r"^[\w.:/@+-]+$")
    label: str = Field(min_length=1, max_length=80)
    price_input_usd: float = Field(0, ge=0, le=1000)
    price_output_usd: float = Field(0, ge=0, le=1000)
    context_limit: int = Field(32768, ge=1024, le=1_000_000)


class ProviderIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    kind: str = Field(pattern="^(openai|ollama)$")
    base_url: str = Field(min_length=8, max_length=300)
    api_key: str | None = Field(None, max_length=400)  # empty or missing keeps the saved key
    extra: dict = Field(default_factory=dict)
    privacy_note: str = Field("", max_length=300)
    is_enabled: bool = True
    add_model: NewModel | None = None
    use_for_search: str | None = Field(None, max_length=120, pattern=r"^[\w.:/@+-]+$")

    @field_validator("extra")
    @classmethod
    def small(cls, v: dict) -> dict:
        if len(json.dumps(v)) > 2000:
            raise ValueError("Keep the extra settings under 2,000 characters.")
        if clash := RESERVED & set(v):
            raise ValueError(f"These are set by the app and can't go here: {', '.join(sorted(clash))}")
        return v


@router.get("/providers")
def list_providers(user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    used = dict(db.execute(select(LlmModel.provider_id, func.count()).where(LlmModel.provider_id.is_not(None)).group_by(LlmModel.provider_id)).all())
    rows = db.scalars(select(Provider).order_by(Provider.created_at)).all()
    return {"providers": [provider_out(p, used.get(p.id, 0)) for p in rows], "presets": PRESETS}


@router.put("/providers/{provider_id}")
def save_provider(provider_id: str, body: ProviderIn, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    """Use the id "new" to add one. Optionally adds a model from it, and makes it the document search provider, in the same step."""
    p = None if provider_id == "new" else db.get(Provider, provider_id)
    if not p and provider_id != "new":
        raise not_found("That provider")
    if db.scalar(select(Provider.id).where(func.lower(Provider.name) == body.name.strip().lower(), Provider.id != (p.id if p else ""))):
        raise AppError(409, "taken", "A provider with that name already exists.")
    url = check_url(body.base_url, body.kind)
    new_key = (body.api_key or "").strip()
    if body.kind == "openai" and not new_key and not (p and p.api_key):
        raise AppError(422, "key_needed", "Paste the API key from the provider's dashboard.")
    p = p or Provider()
    p.name, p.kind, p.base_url, p.extra, p.privacy_note, p.is_enabled = body.name.strip(), body.kind, url, body.extra, body.privacy_note.strip(), body.is_enabled
    if new_key:
        p.api_key = encrypt(new_key)
    db.add(p)
    db.flush()
    added = None
    if body.add_model:
        added = add_model(db, p, body.add_model)
    reindex = 0
    if body.use_for_search:
        reindex = set_search(db, p.id, body.use_for_search)
    audit(db, request, user, "provider.saved", "provider", p.id, name=p.name, kind=p.kind, base_url=url, key_changed=bool(new_key),
          enabled=p.is_enabled, model_added=added and added.name, search=body.use_for_search)
    db.commit()
    forget_all()
    return {"id": p.id, "model_id": added.id if added else None, "reindexing": reindex}


def add_model(db: Session, p: Provider, m: NewModel) -> LlmModel:
    name = f"{re.sub(r'[^a-z0-9]+', '-', p.name.lower()).strip('-')}/{m.api_model}".lower()[:80]
    if db.scalar(select(LlmModel.id).where(LlmModel.name == name)):
        raise AppError(409, "taken", f"{m.api_model} from {p.name} is already in the model list.")
    like = db.scalar(select(LlmModel).where(LlmModel.is_default))
    order = (db.scalar(select(func.max(LlmModel.fallback_order))) or 0) + 1
    row = LlmModel(name=name, label=m.label, provider_id=p.id, api_model=m.api_model, price_input_usd=m.price_input_usd,
                   price_output_usd=m.price_output_usd, context_limit=m.context_limit, is_enabled=True, is_default=False, fallback_order=min(order, 99),
                   credits_per_1k_input=like.credits_per_1k_input if like else 1, credits_per_1k_output=like.credits_per_1k_output if like else 4)
    db.add(row)
    db.flush()
    return row


@router.delete("/providers/{provider_id}")
def delete_provider(provider_id: str, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    p = db.get(Provider, provider_id)
    if not p:
        raise not_found("That provider")
    if db.scalar(select(func.count()).select_from(LlmModel).where(LlmModel.provider_id == p.id)):
        raise AppError(409, "in_use", "Remove this provider's models from the list first.")
    if private_row(3).get("provider_id") == p.id:
        raise AppError(409, "in_use", "Document search uses this provider. Choose another one for search first.")
    audit(db, request, user, "provider.deleted", "provider", p.id, name=p.name)
    db.delete(p)
    db.commit()
    forget_all()
    return {"ok": True}


class TestIn(BaseModel):
    model: str = Field("", max_length=120)
    embed_model: str = Field("", max_length=120)


@router.post("/providers/{provider_id}/test")
async def test_provider(provider_id: str, body: TestIn, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    """Asks for a one-word reply, and an embedding if asked, and reports what happened."""
    def load():
        store.limit("provider-test", user.id, 20, 600)
        p = db.get(Provider, provider_id)
        if not p:
            raise not_found("That provider")
        try:
            key = decrypt(p.api_key) if p.api_key else ""
        except Exception:
            raise AppError(409, "key_unreadable", "The saved key can't be read, probably because SECRET_KEY changed. Enter it again.")
        model = body.model or db.scalar(select(LlmModel.api_model).where(LlmModel.provider_id == p.id).order_by(LlmModel.fallback_order).limit(1)) or ""
        return p, key, model
    p, key, model = await run_in_threadpool(load)
    eng = OllamaEngine(p.base_url, key) if p.kind == "ollama" else HostedEngine(p.base_url, key)
    out = {"chat": None, "search": None}
    if model:
        started, reply, last = time.monotonic(), "", None
        try:
            async for piece in eng.chat(model, [{"role": "user", "content": "Reply with the single word: ready"}], 0, 64, 4096, p.extra):
                reply += piece.text
                last = piece if piece.input_tokens is not None else last
            out["chat"] = {"ok": bool(reply.strip()), "model": model, "ms": int((time.monotonic() - started) * 1000), "reply": reply.strip()[:200],
                           "input_tokens": last.input_tokens if last else None, "output_tokens": last.output_tokens if last else None,
                           "thinking": bool(last and last.thinking_tokens), "error": "" if reply.strip() else "The reply was empty."}
        except InferenceError as e:
            out["chat"] = {"ok": False, "model": model, "error": f"It didn't work: {e}."}
    if body.embed_model:
        try:
            vectors = await run_in_threadpool(eng.embed, ["Gross margin is revenue minus cost of goods sold."], False, body.embed_model)
            out["search"] = {"ok": True, "model": body.embed_model, "size": len(vectors[0])}
        except InferenceError as e:
            out["search"] = {"ok": False, "model": body.embed_model, "error": f"It didn't work: {e}."}
    inference.forget()
    return out


# ---------- Models ----------
class ModelIn(BaseModel):
    name: str = Field("", max_length=80, pattern=r"^[\w.:/@+-]*$")
    label: str = Field(min_length=1, max_length=80)
    provider_id: str | None = None
    api_model: str = Field("", max_length=120, pattern=r"^[\w.:/@+-]*$")
    context_limit: int = Field(8192, ge=1024, le=1_000_000)
    credits_per_1k_input: float = Field(1, ge=0, le=1000)
    credits_per_1k_output: float = Field(4, ge=0, le=1000)
    price_input_usd: float = Field(0, ge=0, le=1000)
    price_output_usd: float = Field(0, ge=0, le=1000)
    is_enabled: bool = True
    is_default: bool = False
    fallback_order: int = Field(0, ge=0, le=99)


def month_start() -> datetime:
    t = datetime.now(timezone.utc)
    return t.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


@router.get("/models")
def list_models(user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    rows = db.scalars(select(LlmModel).order_by(LlmModel.is_default.desc(), LlmModel.fallback_order)).all()
    names = {p.id: p.name for p in db.scalars(select(Provider))}
    status = model_status([m.name for m in rows])
    use = {r.model: r for r in db.execute(select(UsageRecord.model, func.count().label("replies"), func.coalesce(func.sum(UsageRecord.input_tokens), 0).label("tin"),
                                                func.coalesce(func.sum(UsageRecord.output_tokens), 0).label("tout"))
                                         .where(UsageRecord.created_at >= month_start()).group_by(UsageRecord.model)).all()}
    out = []
    for m in rows:
        u = use.get(m.name)
        tin, tout = (int(u.tin), int(u.tout)) if u else (0, 0)
        out.append({"id": m.id, **{f: getattr(m, f) for f in ModelIn.model_fields}, "provider": names.get(m.provider_id, ""),
                    "installed": status[m.name][0], "problem": status[m.name][1],
                    "month": {"replies": int(u.replies) if u else 0, "input_tokens": tin, "output_tokens": tout,
                              "cost_usd": round(tin / 1e6 * m.price_input_usd + tout / 1e6 * m.price_output_usd, 6)}})
    return out


@router.put("/models/{model_id}")
def save_model(model_id: str, body: ModelIn, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    """Use the id "new" to add one."""
    m = None if model_id == "new" else db.get(LlmModel, model_id)
    if not m and model_id != "new":
        raise not_found("That model")
    p = db.get(Provider, body.provider_id) if body.provider_id else None
    if body.provider_id and not p:
        raise not_found("That provider")
    name = body.name.strip()
    if p:
        if not body.api_model:
            raise AppError(422, "api_model", "Enter the provider's name for the model, such as Qwen/Qwen3.5-9B.")
        name = name or (m.name if m and m.provider_id == p.id else f"{re.sub(r'[^a-z0-9]+', '-', p.name.lower()).strip('-')}/{body.api_model}".lower()[:80])
    elif not name:
        raise AppError(422, "name", "Enter the model's name in Ollama, such as qwen3.5:9b.")
    if db.scalar(select(LlmModel.id).where(LlmModel.name == name, LlmModel.id != (m.id if m else ""))):
        raise AppError(409, "taken", "That model is already in the list.")
    if m and m.is_default and not (body.is_default and body.is_enabled):
        raise AppError(409, "default_model", "Make another model the default first.")
    if body.is_default:
        db.execute(update(LlmModel).values(is_default=False))
    m = m or LlmModel()
    for k, v in body.model_dump().items():
        setattr(m, k, v)
    m.name, m.api_model = name, body.api_model if p else ""
    db.add(m)
    db.flush()
    audit(db, request, user, "model.saved", "model", m.id, **{**body.model_dump(), "name": name})
    db.commit()
    forget_all()
    return {"id": m.id}


@router.delete("/models/{model_id}")
def delete_model(model_id: str, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    from ..models import AssistantVersion
    m = db.get(LlmModel, model_id)
    if not m:
        raise not_found("That model")
    if m.is_default:
        raise AppError(409, "default_model", "Make another model the default first.")
    if db.scalar(select(func.count()).select_from(AssistantVersion).where(AssistantVersion.model_id == m.id)):
        raise AppError(409, "in_use", "Assistant versions use this model. Switch it off instead.")
    audit(db, request, user, "model.deleted", "model", m.id, name=m.name)
    db.delete(m)
    db.commit()
    forget_all()
    return {"ok": True}


# ---------- Document search ----------
class SearchIn(BaseModel):
    provider_id: str | None = None  # empty: the Ollama server in .env, or demo search
    model: str = Field("", max_length=120, pattern=r"^[\w.:/@+-]*$")


def set_search(db: Session, provider_id: str | None, model: str) -> int:
    """Saves the choice. If it changes the vectors, every ready document is queued to be read again."""
    before = inference.engine.embed_identity()
    save_row(db, 3, {"provider_id": provider_id, "model": model} if provider_id else {})
    db.flush()
    after = f"{provider_id[:8]}_{model}" if provider_id else {"ollama": settings.embedding_model, "hosted": "none"}.get(settings.inference_engine, "demo")
    if after == before:
        return 0
    return db.execute(update(Document).where(Document.status.in_(("ready", "queued"))).values(status="queued", attempts=0)).rowcount or 0


@router.get("/search")
def read_search(user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    row = private_row(3)
    waiting = db.scalar(select(func.count()).select_from(Document).where(Document.status.in_(("queued", "processing"))))
    local = settings.embedding_model if settings.inference_engine == "ollama" else ""
    return {"provider_id": row.get("provider_id"), "model": row.get("model", ""), "local_model": local, "waiting": waiting, "engine": settings.inference_engine}


@router.put("/search")
async def write_search(body: SearchIn, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    if body.provider_id:
        p = await run_in_threadpool(db.get, Provider, body.provider_id)
        if not p:
            raise not_found("That provider")
        if not body.model:
            raise AppError(422, "model", "Enter the embedding model's name, such as Qwen/Qwen3-Embedding-0.6B.")
        key = decrypt(p.api_key) if p.api_key else ""
        eng = OllamaEngine(p.base_url, key) if p.kind == "ollama" else HostedEngine(p.base_url, key)
        try:
            await run_in_threadpool(eng.embed, ["A test sentence."], False, body.model)
        except InferenceError as e:
            raise AppError(422, "search_failed", f"{p.name} couldn't make embeddings with {body.model}: {e}. Nothing was changed.")

    def save():
        n = set_search(db, body.provider_id, body.model if body.provider_id else "")
        audit(db, request, user, "search.changed", "settings", "search", provider_id=body.provider_id, model=body.model, reindexing=n)
        db.commit()
        return n
    n = await run_in_threadpool(save)
    forget_all()
    return {"reindexing": n}


@router.post("/search/reindex")
def reindex(request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    n = db.execute(update(Document).where(Document.status == "ready").values(status="queued", attempts=0)).rowcount or 0
    audit(db, request, user, "search.reindexed", "settings", "search", documents=n)
    db.commit()
    return {"reindexing": n}


def forget_all():
    forget_site()
    inference.forget()
