"""College and trainer workspaces in administration: their plan, seats and credits, and the special cases staff handle."""
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import billing
from ..access import add_months, current_subscription, get_wallet, grant_allowance, validity
from ..db import get_db
from ..deps import audit, can, staff
from ..errors import AppError, not_found
from ..models import AuditLog, Membership, Organization, Payment, Plan, Subscription, User, now

router = APIRouter(prefix="/admin/workspaces", tags=["Admin"])


def seats_used(db: Session, org_id: str) -> int:
    return db.scalar(select(func.count()).select_from(Membership).where(Membership.organization_id == org_id, Membership.has_seat)) or 0


def plan_out(sub: Subscription | None) -> dict | None:
    return {"name": sub.plan.name, "code": sub.plan.code, "seats": sub.plan.seats, "status": sub.status, **validity(sub)} if sub else None


@router.get("")
def list_workspaces(q: str = "", user: User = Depends(staff("workspaces")), db: Session = Depends(get_db)):
    stmt = select(Organization).order_by(Organization.created_at.desc()).limit(200)
    if q.strip():
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(Organization.name).like(like), func.lower(Organization.billing_name).like(like)))
    out = []
    for o in db.scalars(stmt):
        sub, wallet = current_subscription(db, org_id=o.id), get_wallet(db, org_id=o.id)
        members = db.scalar(select(func.count()).select_from(Membership).where(Membership.organization_id == o.id))
        out.append({"id": o.id, "name": o.name, "kind": o.kind, "members": members, "seats_used": seats_used(db, o.id), "plan": plan_out(sub),
                    "credits": wallet.balance, "created_at": o.created_at})
    return out


@router.get("/{org_id}")
def workspace(org_id: str, user: User = Depends(staff("workspaces")), db: Session = Depends(get_db)):
    o = db.get(Organization, org_id)
    if not o:
        raise not_found("That workspace")
    sub, wallet = current_subscription(db, org_id=o.id), get_wallet(db, org_id=o.id)
    subs = db.scalars(select(Subscription).where(Subscription.organization_id == o.id).order_by(Subscription.created_at.desc()).limit(12)).all()
    admins = db.execute(select(User.id, User.name, User.email).join(Membership, Membership.user_id == User.id)
                        .where(Membership.organization_id == o.id, Membership.role == "admin")).all()
    pays = db.execute(select(Payment, Plan.name).join(Plan, Plan.id == Payment.plan_id).where(Payment.organization_id == o.id, Payment.status != "created")
                      .order_by(Payment.created_at.desc()).limit(20)).all() if can(user, "payments") else []
    history = db.scalars(select(AuditLog).where(AuditLog.object_id == o.id).order_by(AuditLog.created_at.desc()).limit(25))
    return {"id": o.id, "name": o.name, "kind": o.kind, "billing_name": o.billing_name, "gstin": o.billing_gstin, "created_at": o.created_at,
            "members": db.scalar(select(func.count()).select_from(Membership).where(Membership.organization_id == o.id)), "seats_used": seats_used(db, o.id),
            "plan": plan_out(sub), "credits": {"balance": wallet.balance, "allowance": wallet.allowance},
            "suspended_plan": any(s.status == "suspended" for s in subs),
            "plans": [{"name": s.plan.name, "status": s.status, "source": s.source, "start": s.period_start, "end": s.period_end} for s in subs],
            "admins": [{"id": i, "name": n, "email": e} for i, n, e in admins],
            "payments": [{"id": p.id, "plan": n, "amount_paise": p.amount_paise, "status": p.status, "invoice": p.invoice_number, "date": p.paid_at or p.created_at}
                         for p, n in pays] if can(user, "payments") else None,
            "offer": [{"code": p.code, "name": p.name, "seats": p.seats} for p in db.scalars(select(Plan).where(Plan.audience == "b2b", Plan.price_paise > 0).order_by(Plan.seats))],
            "history": [{"at": h.created_at, "by": h.actor_email, "action": h.action} for h in history]}


