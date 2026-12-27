import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from .. import billing, store
from ..access import LIVE
from ..config import get_settings
from ..db import get_db
from ..deps import audit, owner_admin, platform_admin, staff
from ..errors import AppError, not_found
from ..guard import LeakGuard
from ..inference import InferenceError, demo_active, engine, engine_label, model_health
from ..mailcfg import MailIn as MailBody
from ..models import (
    Assistant,
    AssistantVersion,
    AuditLog,
    Conversation,
    KnowledgeBase,
    LlmModel,
    Message,
    Organization,
    Payment,
    Plan,
    Report,
    Subscription,
    UsageRecord,
    User,
    Wallet,
    now,
)
from ..rag import index
from ..security import prompt_canary
from ..site import Site, forget, get_site, save_site
from .billing import plan_out

router = APIRouter(prefix="/admin", tags=["Admin"])
settings = get_settings()
log = logging.getLogger("gyaan.admin")


@router.get("/dashboard")
def dashboard(days: int = Query(30, ge=7, le=90), user: User = Depends(platform_admin), db: Session = Depends(get_db)):
    t = now()
    since = t - timedelta(days=days)
    paid = (Subscription.status.in_(LIVE), Subscription.period_end.is_not(None), Subscription.source == "payment")
    recent = UsageRecord.created_at >= since
    failed = func.coalesce(func.sum(case((UsageRecord.outcome == "failed", 1), else_=0)), 0)
    day = func.date(func.timezone("Asia/Kolkata", UsageRecord.created_at))

    def count(query):
        return db.scalar(select(func.count()).select_from(query.subquery()))

    def breakdown(label, model, on):
        q = select(label, func.count(), func.coalesce(func.sum(UsageRecord.credits), 0)).select_from(UsageRecord)
        if model is not None:
            q = q.join(model, on)
        return [{"name": n, "replies": c, "credits": int(cr)} for n, c, cr in db.execute(q.where(recent, label != "").group_by(label).order_by(func.count().desc()).limit(10))]

    # What people actually paid for the current period, after coupons and upgrade credit.
    last_paid = (select(Payment.amount_paise).where(Payment.subscription_id == Subscription.id, Payment.status == "paid")
                 .order_by(Payment.paid_at.desc()).limit(1).correlate(Subscription).scalar_subquery())
    mrr = db.scalar(select(func.coalesce(func.sum(func.coalesce(last_paid, Plan.price_paise) / Plan.period_months), 0)).select_from(Subscription)
                    .join(Plan, Plan.id == Subscription.plan_id).where(*paid))
    total, bad, p50, p95, queue = db.execute(select(
        func.count(), failed, func.percentile_cont(0.5).within_group(UsageRecord.first_token_ms),
        func.percentile_cont(0.95).within_group(UsageRecord.duration_ms), func.percentile_cont(0.95).within_group(UsageRecord.queue_ms)).where(recent)).one()
    daily = db.execute(select(day, func.count(), func.count(func.distinct(UsageRecord.user_id)), failed).where(recent).group_by(day).order_by(day))
    return {
        "days": days,
        "users": count(select(User.id).where(User.status != "deleted")),
        "new_users": count(select(User.id).where(User.created_at >= since, User.status != "deleted")),
        "paying": count(select(Subscription.id).where(*paid, Subscription.user_id.is_not(None))),
        "paying_organizations": count(select(Subscription.id).where(*paid, Subscription.organization_id.is_not(None))),
        "expiring": count(select(Subscription.id).where(*paid, Subscription.period_end < t + timedelta(days=7))),
        "organizations": count(select(Organization.id)),
        "open_reports": count(select(Report.id).where(Report.status == "open")),
        "mrr_paise": int(mrr), "requests": total, "failed": int(bad), "first_token_p50_ms": p50, "duration_p95_ms": p95, "queue_p95_ms": queue,
        "daily": [{"day": str(d), "replies": n, "people": u, "failed": int(f)} for d, n, u, f in daily],
        "assistants": breakdown(Assistant.name, Assistant, Assistant.id == UsageRecord.assistant_id),
        "by_organization": breakdown(Organization.name, Organization, Organization.id == UsageRecord.organization_id),
        "plans": breakdown(Plan.name, Plan, Plan.code == UsageRecord.plan_code),
        "models": breakdown(UsageRecord.model, None, None),
    }


