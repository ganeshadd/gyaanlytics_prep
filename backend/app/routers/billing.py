import hashlib
import hmac
import json

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import billing, coupons, paymentcfg, store
from ..access import current_subscription, get_wallet
from ..config import get_settings
from ..db import SessionLocal, get_db
from ..deps import audit, current_user, org_access
from ..errors import AppError, not_found
from ..models import Assistant, Coupon, LlmModel, Notification, Organization, Payment, PaymentLink, Plan, Provider, Subscription, UsageRecord, User, WebhookEvent, now
from ..security import sign_webhook
from ..site import clean_gstin, get_site, tax_lines
from ..states import STATES

router = APIRouter()
settings = get_settings()


def plan_out(p: Plan) -> dict:
    return {"code": p.code, "name": p.name, "tagline": p.tagline, "audience": p.audience, "price_paise": p.price_paise, "list_price_paise": p.list_price_paise, "period_months": p.period_months, "tier": p.tier,
            "monthly_credits": p.monthly_credits, "max_documents": p.max_documents, "storage_mb": p.storage_mb, "seats": p.seats}


def sub_out(db: Session, s: Subscription | None) -> dict | None:
    if not s:
        return None
    nxt = db.get(Plan, s.next_plan_id) if s.next_plan_id else None
    return {"plan": plan_out(s.plan), "status": s.status, "period_start": s.period_start, "period_end": s.period_end, "cancel_at_period_end": s.cancel_at_period_end,
            "next_plan": plan_out(nxt) if nxt else None, "credits_refresh_at": s.credits_refresh_at, "source": s.source, "can_renew": billing.can_renew(s)}


def owner(db, user, organization_id, *roles) -> dict:
    if organization_id:
        org_access(db, user, organization_id, *(roles or ("admin",)))
        return {"org_id": organization_id}
    return {"user_id": user.id}


@router.get("/subscriptions/plans", tags=["Subscriptions"])
def plans(db: Session = Depends(get_db)):
    names = db.execute(select(Assistant.name, Assistant.min_tier).where(Assistant.is_available, Assistant.archived_at.is_(None), Assistant.published_version_id.is_not(None)).order_by(Assistant.position)).all()
    return [{**plan_out(p), "assistants": [n for n, t in names if p.audience == "b2b" or t <= p.tier]}
            for p in db.scalars(select(Plan).where(Plan.is_active).order_by(Plan.position))]


