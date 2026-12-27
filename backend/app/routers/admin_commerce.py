"""Coupons, payment setup and accounting exports."""
import csv
import io
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import billing, coupons, paymentcfg, store
from ..config import get_settings
from ..db import get_db
from ..deps import audit, owner_admin, staff
from ..errors import AppError, not_found
from ..models import Coupon, CouponRedemption, Organization, Payment, PaymentLink, Plan, User
from ..site import forget, tax_lines
from ..states import STATES

router = APIRouter(prefix="/admin", tags=["Admin"])
settings = get_settings()
IST = ZoneInfo("Asia/Kolkata")


# ---------- coupons ----------
class CouponIn(BaseModel):
    description: str = Field("", max_length=200)
    kind: str = Field(pattern="^(percent|flat)$")
    value: int = Field(gt=0, le=100_000_000)  # percent, or paise
    plan_codes: list[str] = Field([], max_length=30)
    audience: str = Field("any", pattern="^(any|b2c|b2b)$")
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    max_uses: int | None = Field(None, ge=1, le=10_000_000)
    uses_per_customer: int = Field(1, ge=1, le=1000)
    new_customers_only: bool = False
    show_on_pricing: bool = False
    is_active: bool = True

    @model_validator(mode="after")
    def sensible(self):
        if self.kind == "percent" and self.value > 100:
            raise ValueError("A percentage can't be more than 100.")
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValueError("The end date must be after the start date.")
        return self


class NewCoupon(CouponIn):
    code: str = Field(max_length=40)

    @field_validator("code")
    @classmethod
    def valid_code(cls, v):
        v = coupons.clean(v)
        if not coupons.CODE.match(v):
            raise ValueError("Use 3 to 30 letters, numbers or hyphens for the code, such as DIWALI50.")
        return v


def coupon_out(db, c: Coupon) -> dict:
    used, given = db.execute(select(func.count(), func.coalesce(func.sum(CouponRedemption.discount_paise), 0))
                             .where(CouponRedemption.coupon_id == c.id, CouponRedemption.status == "used")).one()
    return {"id": c.id, "code": c.code, **{f: getattr(c, f) for f in CouponIn.model_fields}, "used": used, "discount_given_paise": int(given),
            "summary": coupons.describe(c), "created_at": c.created_at}


def check_plans(db, codes):
    known = set(db.scalars(select(Plan.code).where(Plan.code.in_(codes), Plan.price_paise > 0)))
    if set(codes) - known:
        raise AppError(422, "plans", "One of the chosen plans doesn't exist or is free.")