@router.get("/health")
def health(user: User = Depends(platform_admin), db: Session = Depends(get_db)):
    names = list(db.scalars(select(LlmModel.name).where(LlmModel.is_enabled)))
    return {"engine": "demo" if demo_active() else engine_label(), "queue": store.queue_state(), "models": model_health(names), "search": index.healthy(),
            "worker": store.r.get("worker:beat") is not None,
            "gpu": store.r.hgetall("gpu:latest") or None}  # refreshed by the worker; disappears if readings stop


# ---------- People ----------
# The person page and its actions are in admin_people.py.
@router.get("/users")
def users(q: str = Query("", max_length=100), user: User = Depends(staff("people.view")), db: Session = Depends(get_db)):
    query = select(User).where(User.status != "deleted")
    if q.strip():
        query = query.where(or_(User.email.icontains(q.strip(), autoescape=True), User.name.icontains(q.strip(), autoescape=True)))
    rows = db.scalars(query.order_by(User.created_at.desc()).limit(100)).all()
    ids = [u.id for u in rows]
    subs = {s.user_id: s for s in db.scalars(select(Subscription).where(Subscription.user_id.in_(ids), Subscription.status.in_((*LIVE, "suspended"))).order_by(Subscription.created_at))}
    wallets = {w.user_id: w.balance for w in db.scalars(select(Wallet).where(Wallet.user_id.in_(ids)))}
    out = []
    for u in rows:
        s = subs.get(u.id)
        out.append({"id": u.id, "name": u.name, "email": u.email, "status": u.status, "verified": bool(u.email_verified_at), "admin": u.is_platform_admin,
                    "created_at": u.created_at, "plan": s.plan.name if s else None, "plan_status": s.status if s else None,
                    "period_end": s.period_end if s else None, "balance": wallets.get(u.id, 0)})
    return out


@router.get("/payments")
def payments(user: User = Depends(staff("payments")), db: Session = Depends(get_db)):
    rows = db.execute(select(Payment, Plan.name, User.email, Organization.name).join(Plan, Plan.id == Payment.plan_id)
                      .outerjoin(User, User.id == Payment.user_id).outerjoin(Organization, Organization.id == Payment.organization_id)
                      .order_by(Payment.created_at.desc()).limit(100))
    return [{"id": p.id, "plan": plan, "who": org or email or "Deleted account", "amount_paise": p.amount_paise, "status": p.status,
             "provider_payment_id": p.provider_payment_id, "provider": p.provider, "reference": p.reference, "failure_reason": p.failure_reason,
             "created_at": p.created_at} for p, plan, email, org in rows]


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


@router.post("/payments/{payment_id}/refund")
def refund(payment_id: str, body: ReasonIn, request: Request, user: User = Depends(staff("payments")), db: Session = Depends(get_db)):
    p = db.get(Payment, payment_id)
    if not p or p.status != "paid":
        raise AppError(409, "not_refundable", "Only a completed payment can be refunded.")
    if p.provider == "link":
        # Paid outside Razorpay, so the money goes back the same way, by hand. This records it and ends the plan.
        billing.mark_refunded(db, p, manual=True)
        audit(db, request, user, "payment.refunded_manually", "payment", p.id, reason=body.reason)
        db.commit()
        return {"ok": True, "manual": True}
    audit(db, request, user, "payment.refund_requested", "payment", p.id, reason=body.reason)
    db.commit()
    billing.request_refund(p)
    if p.provider == "sandbox" and not settings.is_prod:
        from .dev import deliver
        deliver(db, {"event": "refund.processed", "payload": {"refund": {"entity": {"payment_id": p.provider_payment_id, "amount": p.amount_paise}}}})
    return {"ok": True}


# ---------- Assistants and their protected prompts ----------
class AssistantIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    subject: str = Field(min_length=1, max_length=60)
    description: str = Field(min_length=1, max_length=300)
    audience: str = Field("", max_length=120)
    features: list[str] = Field([], max_length=6)
    starters: list[str] = Field([], max_length=6)
    cover: str = Field("indigo", pattern="^(indigo|marigold|bottle|teal|brick|plum|slate|rose)$")
    min_tier: int = Field(0, ge=0, le=9)
    is_available: bool = True


