import math
import uuid
from datetime import timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .access import LIVE, add_months, current_subscription, grant_allowance, is_live, owner_filter, start_free_plan
from .config import get_settings
from .errors import AppError
from .mailer import send_mail
from . import coupons, invoices, paymentcfg
from .models import AuditLog, Coupon, Membership, Notification, Payment, PaymentLink, Plan, Subscription, User, WebhookEvent, now
from .site import get_site, split_gst

settings = get_settings()


def renew_window() -> timedelta:
    """People can always pay from the day of their first reminder."""
    return timedelta(days=max([7, *get_site().reminder_days]))


def renewal_opens(sub: Subscription):
    return sub.period_end if sub.next_plan_id else sub.period_end - renew_window()


def can_renew(sub: Subscription | None) -> bool:
    return is_paid(sub) and now() >= renewal_opens(sub)


def people_for(db: Session, user_id, org_id) -> list[str]:
    if user_id:
        return [user_id]
    return list(db.scalars(select(Membership.user_id).where(Membership.organization_id == org_id, Membership.role == "admin")))


def tell(db: Session, user_id, org_id, title, body, email=True):
    link = "/app/plans" if user_id else "/app/workspace"
    for person in people_for(db, user_id, org_id):
        db.add(Notification(user_id=person, title=title, body=body, link=link))
        if email:
            send_mail(db.get(User, person).email, title, body, settings.public_url + link)


def plural_days(n: int) -> str:
    return "1 day" if n == 1 else f"{n} days"


def is_paid(sub: Subscription | None) -> bool:
    return bool(sub and sub.period_end is not None)


def move_kind(current: Subscription | None, plan: Plan) -> str:
    """new | renew | upgrade | downgrade"""
    if not is_paid(current):
        return "new"
    old = current.plan
    if plan.id == (current.next_plan_id or old.id):
        return "renew"
    if plan.id == old.id:
        return "keep"
    if plan.tier > old.tier or (plan.tier == old.tier and (plan.period_months, plan.seats) > (old.period_months, old.seats)):
        return "upgrade"
    return "downgrade"


def quote(current: Subscription | None, plan: Plan, coupon: Coupon | None = None) -> dict:
    """The amount is always worked out here. The browser never sends a price."""
    kind = move_kind(current, plan)
    credit = 0
    if kind == "upgrade" and current.source == "payment" and current.period_end > now():
        left = (current.period_end - now()) / (current.period_end - current.period_start)
        credit = min(math.floor(current.plan.price_paise * min(max(left, 0), 1)), plan.price_paise)
    after_credit = plan.price_paise - credit
    off = coupons.discount(coupon, after_credit) if coupon else 0
    amount = after_credit - off
    if 0 < amount < 100:  # Razorpay can't take less than ₹1, so the last few paise are given away
        off, amount = off + amount, 0
    return {**split_gst(amount, get_site().gst_percent), "kind": kind, "price_paise": plan.price_paise, "credit_paise": credit, "discount_paise": off,
            "coupon": {"code": coupon.code, "description": coupons.describe(coupon)} if coupon else None, "amount_paise": amount}


def create_checkout(db: Session, plan: Plan, user_id=None, org_id=None, coupon_code: str = "", buyer: dict | None = None,
                    link: PaymentLink | None = None, reference: str = "") -> tuple[Payment, dict]:
    """A Razorpay order, or with a link, a payment the payer says they've made, waiting for staff to approve."""
    current = current_subscription(db, user_id, org_id)
    coupon = coupons.find(db, coupon_code, plan, user_id, org_id, lock=True) if coupon_code else None
    q = quote(current, plan, coupon)
    if q["kind"] == "downgrade":
        raise AppError(409, "downgrade", "Schedule this change instead. It starts when your current plan ends.")
    if q["kind"] in ("renew", "keep"):
        if q["kind"] == "keep":
            raise AppError(409, "scheduled_change", "A plan change is scheduled. Undo it first to renew this plan.")
        opens = renewal_opens(current)
        if now() < opens:
            raise AppError(409, "too_early", f"You can pay for this from {opens:%d %B %Y}.")
    k = paymentcfg.keys()
    if q["amount_paise"] == 0:
        order_id, link = "coupon_" + uuid.uuid4().hex[:16], None
    elif link:
        order_id = "link_" + uuid.uuid4().hex[:16]
    elif settings.payments == "razorpay":
        if not k.ready:
            raise AppError(503, "payments_not_set_up", "Online payments aren't switched on yet. Please try again later, or write to support.")
        try:
            res = httpx.post("https://api.razorpay.com/v1/orders", auth=(k.key_id, k.key_secret),
                             json={"amount": q["amount_paise"], "currency": "INR", "receipt": uuid.uuid4().hex[:32]}, timeout=15)
            res.raise_for_status()
            order_id = res.json()["id"]
        except (httpx.HTTPError, KeyError, ValueError):
            raise AppError(502, "payment_provider", "Razorpay didn't respond. You have not been charged. Try again.")
    else:
        order_id = "order_sandbox_" + uuid.uuid4().hex[:16]
    buyer = buyer or {}
    payment = Payment(user_id=user_id, organization_id=org_id, plan_id=plan.id, amount_paise=q["amount_paise"], gst_percent=q["gst_percent"],
                      list_amount_paise=plan.price_paise, credit_paise=q["credit_paise"], discount_paise=q["discount_paise"],
                      coupon_id=coupon.id if coupon else None, provider="coupon" if q["amount_paise"] == 0 else "link" if link else settings.payments,
                      provider_order_id=order_id, buyer_name=buyer.get("name", "")[:160], buyer_state=buyer.get("state") or None,
                      buyer_gstin=buyer.get("gstin") or None, link_id=link.id if link else None, reference=reference or None,
                      status="claimed" if link else "created")
    db.add(payment)
    db.flush()
    if coupon:
        coupons.hold(db, coupon, payment)
    if q["amount_paise"] == 0:  # fully covered by the coupon: nothing to pay, so the plan starts now
        mark_paid(db, payment, "coupon_" + payment.id[:8])
    db.commit()
    return payment, q