class Action(BaseModel):
    action: str = Field(pattern="^(grant_plan|extend|adjust_credits|suspend_plan|restore_plan|end_plan)$")
    reason: str = Field(min_length=3, max_length=300)
    plan: str | None = Field(None, max_length=40)
    days: int | None = Field(None, ge=1, le=730)
    credits: int | None = Field(None, ge=-10_000_000, le=10_000_000)


@router.post("/{org_id}/actions")
def act(org_id: str, body: Action, request: Request, user: User = Depends(staff("workspaces")), db: Session = Depends(get_db)):
    o = db.get(Organization, org_id)
    if not o:
        raise not_found("That workspace")
    sub, a = current_subscription(db, org_id=o.id), body.action
    if a == "grant_plan":
        plan = db.scalar(select(Plan).where(Plan.code == body.plan, Plan.audience == "b2b", Plan.price_paise > 0))
        if not plan or not body.days:
            raise AppError(422, "missing", "Choose a workspace plan and a number of days.")
        if seats_used(db, o.id) > plan.seats:
            raise AppError(409, "too_few_seats", f"{seats_used(db, o.id)} people have seats, more than {plan.name} allows. Choose a bigger plan, or ask the workspace to free seats.")
        if billing.is_paid(sub) and sub.source == "payment":
            raise AppError(409, "has_paid_plan", "This workspace is on a paid plan. Extend it instead, so it doesn't lose what it paid for.")
        if sub:
            sub.status = "replaced"
        new = Subscription(organization_id=o.id, plan_id=plan.id, source="promotion", cancel_at_period_end=True,
                           period_end=now() + timedelta(days=body.days), credits_refresh_at=add_months(now(), 1))
        new.plan = plan
        db.add(new)
        grant_allowance(db, new)
        billing.tell(db, None, o.id, f"{plan.name} added to {o.name}", f"Our team gave {o.name} {plan.name} ({plan.seats} seats) for {billing.plural_days(body.days)}, until {new.period_end:%d %B %Y}.")
    elif a == "extend":
        if not billing.is_paid(sub) or not body.days:
            raise AppError(409, "no_paid_plan", "There's no dated plan to extend. Give the workspace a plan instead.")
        sub.period_end = max(sub.period_end, now()) + timedelta(days=body.days)
        sub.status, sub.reminded_days = "active", None
        billing.tell(db, None, o.id, f"{sub.plan.name} extended", f"Our team extended {o.name}'s plan by {billing.plural_days(body.days)}. It now runs until {sub.period_end:%d %B %Y}.")
    elif a == "adjust_credits":
        if not body.credits:
            raise AppError(422, "missing", "Enter how many credits to add, or a negative number to remove.")
        wallet = get_wallet(db, org_id=o.id, lock=True)
        wallet.balance = max(0, wallet.balance + body.credits)
        wallet.allowance = max(wallet.allowance, wallet.balance)
        wallet.notified_percent = 0
        if body.credits > 0:
            billing.tell(db, None, o.id, f"{body.credits:,} credits added", f"Our team added {body.credits:,} credits to {o.name}. It now has {wallet.balance:,}.", email=False)
    elif a == "suspend_plan":
        if not sub:
            raise AppError(409, "no_plan", "There's no active plan to suspend.")
        sub.status = "suspended"
    elif a == "restore_plan":
        held = db.scalar(select(Subscription).where(Subscription.organization_id == o.id, Subscription.status == "suspended").order_by(Subscription.created_at.desc()).limit(1))
        if not held or (sub and billing.is_paid(sub)):
            raise AppError(409, "no_plan", "There's no suspended plan to restore.")
        if sub:
            sub.status = "replaced"
        held.status = "active"
    elif a == "end_plan":
        if not billing.is_paid(sub):
            raise AppError(409, "no_plan", "There's no paid plan to end.")
        billing.end_subscription(db, sub, "expired")
    audit(db, request, user, f"workspace.{a}", "organization", o.id, **body.model_dump(exclude={"action"}, exclude_none=True))
    db.commit()
    return {"ok": True}