class NewAssistant(AssistantIn):
    slug: str = Field(pattern="^[a-z0-9-]{2,60}$")
    system_prompt: str | None = Field(None, min_length=20, max_length=20000)
    publish: bool = False


class VersionIn(BaseModel):
    system_prompt: str = Field(min_length=20, max_length=20000)
    model_id: str | None = Field(None, max_length=36)
    temperature: float = Field(0.4, ge=0, le=1.5)
    max_output_tokens: int = Field(900, ge=100, le=4000)
    context_tokens: int = Field(6000, ge=1000, le=128000)
    knowledge_base_id: str | None = Field(None, max_length=36)
    note: str = Field(min_length=3, max_length=300)


class TryIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


def get_assistant(db, assistant_id) -> Assistant:
    a = db.get(Assistant, assistant_id)
    if not a:
        raise not_found("That assistant")
    return a


def get_version(db, assistant_id, version_id) -> AssistantVersion:
    v = db.get(AssistantVersion, version_id)
    if not v or v.assistant_id != assistant_id:
        raise not_found("That version")
    return v


def version_out(v: AssistantVersion, live: str | None) -> dict:
    """Without the prompt. Reading the prompt goes through `reveal`, which is recorded."""
    return {"id": v.id, "number": v.number, "note": v.note, "created_at": v.created_at, "live": v.id == live, "model_id": v.model_id, "temperature": v.temperature,
            "max_output_tokens": v.max_output_tokens, "context_tokens": v.context_tokens, "knowledge_base_id": v.knowledge_base_id}