def mark_paid(db: Session, payment: Payment, provider_payment_id: str):
    payment.status, payment.paid_at = "paid", now()
    payment.provider_payment_id, payment.failure_reason = provider_payment_id, None
    coupons.settle(db, payment, used=True)
    invoices.assign(db, payment)
    activate(db, payment)


def mark_failed(db: Session, payment: Payment, reason: str, status: str = "failed", notify: bool = True):
    payment.status, payment.failure_reason = status, reason[:300]
    coupons.settle(db, payment, used=False)
    if notify:
        tell(db, payment.user_id, payment.organization_id, "Payment didn't go through", f"{payment.failure_reason} Nothing changed on your plan. You can try again.")


def activate(db: Session, payment: Payment):
    plan = db.get(Plan, payment.plan_id)
    who = dict(user_id=payment.user_id, org_id=payment.organization_id)
    current = db.scalar(select(Subscription).where(owner_filter(Subscription, **who), Subscription.status.in_(LIVE))
                        .order_by(Subscription.created_at.desc()).limit(1).with_for_update(of=Subscription))
    if current and not is_live(current):
        current.status = "expired"
        current = None
    t = now()
    if current and move_kind(current, plan) == "renew":
        was_over = current.period_end <= t or plan.id != current.plan_id
        current.period_end = add_months(t if was_over else current.period_end, plan.period_months)
        current.plan_id, current.plan = plan.id, plan
        current.status, current.next_plan_id = "active", None
        current.cancel_at_period_end, current.reminded_days, current.source = False, None, "payment"
        if was_over:
            current.period_start = t
            grant_allowance(db, current)
        sub = current
    else:
        if current:
            current.status = "replaced"
        sub = Subscription(user_id=payment.user_id, organization_id=payment.organization_id, plan_id=plan.id, period_start=t,
                           period_end=add_months(t, plan.period_months), credits_refresh_at=add_months(t, 1))
        sub.plan = plan
        db.add(sub)
        grant_allowance(db, sub)
    db.flush()
    payment.subscription_id = sub.id
    tell(db, payment.user_id, payment.organization_id, f"{plan.name} is active",
         f"We received ₹{payment.amount_paise / 100:,.2f}. Your plan runs until {sub.period_end:%d %B %Y}.")


def end_subscription(db: Session, sub: Subscription, status: str):
    sub.status = status
    db.flush()
    if sub.user_id:
        start_free_plan(db, sub.user_id)
    else:
        from .access import get_wallet
        w = get_wallet(db, org_id=sub.organization_id, lock=True)
        w.balance = w.allowance = 0


def handle_event(db: Session, event: dict):
    """Called only after the webhook signature has been checked."""
    kind = event.get("event", "")
    payload = event.get("payload", {})
    entity = payload.get("payment", {}).get("entity", {})
    if kind in ("payment.captured", "payment.failed"):
        payment = db.scalar(select(Payment).where(Payment.provider_order_id == str(entity.get("order_id"))).with_for_update())
        if not payment or payment.status in ("paid", "refunded"):
            return
        if kind == "payment.failed":
            if payment.status == "created":  # a later successful attempt on the same order still wins
                mark_failed(db, payment, str(entity.get("error_description") or "The bank declined the payment."))
            return
        if entity.get("amount") != payment.amount_paise or entity.get("currency") != payment.currency:
            db.add(AuditLog(actor_email="system", action="payment.amount_mismatch", object_type="payment", object_id=payment.id,
                            detail={"expected": payment.amount_paise, "received": entity.get("amount")}))
            return
        mark_paid(db, payment, str(entity.get("id")))
    elif kind == "refund.processed":
        refund = payload.get("refund", {}).get("entity", {})
        payment = db.scalar(select(Payment).where(Payment.provider_payment_id == str(refund.get("payment_id"))).with_for_update())
        if not payment or payment.status != "paid":
            return
        if refund.get("amount") != payment.amount_paise:
            db.add(AuditLog(actor_email="system", action="payment.partial_refund", object_type="payment", object_id=payment.id,
                            detail={"amount": refund.get("amount")}))
            return
        mark_refunded(db, payment)


