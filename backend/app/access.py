"""Who may use what, and which credit balance pays for it."""
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from .errors import AppError
from .models import (Assistant, CohortAssistant, CohortMember, Document, Membership, Notification, Plan, Subscription,
                     User, Wallet, now)
from .site import get_site

LIVE = ("active", "grace")


def add_months(d: datetime, months: int) -> datetime:
    import calendar
    index = d.month - 1 + months
    year, month = d.year + index // 12, index % 12 + 1
    return d.replace(year=year, month=month, day=min(d.day, calendar.monthrange(year, month)[1]))


def owner_filter(model, user_id=None, org_id=None):
    return model.user_id == user_id if user_id else model.organization_id == org_id


def is_live(sub: Subscription) -> bool:
    """Checked on every request, so access ends on time even if the background sweep is late."""
    if sub.status not in LIVE:
        return False
    if sub.period_end is None:
        return True
    limit = sub.period_end if sub.cancel_at_period_end else sub.period_end + timedelta(days=get_site().grace_days)
    return now() < limit


def get_wallet(db: Session, user_id=None, org_id=None, lock=False) -> Wallet:
    q = select(Wallet).where(owner_filter(Wallet, user_id, org_id))
    wallet = db.scalar(q.with_for_update().execution_options(populate_existing=True) if lock else q)
    if not wallet:
        wallet = Wallet(user_id=user_id, organization_id=org_id)
        db.add(wallet)
        db.flush()
    return wallet


def grant_allowance(db: Session, sub: Subscription):
    wallet = get_wallet(db, sub.user_id, sub.organization_id, lock=True)
    wallet.allowance = wallet.balance = sub.plan.monthly_credits
    wallet.notified_percent = 0
    sub.credits_refresh_at = add_months(now(), 1)


def start_free_plan(db: Session, user_id: str) -> Subscription:
    plan = db.scalar(select(Plan).where(Plan.code == "free"))
    sub = Subscription(user_id=user_id, plan_id=plan.id, source="free", credits_refresh_at=add_months(now(), 1))
    sub.plan = plan
    db.add(sub)
    grant_allowance(db, sub)
    return sub


def current_subscription(db: Session, user_id=None, org_id=None) -> Subscription | None:
    sub = db.scalar(select(Subscription).where(owner_filter(Subscription, user_id, org_id), Subscription.status.in_(LIVE))
                    .order_by(Subscription.created_at.desc()).limit(1))
    if not sub or not is_live(sub):
        return None
    # Monthly refill. Not during the grace period: that only keeps the door open.
    if sub.credits_refresh_at <= now() and (sub.period_end is None or sub.period_end > now()):
        sub = db.scalar(select(Subscription).where(Subscription.id == sub.id).with_for_update(of=Subscription).execution_options(populate_existing=True))
        if sub.credits_refresh_at <= now():
            grant_allowance(db, sub)
        db.commit()
    return sub


def validity(sub: Subscription | None) -> dict | None:
    """What the person sees about how long their plan lasts. One place, so every screen says the same."""
    if not sub:
        return None
    base = {"valid_until": sub.period_end, "refill_at": sub.credits_refresh_at, "source": sub.source}
    if sub.period_end is None:
        return {**base, "state": "free", "days_left": None, "grace_until": None}
    days = (sub.period_end - now()).total_seconds() / 86400
    grace_until = None if sub.cancel_at_period_end else sub.period_end + timedelta(days=get_site().grace_days)
    if sub.status == "grace" or days <= 0:
        state = "grace"
    elif sub.cancel_at_period_end:
        state = "ending"
    elif days <= 7:
        state = "renew_soon"
    else:
        state = "active"
    import math
    return {**base, "state": state, "days_left": max(0, math.ceil(days)), "grace_until": grace_until if state == "grace" else None}


@dataclass
class Payer:
    subscription: Subscription
    wallet: Wallet
    organization_id: str | None