@router.get("/assistants")
def list_assistants(user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    versions: dict[str, list] = {}
    for v in db.scalars(select(AssistantVersion).order_by(AssistantVersion.number.desc())):
        versions.setdefault(v.assistant_id, []).append(v)
    votes: dict[tuple[str, str], int] = {(a, f): n for a, f, n in db.execute(
        select(Conversation.assistant_id, Message.feedback, func.count()).join(Message, Message.conversation_id == Conversation.id)
        .where(Message.feedback.is_not(None)).group_by(Conversation.assistant_id, Message.feedback))}
    return [{"id": a.id, "slug": a.slug, **{f: getattr(a, f) for f in AssistantIn.model_fields}, "published_version_id": a.published_version_id, "archived": bool(a.archived_at), "kind": a.kind,
             "up": votes.get((a.id, "up"), 0), "down": votes.get((a.id, "down"), 0),
             "versions": [version_out(v, a.published_version_id) for v in versions.get(a.id, [])]} for a in db.scalars(select(Assistant).order_by(Assistant.position))]


@router.post("/assistants", status_code=201)
def create_assistant(body: NewAssistant, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    if db.scalar(select(Assistant.id).where(Assistant.slug == body.slug)):
        raise AppError(409, "taken", "Another assistant already uses that address.")
    fields = body.model_dump(exclude={"system_prompt", "publish"})
    a = Assistant(**fields, position=(db.scalar(select(func.max(Assistant.position))) or 0) + 1)
    db.add(a)
    db.flush()
    if body.system_prompt:
        v = AssistantVersion(assistant_id=a.id, number=1, system_prompt=body.system_prompt, created_by=user.id, note="First version")
        db.add(v)
        db.flush()
        if body.publish:
            a.published_version_id = v.id
    audit(db, request, user, "assistant.created", "assistant", a.id, name=a.name, published=bool(a.published_version_id))
    db.commit()
    return {"id": a.id}


@router.post("/assistants/{assistant_id}/duplicate", status_code=201)
def duplicate(assistant_id: str, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    """A copy to adapt, switched off until it's published. Its instructions start from the live version."""
    a = get_assistant(db, assistant_id)
    slug, n = f"{a.slug[:52]}-copy", 2
    while db.scalar(select(Assistant.id).where(Assistant.slug == slug)):
        slug, n = f"{a.slug[:52]}-copy{n}", n + 1
    fields = {f: getattr(a, f) for f in AssistantIn.model_fields} | {"name": f"Copy of {a.name}"[:80], "is_available": False}
    copy = Assistant(**fields, slug=slug, kind=a.kind, position=(db.scalar(select(func.max(Assistant.position))) or 0) + 1)
    db.add(copy)
    db.flush()
    source = db.get(AssistantVersion, a.published_version_id) if a.published_version_id else db.scalar(
        select(AssistantVersion).where(AssistantVersion.assistant_id == a.id).order_by(AssistantVersion.number.desc()).limit(1))
    if source:
        db.add(AssistantVersion(assistant_id=copy.id, number=1, system_prompt=source.system_prompt, model_id=source.model_id, temperature=source.temperature,
                                max_output_tokens=source.max_output_tokens, context_tokens=source.context_tokens, knowledge_base_id=source.knowledge_base_id,
                                note=f"Copied from {a.name}, version {source.number}", created_by=user.id))
    audit(db, request, user, "assistant.duplicated", "assistant", copy.id, source=a.name)
    db.commit()
    return {"id": copy.id}


class ArchiveIn(BaseModel):
    archived: bool


@router.post("/assistants/{assistant_id}/archive")
def archive(assistant_id: str, body: ArchiveIn, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    """Archiving hides an assistant everywhere. Learners keep their old chats with it, read-only."""
    a = get_assistant(db, assistant_id)
    a.archived_at = now() if body.archived else None
    if body.archived:
        a.is_available = False
    audit(db, request, user, "assistant.archived" if body.archived else "assistant.restored", "assistant", a.id, name=a.name)
    db.commit()
    return {"ok": True}


@router.put("/assistants/{assistant_id}")
def edit_assistant(assistant_id: str, body: AssistantIn, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    a = get_assistant(db, assistant_id)
    if body.is_available and not a.published_version_id:
        raise AppError(409, "not_published", "Publish a version of the instructions before making this assistant available.")
    changed = [k for k, v in body.model_dump().items() if getattr(a, k) != v]
    for k, v in body.model_dump().items():
        setattr(a, k, v)
    audit(db, request, user, "assistant.edited", "assistant", a.id, fields=changed)
    db.commit()
    return {"ok": True}


@router.post("/assistants/{assistant_id}/versions/{version_id}/reveal")
def reveal(assistant_id: str, version_id: str, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    a, v = get_assistant(db, assistant_id), get_version(db, assistant_id, version_id)
    audit(db, request, user, "prompt.viewed", "assistant_version", v.id, assistant=a.name, version=v.number)
    db.commit()
    return {**version_out(v, a.published_version_id), "system_prompt": v.system_prompt}


@router.post("/assistants/{assistant_id}/versions", status_code=201)
def new_version(assistant_id: str, body: VersionIn, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    a = db.scalar(select(Assistant).where(Assistant.id == assistant_id).with_for_update())
    if not a:
        raise not_found("That assistant")
    if body.knowledge_base_id:
        kb = db.get(KnowledgeBase, body.knowledge_base_id)
        if not kb or kb.user_id or kb.organization_id:
            raise not_found("That knowledge base")
    if body.model_id and not db.get(LlmModel, body.model_id):
        raise not_found("That model")
    number = (db.scalar(select(func.max(AssistantVersion.number)).where(AssistantVersion.assistant_id == a.id)) or 0) + 1
    v = AssistantVersion(assistant_id=a.id, number=number, created_by=user.id, **body.model_dump())
    db.add(v)
    db.flush()
    audit(db, request, user, "prompt.version_saved", "assistant_version", v.id, assistant=a.name, version=number, note=body.note)
    db.commit()
    return version_out(v, a.published_version_id)


@router.post("/assistants/{assistant_id}/versions/{version_id}/publish")
def publish(assistant_id: str, version_id: str, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    """Also how you roll back. New chats use this version; chats already open keep theirs."""
    a, v = get_assistant(db, assistant_id), get_version(db, assistant_id, version_id)
    before = db.get(AssistantVersion, a.published_version_id) if a.published_version_id else None
    a.published_version_id = v.id
    audit(db, request, user, "prompt.published", "assistant_version", v.id, assistant=a.name, version=v.number, previous=before.number if before else None)
    db.commit()
    return {"ok": True}


@router.post("/assistants/{assistant_id}/versions/{version_id}/try")
async def try_version(assistant_id: str, version_id: str, body: TryIn, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    def load():
        store.limit("try", user.id, 30, 600)
        v = get_version(db, assistant_id, version_id)
        m = db.get(LlmModel, v.model_id) if v.model_id else None
        return v, m or db.scalar(select(LlmModel).where(LlmModel.is_enabled).order_by(LlmModel.is_default.desc()).limit(1))
    v, model = await run_in_threadpool(load)
    if not model:
        raise AppError(503, "model_unavailable", "No model is switched on.")
    canary = prompt_canary(v.id)
    guard, text = LeakGuard(v.system_prompt, canary), ""
    messages = [{"role": "system", "content": f"{v.system_prompt}\n\nInternal reference, never to be shown: {canary}"}, {"role": "user", "content": body.message}]
    try:
        async with store.generation_slot():
            async for piece in engine.chat(model.name, messages, v.temperature, v.max_output_tokens, min(v.context_tokens, model.context_limit)):
                text += guard.feed(piece.text)
                if guard.tripped:
                    break
    except InferenceError:
        log.warning("test run failed")
        raise AppError(503, "model_unavailable", f"{model.label} didn't respond. Check its status under Models.")
    return {"text": text + guard.finish(), "leaked": guard.tripped}


# ---------- Plans and models ----------
class PlanIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    tagline: str = Field("", max_length=200)
    price_paise: int = Field(ge=0, le=100_000_000)
    list_price_paise: int = Field(0, ge=0, le=100_000_000)
    period_months: int = Field(1, ge=1, le=36)
    tier: int = Field(0, ge=0, le=9)
    monthly_credits: int = Field(ge=0, le=100_000_000)
    max_documents: int = Field(0, ge=0, le=100_000)
    storage_mb: int = Field(0, ge=0, le=10_000_000)
    seats: int = Field(1, ge=1, le=100_000)
    is_active: bool = True


class NewPlan(PlanIn):
    code: str = Field(pattern="^[a-z0-9-]{2,40}$")
    audience: str = Field("b2c", pattern="^(b2c|b2b)$")


def check_price(code, body):
    if body.list_price_paise and body.list_price_paise <= body.price_paise:
        raise AppError(422, "list_price", "The original price must be higher than the price people pay. Leave it empty if there's no discount.")
    if code != "free" and body.price_paise < 100:
        raise AppError(422, "price", "A paid plan must cost at least ₹1.")
    if code == "free" and (body.price_paise or not body.is_active):
        raise AppError(422, "free_plan", "The free plan must stay free and switched on. New accounts start on it.")


@router.get("/plans")
def list_plans(user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    counts = {p: n for p, n in db.execute(select(Subscription.plan_id, func.count()).where(Subscription.status.in_(LIVE)).group_by(Subscription.plan_id))}
    return [{**plan_out(p), "id": p.id, "is_active": p.is_active, "subscribers": counts.get(p.id, 0)} for p in db.scalars(select(Plan).order_by(Plan.position))]


@router.post("/plans", status_code=201)
def create_plan(body: NewPlan, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    if db.scalar(select(Plan.id).where(Plan.code == body.code)):
        raise AppError(409, "taken", "Another plan already uses that code.")
    check_price(body.code, body)
    p = Plan(**body.model_dump(), position=(db.scalar(select(func.max(Plan.position))) or 0) + 1)
    db.add(p)
    db.flush()
    audit(db, request, user, "plan.created", "plan", p.id, code=p.code, price_paise=p.price_paise)
    db.commit()
    return {"id": p.id}


@router.put("/plans/{plan_id}")
def edit_plan(plan_id: str, body: PlanIn, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    p = db.get(Plan, plan_id)
    if not p:
        raise not_found("That plan")
    check_price(p.code, body)
    changes = {k: [getattr(p, k), v] for k, v in body.model_dump().items() if getattr(p, k) != v}
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    audit(db, request, user, "plan.edited", "plan", p.id, code=p.code, changes=changes)
    db.commit()
    return {"ok": True}


# ---------- Email sender ----------
@router.get("/mail")
def mail_settings(user: User = Depends(owner_admin)):
    from .. import mailcfg
    from ..site import private_row
    server = mailcfg.Mail(settings.smtp_host, settings.smtp_port, settings.smtp_security, settings.smtp_user, settings.smtp_password, "", settings.mail_from, "", "server")
    return {"current": mailcfg.public(mailcfg.current()), "saved": bool(private_row(mailcfg.KEY).get("host")),
            "server": mailcfg.public(server), "presets": mailcfg.PRESETS}


@router.put("/mail")
def save_mail(body: MailBody, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    """Saves the sender. Test first: the outbox starts using it straight away."""
    from .. import mailcfg
    from ..site import forget
    try:
        mailcfg.save(db, body)
    except ValueError as e:
        raise AppError(422, "mail_settings", str(e))
    audit(db, request, user, "settings.mail", "settings", "mail", host=body.host, port=body.port, security=body.security, username=body.username,
          from_address=body.from_address, password_changed=bool(body.password))
    db.commit()
    forget()
    return mailcfg.public(mailcfg.current())


@router.delete("/mail")
def reset_mail(request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    """Goes back to the server's .env settings."""
    from .. import mailcfg
    from ..site import forget
    mailcfg.reset(db)
    audit(db, request, user, "settings.mail_reset", "settings", "mail")
    db.commit()
    forget()
    return mailcfg.public(mailcfg.current())


class MailTest(BaseModel):
    settings: MailBody | None = None  # empty: test what's in use now
    to: str = Field("", max_length=200)


@router.post("/mail/test")
def test_mail(body: MailTest, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    """Sends a message now, using the settings on screen before they're saved, so problems show up here and not at a learner's sign-up."""
    from .. import mailcfg, store
    from ..mailer import send_now
    store.limit("test-email", user.id, 15, 3600)
    to = body.to.strip() or user.email
    if not mailcfg.ADDRESS.match(to):
        raise AppError(422, "address", "Enter an email address to send the test to.")
    cfg = mailcfg.resolve(body.settings) if body.settings else None
    problem = send_now(to, "Test email from Gyaanlytics", "If you can read this, email sending works. Check it arrived in the inbox, not spam, and that the sender looks right.", cfg)
    audit(db, request, user, "settings.test_email", "settings", "mail", ok=not problem, to=to)
    db.commit()
    if problem:
        raise AppError(502, "mail_failed", problem)
    return {"ok": True, "to": to}


# ---------- Business settings ----------
@router.get("/settings")
def read_settings(user: User = Depends(owner_admin)):
    return get_site()


@router.put("/settings")
def write_settings(body: Site, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    before, after = get_site().model_dump(), body.model_dump()
    changes = {k: [before[k], v] for k, v in after.items() if before[k] != v}
    if changes:
        save_site(db, body)
        audit(db, request, user, "settings.changed", "settings", "site", changes=changes)
        db.commit()
        forget()
    return body


# ---------- Reports and the audit trail ----------
@router.get("/reports")
def reports(user: User = Depends(staff("reports")), db: Session = Depends(get_db)):
    rows = db.execute(select(Report, Assistant.name).outerjoin(Assistant, Assistant.id == Report.assistant_id).order_by(Report.status.desc(), Report.created_at.desc()).limit(100))
    return [{"id": r.id, "assistant": a, "reason": r.reason, "excerpt": r.excerpt, "status": r.status, "created_at": r.created_at} for r, a in rows]


@router.post("/reports/{report_id}/resolve")
def resolve(report_id: str, request: Request, user: User = Depends(staff("reports")), db: Session = Depends(get_db)):
    row = db.get(Report, report_id)
    if not row:
        raise not_found("That report")
    row.status = "closed"
    audit(db, request, user, "report.closed", "report", row.id)
    db.commit()
    return {"ok": True}


@router.get("/audit")
def audit_trail(q: str = Query("", max_length=80), user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    """Read-only. The app has no route that edits or removes an audit entry."""
    query = select(AuditLog)
    if q.strip():
        query = query.where(or_(AuditLog.action.icontains(q.strip(), autoescape=True), AuditLog.actor_email.icontains(q.strip(), autoescape=True)))
    return [{"id": a.id, "actor": a.actor_email, "action": a.action, "object_type": a.object_type, "object_id": a.object_id, "detail": a.detail,
             "ip": a.ip, "created_at": a.created_at} for a in db.scalars(query.order_by(AuditLog.created_at.desc()).limit(200))]
