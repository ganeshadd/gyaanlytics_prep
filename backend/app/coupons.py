"""Coupon codes. Every check runs on the server; the browser only ever sends the code."""
import math
import re
from datetime import timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .errors import AppError
from .models import Coupon, CouponRedemption, Payment, Plan, now

HOLD_MINUTES = 30  # how long an unpaid checkout keeps a coupon use
CODE = re.compile(r"^[A-Z0-9][A-Z0-9-]{2,29}$")


def clean(code: str) -> str:
    return re.sub(r"\s+", "", (code or "")).upper()


def counted(q):
    """Uses that count: paid ones, and checkouts still in progress."""
    waiting = select(Payment.id).where(Payment.status == "claimed")  # paid by link, waiting for staff to approve
    return q.where(or_(CouponRedemption.status == "used",
                       (CouponRedemption.status == "held") & ((CouponRedemption.created_at > now() - timedelta(minutes=HOLD_MINUTES)) | CouponRedemption.payment_id.in_(waiting))))


def bad(message: str):
    return AppError(422, "coupon", message)


def find(db: Session, code: str, plan: Plan, user_id=None, org_id=None, lock=False) -> Coupon:
    code = clean(code)
    q = select(Coupon).where(Coupon.code == code)
    c = db.scalar(q.with_for_update() if lock else q) if CODE.match(code) else None
    t = now()
    if not c or not c.is_active:
        raise bad("That code isn't valid. Check the spelling.")
    if c.starts_at and t < c.starts_at:
        raise bad(f"That code works from {c.starts_at:%d %B %Y}.")
    if c.ends_at and t > c.ends_at:
        raise bad("That code has expired.")
    if c.plan_codes and plan.code not in c.plan_codes:
        raise bad(f"That code can't be used for {plan.name}.")
    if c.audience != "any" and c.audience != plan.audience:
        raise bad("That code is for " + ("individual plans." if c.audience == "b2c" else "workspace plans."))
    if c.max_uses is not None and db.scalar(counted(select(func.count()).select_from(CouponRedemption).where(CouponRedemption.coupon_id == c.id))) >= c.max_uses:
        raise bad("That code has been used the maximum number of times.")
    mine = CouponRedemption.user_id == user_id if user_id else CouponRedemption.organization_id == org_id
    if db.scalar(counted(select(func.count()).select_from(CouponRedemption).where(CouponRedemption.coupon_id == c.id, mine))) >= c.uses_per_customer:
        raise bad("You've already used that code.")
    if c.new_customers_only:
        paid = Payment.user_id == user_id if user_id else Payment.organization_id == org_id
        if db.scalar(select(func.count()).select_from(Payment).where(paid, Payment.status.in_(("paid", "refunded")))):
            raise bad("That code is for first-time customers.")
    return c


def discount(c: Coupon, amount_paise: int) -> int:
    off = math.floor(amount_paise * c.value / 100) if c.kind == "percent" else c.value
    return max(0, min(off, amount_paise))


def describe(c: Coupon) -> str:
    return c.description or (f"{c.value}% off" if c.kind == "percent" else f"₹{c.value / 100:,.0f} off")


def hold(db: Session, c: Coupon, payment: Payment):
    db.add(CouponRedemption(coupon_id=c.id, payment_id=payment.id, user_id=payment.user_id, organization_id=payment.organization_id,
                            discount_paise=payment.discount_paise, status="held"))


def settle(db: Session, payment: Payment, used: bool):
    r = db.scalar(select(CouponRedemption).where(CouponRedemption.payment_id == payment.id))
    if r and used:
        r.status = "used"  # even if it had been let go, as with a bank that confirms late
    elif r and r.status == "held":
        r.status = "released"