@dataclass
class Access:
    user: User
    personal: Subscription | None
    org_subs: dict[str, Subscription]
    memberships: dict[str, Membership]
    assigned: dict[str, set[str]]  # assistant id -> organization ids that provide it

    def org_for(self, assistant: Assistant) -> str | None:
        for org_id in self.org_subs:
            if org_id in self.assigned.get(assistant.id, ()) or self.memberships[org_id].role in ("admin", "trainer"):
                return org_id
        return None

    def allowed(self, assistant: Assistant) -> bool:
        return bool(self.org_for(assistant)) or bool(self.personal and self.personal.plan.tier >= assistant.min_tier)


def load_access(db: Session, user: User) -> Access:
    from .models import Cohort
    memberships = {m.organization_id: m for m in db.scalars(select(Membership).where(Membership.user_id == user.id, Membership.has_seat))}
    org_subs = {}
    for org_id in memberships:
        sub = current_subscription(db, org_id=org_id)
        if sub:
            org_subs[org_id] = sub
    assigned: dict[str, set[str]] = {}
    if org_subs:
        rows = db.execute(select(CohortAssistant.assistant_id, Cohort.organization_id)
                          .join(Cohort, Cohort.id == CohortAssistant.cohort_id)
                          .join(CohortMember, CohortMember.cohort_id == Cohort.id)
                          .where(CohortMember.user_id == user.id, Cohort.organization_id.in_(org_subs)))
        for assistant_id, org_id in rows:
            assigned.setdefault(assistant_id, set()).add(org_id)
    return Access(user, current_subscription(db, user_id=user.id), org_subs, memberships, assigned)


def require_payer(db: Session, user: User, assistant: Assistant) -> Payer:
    if not assistant.is_available or not assistant.published_version_id or assistant.archived_at:
        raise AppError(409, "assistant_unavailable", f"{assistant.name} is switched off at the moment. Try another assistant.")
    access = load_access(db, user)
    org_id = access.org_for(assistant)
    if org_id:
        return Payer(access.org_subs[org_id], get_wallet(db, org_id=org_id), org_id)
    if access.allowed(assistant):
        return Payer(access.personal, get_wallet(db, user_id=user.id), None)
    raise AppError(402, "plan_required", f"{assistant.name} isn't part of your plan. Upgrade to use it.")


def take_credits(db: Session, wallet_id: str, amount: int) -> bool:
    """Atomic: two requests at once can never spend the same credits."""
    done = db.execute(update(Wallet).where(Wallet.id == wallet_id, Wallet.balance >= amount)
                      .values(balance=Wallet.balance - amount).execution_options(synchronize_session=False)).rowcount
    db.commit()
    return done == 1


def return_credits(db: Session, wallet_id: str, amount: int):
    if amount > 0:
        db.execute(update(Wallet).where(Wallet.id == wallet_id).values(balance=Wallet.balance + amount)
                   .execution_options(synchronize_session=False))


def notify_usage(db: Session, wallet_id: str):
    wallet = db.scalar(select(Wallet).where(Wallet.id == wallet_id).with_for_update().execution_options(populate_existing=True))
    if not wallet or wallet.allowance <= 0:
        return
    used = 100 * (wallet.allowance - wallet.balance) // wallet.allowance
    reached = max((p for p in (50, 80, 100) if used >= p), default=0)
    if reached <= wallet.notified_percent:
        return
    wallet.notified_percent = reached
    if wallet.user_id:
        people, whose, link = [wallet.user_id], "your", "/app/usage"
    else:
        people = list(db.scalars(select(Membership.user_id).where(Membership.organization_id == wallet.organization_id, Membership.role == "admin")))
        whose, link = "your workspace's", "/app/workspace"
    title = f"All of {whose} credits are used" if reached == 100 else f"{reached}% of {whose} credits used"
    for person in people:
        db.add(Notification(user_id=person, title=title, body="Credits refill every month. A bigger plan gives you more now.", link=link))


def visible_documents(db: Session, user: User):
    """The only query that decides which documents a person can read or search."""
    org_ids = list(db.scalars(select(Membership.organization_id).where(
        Membership.user_id == user.id, or_(Membership.has_seat, Membership.role.in_(("admin", "trainer"))))))
    return select(Document).where(or_(Document.user_id == user.id, Document.organization_id.in_(org_ids)))