@router.get("/coupons")
def list_coupons(user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    return [coupon_out(db, c) for c in db.scalars(select(Coupon).order_by(Coupon.is_active.desc(), Coupon.created_at.desc()))]


@router.post("/coupons", status_code=201)
def create_coupon(body: NewCoupon, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    if db.scalar(select(Coupon.id).where(Coupon.code == body.code)):
        raise AppError(409, "taken", "Another coupon already uses that code.")
    check_plans(db, body.plan_codes)
    c = Coupon(**body.model_dump(), created_by=user.id)
    db.add(c)
    db.flush()
    audit(db, request, user, "coupon.created", "coupon", c.id, code=c.code, kind=c.kind, value=c.value)
    db.commit()
    return coupon_out(db, c)


@router.put("/coupons/{coupon_id}")
def edit_coupon(coupon_id: str, body: CouponIn, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    c = db.get(Coupon, coupon_id)
    if not c:
        raise not_found("That coupon")
    check_plans(db, body.plan_codes)
    changes = {k: [str(getattr(c, k)), str(v)] for k, v in body.model_dump().items() if getattr(c, k) != v}
    for k, v in body.model_dump().items():
        setattr(c, k, v)
    audit(db, request, user, "coupon.edited", "coupon", c.id, code=c.code, changes=changes)
    db.commit()
    return coupon_out(db, c)


# ---------- payment setup ----------
class SetupIn(BaseModel):
    key_id: str = Field(max_length=60)
    key_secret: str = Field("", max_length=100)
    webhook_secret: str = Field("", max_length=200)

    @field_validator("key_id")
    @classmethod
    def valid_key(cls, v):
        v = v.strip()
        if v and not paymentcfg.KEY_ID.match(v):
            raise ValueError("A Key ID starts with rzp_test_ or rzp_live_. Copy it from Razorpay's dashboard.")
        return v


def setup_out() -> dict:
    k = paymentcfg.keys()
    return {"mode": k.mode, "ready": k.ready, "key_id": k.key_id, "has_key_secret": bool(k.key_secret), "has_webhook_secret": bool(k.webhook_secret),
            "managed_by_server": k.from_env, "webhook_url": f"{settings.public_url}/api/webhooks/razorpay", "events": paymentcfg.EVENTS,
            "last_webhook_at": store.r.get("payments:last_webhook")}


@router.get("/payments/setup")
def read_setup(user: User = Depends(owner_admin)):
    return setup_out()


@router.put("/payments/setup")
def write_setup(body: SetupIn, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    if paymentcfg.keys().from_env:
        raise AppError(409, "managed_by_server", "These keys are set on the server, in its .env file. Change them there.")
    paymentcfg.save(db, body.key_id, body.key_secret, body.webhook_secret)
    audit(db, request, user, "payments.keys_changed", "settings", "payments", key_id=body.key_id,
          key_secret_changed=bool(body.key_secret.strip()), webhook_secret_changed=bool(body.webhook_secret.strip()))
    db.commit()
    forget()
    return setup_out()


@router.post("/payments/setup/check")
def check_setup(user: User = Depends(owner_admin)):
    ok, message = paymentcfg.check()
    return {"ok": ok, "message": message}


# ---------- exports for the accountant ----------
@router.get("/payments/export")
def export(start: date = Query(...), end: date = Query(...), user: User = Depends(staff("payments")), db: Session = Depends(get_db)):
    if end < start or (end - start).days > 400:
        raise AppError(422, "dates", "Choose an end date after the start date, at most 400 days apart.")
    lo, hi = datetime.combine(start, time.min, IST), datetime.combine(end + timedelta(days=1), time.min, IST)
    rows = db.execute(select(Payment, Plan.name, User.email, Organization.name).join(Plan, Plan.id == Payment.plan_id).outerjoin(User, User.id == Payment.user_id)
                      .outerjoin(Organization, Organization.id == Payment.organization_id)
                      .where(Payment.status.in_(("paid", "refunded")), Payment.paid_at >= lo, Payment.paid_at < hi).order_by(Payment.paid_at)).all()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Invoice number", "Date", "Customer", "Email", "Buyer GSTIN", "Place of supply", "Plan", "Price before discount", "Discount", "Upgrade credit",
                "Taxable value", "CGST", "SGST", "IGST", "Total", "Status", "Coupon", "Razorpay payment ID"])
    rupees = lambda p: f"{p / 100:.2f}"  # noqa: E731
    for p, plan, email, org in rows:
        seller_state = (p.seller or {}).get("state", "")
        t = tax_lines(p.amount_paise, p.gst_percent, seller_state, p.buyer_state)
        code = db.scalar(select(func.min(CouponRedemption.coupon_id)).where(CouponRedemption.payment_id == p.id))
        coupon = db.get(Coupon, code).code if code else ""
        w.writerow([p.invoice_number or "", p.paid_at.astimezone(IST).strftime("%d-%m-%Y"), p.buyer_name or org or "", email or "", p.buyer_gstin or "",
                    STATES.get(p.buyer_state or seller_state, ""), plan, rupees(p.list_amount_paise or p.amount_paise), rupees(p.discount_paise), rupees(p.credit_paise),
                    rupees(t["before_gst_paise"]), rupees(t["cgst_paise"]), rupees(t["sgst_paise"]), rupees(t["igst_paise"]), rupees(p.amount_paise),
                    p.status, coupon, p.provider_payment_id or ""])
    name = f"payments-{start:%Y%m%d}-{end:%Y%m%d}.csv"
    return StreamingResponse(iter([out.getvalue()]), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/payments/{payment_id}/invoice")
def admin_invoice(payment_id: str, user: User = Depends(staff("payments")), db: Session = Depends(get_db)):
    from .billing import invoice_out
    p = db.get(Payment, payment_id)
    if not p or p.status not in ("paid", "refunded"):
        raise not_found("That invoice")
    return invoice_out(db, p)


# ---------- Payment links, and approving payments made through them ----------
class LinkIn(BaseModel):
    label: str = Field(min_length=2, max_length=60)
    url: str = Field(min_length=8, max_length=500)
    instructions: str = Field("", max_length=500)
    plan_codes: list[str] = Field(default_factory=list, max_length=40)
    position: int = Field(0, ge=0, le=999)
    is_enabled: bool = True

    @field_validator("url")
    @classmethod
    def safe_url(cls, v: str) -> str:
        from urllib.parse import urlparse
        v = v.strip()
        u = urlparse(v)
        if u.scheme == "upi" and u.netloc == "pay" and "pa=" in u.query:
            return v
        if u.scheme != "https" or not u.hostname or u.username or u.password:
            raise ValueError("Use an https:// address, or a UPI link starting upi://pay?pa=")
        return v


def link_out(x: PaymentLink, used: int = 0) -> dict:
    return {"id": x.id, "label": x.label, "url": x.url, "instructions": x.instructions, "plan_codes": x.plan_codes, "position": x.position,
            "is_enabled": x.is_enabled, "payments": used}


@router.get("/payment-links")
def list_links(user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    used = dict(db.execute(select(Payment.link_id, func.count()).where(Payment.link_id.is_not(None), Payment.status == "paid").group_by(Payment.link_id)).all())
    return [link_out(x, used.get(x.id, 0)) for x in db.scalars(select(PaymentLink).order_by(PaymentLink.position, PaymentLink.created_at))]


@router.put("/payment-links/{link_id}")
def save_link(link_id: str, body: LinkIn, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    """Use the id "new" to add one."""
    x = None if link_id == "new" else db.get(PaymentLink, link_id)
    if not x and link_id != "new":
        raise not_found("That payment link")
    known = set(db.scalars(select(Plan.code).where(Plan.price_paise > 0)))
    if bad := [c for c in body.plan_codes if c not in known]:
        raise AppError(422, "plan", f"These plans don't exist or are free: {', '.join(bad)}")
    x = x or PaymentLink()
    for k, v in body.model_dump().items():
        setattr(x, k, v.strip() if isinstance(v, str) else v)
    db.add(x)
    db.flush()
    audit(db, request, user, "payment_link.saved", "payment_link", x.id, **body.model_dump())
    db.commit()
    return link_out(x)


@router.delete("/payment-links/{link_id}")
def delete_link(link_id: str, request: Request, user: User = Depends(owner_admin), db: Session = Depends(get_db)):
    x = db.get(PaymentLink, link_id)
    if not x:
        raise not_found("That payment link")
    if db.scalar(select(func.count()).select_from(Payment).where(Payment.link_id == x.id, Payment.status == "claimed")):
        raise AppError(409, "in_use", "Payments through this link are waiting to be confirmed. Approve or reject them first, or switch the link off.")
    audit(db, request, user, "payment_link.deleted", "payment_link", x.id, label=x.label)
    db.delete(x)  # past payments keep their record; their link_id becomes empty
    db.commit()
    return {"ok": True}


@router.get("/payments/claims")
def claims(user: User = Depends(staff("payments")), db: Session = Depends(get_db)):
    rows = db.execute(select(Payment, Plan.name, User.email, Organization.name, PaymentLink.label).join(Plan, Plan.id == Payment.plan_id)
                      .outerjoin(User, User.id == Payment.user_id).outerjoin(Organization, Organization.id == Payment.organization_id)
                      .outerjoin(PaymentLink, PaymentLink.id == Payment.link_id).where(Payment.status == "claimed").order_by(Payment.created_at))
    return [{"id": p.id, "plan": plan, "who": org or email or "Deleted account", "email": email, "amount_paise": p.amount_paise, "reference": p.reference,
             "link": label or "Removed link", "buyer": p.buyer_name, "created_at": p.created_at,
             "coupon": bool(p.coupon_id), "discount_paise": p.discount_paise} for p, plan, email, org, label in rows]


class Decision(BaseModel):
    reason: str = Field("", max_length=300)


def claimed(db: Session, payment_id: str) -> Payment:
    p = db.scalar(select(Payment).where(Payment.id == payment_id).with_for_update())
    if not p or p.status != "claimed":
        raise AppError(409, "not_waiting", "This payment isn't waiting for a decision. Someone may have handled it already.")
    return p


@router.post("/payments/{payment_id}/approve")
def approve(payment_id: str, request: Request, user: User = Depends(staff("payments")), db: Session = Depends(get_db)):
    """Only after checking the money arrived. Starts the plan, uses the coupon and issues the invoice, exactly as an online payment does."""
    p = claimed(db, payment_id)
    billing.mark_paid(db, p, "link_" + p.id.replace("-", "")[:20])
    audit(db, request, user, "payment.approved", "payment", p.id, reference=p.reference, amount_paise=p.amount_paise)
    db.commit()
    return {"ok": True, "invoice": p.invoice_number}


@router.post("/payments/{payment_id}/reject")
def reject(payment_id: str, body: Decision, request: Request, user: User = Depends(staff("payments")), db: Session = Depends(get_db)):
    if len(body.reason.strip()) < 5:
        raise AppError(422, "reason", "Say why, so the person knows what to do. For example: no payment with this reference has arrived.")
    p = claimed(db, payment_id)
    p.status, p.failure_reason = "rejected", body.reason.strip()
    coupons.settle(db, p, used=False)
    billing.tell(db, p.user_id, p.organization_id, "We couldn't confirm your payment",
                 f"Reference {p.reference}: {p.failure_reason} Nothing changed on your plan. Reply to this email or open a help request if you think this is a mistake.")
    audit(db, request, user, "payment.rejected", "payment", p.id, reference=p.reference, reason=p.failure_reason)
    db.commit()
    return {"ok": True}