@router.get("/subscriptions/me", tags=["Subscriptions"])
def mine(organization_id: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    who = owner(db, user, organization_id)
    sub, wallet = current_subscription(db, **who), get_wallet(db, **who)
    col = Payment.user_id == user.id if "user_id" in who else Payment.organization_id == organization_id
    pays = db.execute(select(Payment, Plan).join(Plan).where(col, Payment.status != "created").order_by(Payment.created_at.desc()).limit(24))
    return {"subscription": sub_out(db, sub), "credits": {"balance": wallet.balance, "allowance": wallet.allowance},
            "payments": [{"id": p.id, "plan": pl.name, "amount_paise": p.amount_paise, "status": p.status, "created_at": p.paid_at or p.created_at, "failure_reason": p.failure_reason,
                          "reference": p.reference} for p, pl in pays]}


class PlanPick(BaseModel):
    plan: str = Field(max_length=40)
    organization_id: str = Field("", max_length=36)
    coupon: str = Field("", max_length=40)


class Buyer(BaseModel):
    name: str = Field("", max_length=160)
    state: str = Field("", max_length=2)
    gstin: str = Field("", max_length=15)

    @field_validator("gstin")
    @classmethod
    def valid_gstin(cls, v):
        return clean_gstin(v)

    @model_validator(mode="after")
    def matching_state(self):
        if self.gstin:
            self.state = self.gstin[:2]  # a GSTIN carries its state
        if self.state and self.state not in STATES:
            raise ValueError("Choose a state from the list.")
        return self


class Checkout(PlanPick):
    buyer: Buyer = Buyer()


def billing_details(db, user: User, org_id: str) -> dict:
    org = db.get(Organization, org_id) if org_id else None
    if org:
        return {"name": org.billing_name or org.name, "state": org.billing_state or "", "gstin": org.billing_gstin or ""}
    return {"name": user.name, "state": user.billing_state or "", "gstin": ""}


def pick(db, body: PlanPick, current: Subscription | None = None) -> Plan:
    """Plans on sale, plus the person's own: taking a plan off sale mustn't stop its subscribers renewing."""
    plan = db.scalar(select(Plan).where(Plan.code == body.plan))
    if plan and not plan.is_active and not (current and plan.id in (current.plan_id, current.next_plan_id)):
        plan = None
    if not plan or plan.price_paise <= 0 or (plan.audience == "b2b") != bool(body.organization_id):
        raise not_found("That plan")
    return plan


@router.post("/subscriptions/quote", tags=["Subscriptions"])
def quote(body: PlanPick, user: User = Depends(current_user), db: Session = Depends(get_db)):
    who = owner(db, user, body.organization_id)
    current = current_subscription(db, **who)
    plan = pick(db, body, current)
    coupon = None
    if body.coupon.strip():
        store.limit("coupon", user.id, 30, 3600)  # stops anyone guessing codes
        coupon = coupons.find(db, body.coupon, plan, **who)
    return {**billing.quote(current, plan, coupon), "buyer": billing_details(db, user, body.organization_id), "states": STATES,
            "online": settings.payments != "razorpay" or paymentcfg.keys().ready, "links": links_for(db, plan)}


def links_for(db, plan: Plan) -> list[dict]:
    rows = db.scalars(select(PaymentLink).where(PaymentLink.is_enabled).order_by(PaymentLink.position, PaymentLink.created_at))
    return [{"id": x.id, "label": x.label, "url": x.url, "instructions": x.instructions} for x in rows if not x.plan_codes or plan.code in x.plan_codes]


class Claim(Checkout):
    link_id: str = Field(max_length=36)
    reference: str = Field(min_length=4, max_length=60, pattern=r"^[A-Za-z0-9][A-Za-z0-9 ./_#-]*$")


@router.post("/subscriptions/claim", status_code=201, tags=["Subscriptions"])
def claim(body: Claim, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """After paying through a payment link: the payer gives the reference, and staff approve it."""
    store.limit("claim", user.id, 6, 86400)
    who = owner(db, user, body.organization_id)
    plan = pick(db, body, current_subscription(db, **who))
    link = db.get(PaymentLink, body.link_id)
    if not link or not link.is_enabled or (link.plan_codes and plan.code not in link.plan_codes):
        raise not_found("That way to pay")
    ref = " ".join(body.reference.split())
    open_claim = db.scalar(select(Payment.id).where(Payment.status == "claimed", Payment.user_id == who["user_id"] if who.get("user_id") else Payment.organization_id == who["org_id"]))
    if open_claim:
        raise AppError(409, "claim_waiting", "A payment you reported is still waiting to be confirmed. We'll tell you as soon as it's checked.")
    if db.scalar(select(Payment.id).where(Payment.provider == "link", func.lower(Payment.reference) == ref.lower(), Payment.status.in_(("claimed", "paid", "refunded")))):
        raise AppError(409, "reference_used", "That reference has already been used. Check it and try again, or contact support.")
    buyer = body.buyer.model_dump()
    if not body.organization_id:
        buyer["gstin"], buyer["name"] = "", buyer["name"] or user.name
    payment, q = billing.create_checkout(db, plan, **who, coupon_code=body.coupon.strip(), buyer=buyer, link=link, reference=ref)
    if payment.status == "claimed":
        notify_staff(db, f"Payment to confirm: {plan.name}", f"{user.email} says they paid ₹{payment.amount_paise / 100:,.2f} through {link.label}, reference {ref}.")
        billing.tell(db, user.id if not body.organization_id else None, body.organization_id or None, "We've got your payment details",
                     f"We'll check your payment of ₹{payment.amount_paise / 100:,.2f} (reference {ref}) and start {plan.name}, usually within one working day.", email=False)
        db.commit()
    return {"payment_id": payment.id, "status": payment.status, "amount_paise": payment.amount_paise, "plan": plan.name}


def notify_staff(db, title: str, body: str):
    """Owners and finance staff get a notification; the support address gets an email."""
    from ..deps import can
    from ..mailer import send_mail
    for admin in db.scalars(select(User).where(User.is_platform_admin, User.status == "active")):
        if can(admin, "payments"):
            db.add(Notification(user_id=admin.id, title=title, body=body, link="/app/admin/payments"))
    if get_site().support_email:
        send_mail(get_site().support_email, title, body, f"{settings.public_url}/app/admin/payments")


@router.post("/subscriptions/checkout", status_code=201, tags=["Subscriptions"])
def checkout(body: Checkout, user: User = Depends(current_user), db: Session = Depends(get_db)):
    store.limit("checkout", user.id, 15, 3600)
    who = owner(db, user, body.organization_id)
    plan = pick(db, body, current_subscription(db, **who))
    buyer = body.buyer.model_dump()
    if body.organization_id:  # remembered for next time
        org = db.get(Organization, body.organization_id)
        org.billing_name, org.billing_state, org.billing_gstin = buyer["name"] or None, buyer["state"] or None, buyer["gstin"] or None
    else:
        user.billing_state, buyer["gstin"] = buyer["state"] or None, ""  # individuals don't claim tax credit
        buyer["name"] = buyer["name"] or user.name
    payment, q = billing.create_checkout(db, plan, **who, coupon_code=body.coupon.strip(), buyer=buyer)
    return {"payment_id": payment.id, "order_id": payment.provider_order_id, "provider": payment.provider, "status": payment.status,
            "key_id": paymentcfg.keys().key_id, "currency": "INR", "plan": plan.name, "prefill": {"name": user.name, "email": user.email}, **q}


@router.get("/payments/{payment_id}", tags=["Subscriptions"])
def payment_status(payment_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.get(Payment, payment_id)
    if not p:
        raise not_found("That payment")
    if p.organization_id:
        org_access(db, user, p.organization_id, "admin")
    elif p.user_id != user.id:
        raise not_found("That payment")
    return {"status": p.status, "failure_reason": p.failure_reason}


@router.get("/payments/{payment_id}/receipt", tags=["Subscriptions"])
def receipt(payment_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    payment_status(payment_id, user, db)  # the same ownership check
    p = db.get(Payment, payment_id)
    if p.status not in ("paid", "refunded"):
        raise AppError(409, "not_paid", "A receipt is available once the payment is complete.")
    return invoice_out(db, p)


def invoice_out(db: Session, p: Payment) -> dict:
    site, org = get_site(), db.get(Organization, p.organization_id) if p.organization_id else None
    person = db.get(User, p.user_id) if p.user_id else None
    seller = p.seller or {"name": site.business_name, "address": site.business_address, "gstin": site.gstin, "state": site.business_state, "sac": site.sac_code,
                          "support_email": site.support_email}
    coupon = db.get(Coupon, p.coupon_id) if p.coupon_id else None
    return {"number": p.invoice_number or p.id.split("-")[0].upper(), "tax_invoice": bool(seller.get("gstin")), "status": p.status, "paid_at": p.paid_at,
            "plan": db.get(Plan, p.plan_id).name, "amount_paise": p.amount_paise, "list_amount_paise": p.list_amount_paise or p.amount_paise,
            "credit_paise": p.credit_paise, "discount_paise": p.discount_paise, "coupon": coupon.code if coupon else None,
            **tax_lines(p.amount_paise, p.gst_percent, seller.get("state", ""), p.buyer_state), "payment_reference": p.provider_payment_id,
            "customer": p.buyer_name or (org.name if org else person.name if person else "Deleted account"), "email": person.email if person and p.user_id else "",
            "buyer_gstin": p.buyer_gstin, "buyer_state": STATES.get(p.buyer_state or "", ""), "seller": {**seller, "state_name": STATES.get(seller.get("state", ""), "")}}


@router.get("/site", tags=["Site"])
def public_site():
    """What visitors may see. Reminder wording and internal settings stay in administration."""
    site = get_site()
    return {**site.model_dump(include={"business_name", "business_address", "support_email", "grievance_officer", "refund_policy", "gstin", "gst_percent",
                                       "grace_days", "reminder_days", "announcement", "maintenance"}),
            "maintenance_message": site.maintenance_message if site.maintenance else "", "ai": ai_processing()}


def ai_processing() -> dict:
    """Who runs the models learners use, for the privacy wording on public pages."""
    from ..inference import table
    t = table()
    with SessionLocal() as db:
        names = list(db.scalars(select(LlmModel.name).where(LlmModel.is_enabled)))
    used = {r.provider_id for n, r in t.routes.items() if n in names and r.enabled and r.kind == "openai"}
    hosted = [{"name": p.provider, "note": note} for pid, p in t.providers.items() if pid in used for note in [provider_notes().get(pid, "")]]
    return {"hosted": hosted}


def provider_notes() -> dict:
    with SessionLocal() as db:
        return dict(db.execute(select(Provider.id, Provider.privacy_note)).all())


@router.get("/subscriptions/offers", tags=["Subscriptions"])
def offers(db: Session = Depends(get_db)):
    """Coupons an administrator chose to advertise on the pricing page."""
    t = now()
    rows = db.scalars(select(Coupon).where(Coupon.is_active, Coupon.show_on_pricing, (Coupon.starts_at.is_(None)) | (Coupon.starts_at <= t),
                                           (Coupon.ends_at.is_(None)) | (Coupon.ends_at > t)).order_by(Coupon.created_at.desc()).limit(3))
    return [{"code": c.code, "description": coupons.describe(c), "plan_codes": c.plan_codes, "audience": c.audience, "ends_at": c.ends_at} for c in rows]


@router.post("/subscriptions/change", tags=["Subscriptions"])
def change(body: PlanPick, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Schedule a smaller plan for the end of the current period."""
    plan = pick(db, body)
    sub = current_subscription(db, **owner(db, user, body.organization_id))
    if billing.move_kind(sub, plan) != "downgrade":
        raise AppError(409, "not_downgrade", "Pay for this plan to start it now.")
    sub.next_plan_id, sub.cancel_at_period_end = plan.id, False
    db.commit()
    return sub_out(db, sub)


class OrgOnly(BaseModel):
    organization_id: str = Field("", max_length=36)


@router.post("/subscriptions/cancel", tags=["Subscriptions"])
def cancel(body: OrgOnly, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sub = current_subscription(db, **owner(db, user, body.organization_id))
    if not billing.is_paid(sub):
        raise AppError(409, "nothing_to_cancel", "There's no paid plan to cancel.")
    sub.cancel_at_period_end, sub.next_plan_id = True, None
    db.commit()
    return sub_out(db, sub)


@router.post("/subscriptions/resume", tags=["Subscriptions"])
def resume(body: OrgOnly, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sub = current_subscription(db, **owner(db, user, body.organization_id))
    if not billing.is_paid(sub):
        raise AppError(409, "nothing_to_resume", "There's no plan change to undo.")
    sub.cancel_at_period_end, sub.next_plan_id = False, None
    db.commit()
    return sub_out(db, sub)


@router.get("/usage/me", tags=["Usage"])
def usage(user: User = Depends(current_user), db: Session = Depends(get_db)):
    wallet = get_wallet(db, user_id=user.id)
    sub = current_subscription(db, user_id=user.id)
    since = now() - billing.timedelta(days=29)
    day = func.date(func.timezone("Asia/Kolkata", UsageRecord.created_at))
    mine = (UsageRecord.user_id == user.id, UsageRecord.created_at >= since)
    daily = db.execute(select(day, func.sum(UsageRecord.credits), func.count()).where(*mine).group_by(day).order_by(day)).all()
    by = db.execute(select(Assistant.name, func.sum(UsageRecord.credits), func.count()).join(Assistant, Assistant.id == UsageRecord.assistant_id).where(*mine).group_by(Assistant.name).order_by(func.sum(UsageRecord.credits).desc())).all()
    return {"balance": wallet.balance, "allowance": wallet.allowance, "refill_at": sub.credits_refresh_at if sub else None,
            "daily": [{"day": str(d), "credits": int(c), "replies": n} for d, c, n in daily], "assistants": [{"name": a, "credits": int(c), "replies": n} for a, c, n in by]}


# ---------- Webhook: the only way a plan can be activated by payment ----------
def accept_webhook(db: Session, raw: bytes, signature: str):
    secret = paymentcfg.keys().webhook_secret
    expected = sign_webhook(raw, secret) if secret else ""
    if not secret or not hmac.compare_digest(expected.encode(), signature.encode("utf-8", "replace")):
        audit(db, None, None, "webhook.bad_signature")
        db.commit()
        raise AppError(400, "bad_signature", "Signature check failed.")
    try:
        event = json.loads(raw)
        if not isinstance(event, dict):
            raise ValueError
    except ValueError:
        raise AppError(400, "bad_payload", "The payload isn't valid.")
    # The event-id header isn't covered by the signature, so the signed body itself is the identity.
    db.add(WebhookEvent(event_id=hashlib.sha256(raw).hexdigest(), event_type=str(event.get("event"))[:60], payload=event))
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return {"ok": True, "duplicate": True}
    billing.handle_event(db, event)  # if this fails nothing is committed, and Razorpay sends it again
    db.commit()
    store.r.set("payments:last_webhook", now().isoformat())
    return {"ok": True}


@router.post("/webhooks/razorpay", tags=["Subscriptions"])
async def webhook(request: Request, db: Session = Depends(get_db)):
    from fastapi.concurrency import run_in_threadpool
    raw = await request.body()
    if len(raw) > 256 * 1024:
        raise AppError(413, "too_large", "The payload is too large.")
    return await run_in_threadpool(accept_webhook, db, raw, request.headers.get("x-razorpay-signature", ""))