def mark_refunded(db: Session, payment: Payment, manual: bool = False):
    payment.status = "refunded"
    sub = db.get(Subscription, payment.subscription_id) if payment.subscription_id else None
    if sub and sub.status in LIVE:
        end_subscription(db, sub, "refunded")
    how = "Our team has sent it back the way you paid" if manual else "It's on its way back to your original payment method"
    tell(db, payment.user_id, payment.organization_id, "Refund processed", f"₹{payment.amount_paise / 100:,.2f} refunded. {how}. The plan it paid for has ended.")


def request_refund(payment: Payment):
    """Ask the provider. Our records change only when its signed webhook confirms."""
    if payment.provider == "coupon":
        raise AppError(409, "nothing_paid", "This plan was free with a coupon, so there's no money to refund. End the plan from the person's page instead.")
    if payment.provider == "razorpay":
        k = paymentcfg.keys()
        try:
            httpx.post(f"https://api.razorpay.com/v1/payments/{payment.provider_payment_id}/refund", timeout=15,
                       auth=(k.key_id, k.key_secret), json={"amount": payment.amount_paise}).raise_for_status()
        except httpx.HTTPError:
            raise AppError(502, "payment_provider", "Razorpay didn't accept the refund. Check the payment in the Razorpay dashboard.")


def sweep(db: Session) -> int:
    """Reminders, grace period, expiry. Safe to run as often as you like."""
    t, changed, site = now(), 0, get_site()
    subs = db.scalars(select(Subscription).where(Subscription.status.in_(LIVE), Subscription.period_end.is_not(None),
                                                 Subscription.period_end < t + renew_window())
                      .with_for_update(skip_locked=True, of=Subscription)).all()
    for sub in subs:
        who = (sub.user_id, sub.organization_id)
        name = sub.plan.name
        if sub.period_end > t:
            left = math.ceil((sub.period_end - t) / timedelta(days=1))
            due = min((d for d in site.reminder_days if d >= left), default=None)
            # One message for each reminder day. If the worker was down, only the latest is sent.
            if not sub.cancel_at_period_end and due is not None and (sub.reminded_days is None or due < sub.reminded_days):
                sub.reminded_days = due
                later = db.get(Plan, sub.next_plan_id) if sub.next_plan_id else None
                when = "tomorrow" if left == 1 else f"in {left} days, on {sub.period_end:%d %B}"
                tell(db, *who, f"{name} ends {when}", f"You can pay for {later.name} from {sub.period_end:%d %B}." if later else site.reminder_message)
                changed += 1
        elif not is_live(sub):
            end_subscription(db, sub, "expired")
            tell(db, *who, f"{name} has ended", "Your chats and documents are still here. Choose a plan to carry on.")
            changed += 1
        elif sub.status == "active":
            sub.status = "grace"
            tell(db, *who, f"Renew {name} to keep access",
                 f"Your plan ended on {sub.period_end:%d %B}. You have {plural_days(site.grace_days)} from that date before access stops.")
            changed += 1
    db.commit()
    return changed


def reconcile(db: Session) -> int:
    """Catches payments whose webhook never arrived, by asking Razorpay directly. Also expires abandoned checkouts."""
    t, fixed = now(), 0
    k = paymentcfg.keys()
    rows = db.scalars(select(Payment).where(Payment.status == "created", Payment.created_at < t - timedelta(minutes=3),
                                            (Payment.checked_at.is_(None)) | (Payment.checked_at < t - timedelta(minutes=10)))
                      .order_by(Payment.created_at).limit(50).with_for_update(skip_locked=True)).all()
    for p in rows:
        p.checked_at = t
        if p.provider == "razorpay" and k.key_id and k.key_secret:
            try:
                res = httpx.get(f"https://api.razorpay.com/v1/orders/{p.provider_order_id}/payments", auth=(k.key_id, k.key_secret), timeout=10)
                res.raise_for_status()
                items = res.json().get("items", [])
            except (httpx.HTTPError, ValueError):
                continue  # try again next round
            done = next((i for i in items if i.get("status") == "captured"), None)
            if done:
                db.add(WebhookEvent(event_id=f"reconcile:{done.get('id')}", event_type="payment.captured", payload={"source": "reconcile", "payment": done}))
                handle_event(db, {"event": "payment.captured", "payload": {"payment": {"entity": done}}})
                fixed += 1
                continue
            if any(i.get("status") == "authorized" for i in items):
                continue  # Razorpay captures it shortly, if auto-capture is on
        if p.created_at < t - timedelta(hours=48):
            mark_failed(db, p, "The checkout wasn't completed.", status="expired", notify=False)
            fixed += 1
    db.commit()
    return fixed
