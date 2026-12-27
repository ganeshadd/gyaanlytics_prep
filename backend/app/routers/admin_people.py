"""One person's page in administration, and the special cases staff handle for them."""
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from .. import billing
from ..access import add_months, current_subscription, get_wallet, grant_allowance
from ..accounts import erase_account
from ..config import get_settings
from ..db import get_db
from ..deps import audit, can, role_of, staff
from ..errors import AppError, forbidden, not_found
from ..mailer import send_mail
from ..models import (AuditLog, LoginSession, Membership, Organization, Payment, Plan, Subscription, Ticket, UsageRecord, User, UserNote, now)
from ..routers.auth import send_verification

router = APIRouter(prefix="/admin/users", tags=["Admin"])
settings = get_settings()
HELP_ACTIONS = {"suspend", "restore", "verify_email", "resend_verification", "logout_everywhere"}
PLAN_ACTIONS = {"grant_plan", "extend", "adjust_credits", "suspend_plan", "restore_plan", "end_plan"}
OWNER_ACTIONS = {"reset_two_step", "change_email", "set_admin_role", "delete_account"}


def needed(action: str) -> str:
    return "people.help" if action in HELP_ACTIONS else "people.plans" if action in PLAN_ACTIONS else "owner"


def allowed_actions(staff_user: User) -> list[str]:
    return sorted(a for a in HELP_ACTIONS | PLAN_ACTIONS | OWNER_ACTIONS if can(staff_user, needed(a)))


def person(db, user_id) -> User:
    u = db.get(User, user_id)
    if not u or u.status == "deleted":
        raise not_found("That person")
    return u


@router.get("/{user_id}")
def detail(user_id: str, staff_user: User = Depends(staff("people.view")), db: Session = Depends(get_db)):
    u = person(db, user_id)
    see_money = can(staff_user, "payments")
    subs = db.scalars(select(Subscription).where(Subscription.user_id == u.id).order_by(Subscription.created_at.desc()).limit(12)).all()
    pays = db.execute(select(Payment, Plan.name).join(Plan, Plan.id == Payment.plan_id).where(Payment.user_id == u.id, Payment.status != "created")
                      .order_by(Payment.created_at.desc()).limit(20)).all()
    since = now() - timedelta(days=30)
    replies, credits = db.execute(select(func.count(), func.coalesce(func.sum(UsageRecord.credits), 0)).where(UsageRecord.user_id == u.id, UsageRecord.created_at >= since)).one()
    last_seen = db.scalar(select(func.max(LoginSession.last_seen_at)).where(LoginSession.user_id == u.id))
    orgs = db.execute(select(Organization.name, Membership.role, Membership.has_seat).join(Membership, Membership.organization_id == Organization.id).where(Membership.user_id == u.id)).all()
    wallet = get_wallet(db, user_id=u.id)
    current = current_subscription(db, user_id=u.id)
    history = db.scalars(select(AuditLog).where(or_(AuditLog.object_id == u.id, AuditLog.actor_id == u.id)).order_by(AuditLog.created_at.desc()).limit(25))
    return {
        "id": u.id, "name": u.name, "email": u.email, "mobile": u.mobile, "status": u.status, "account_type": u.account_type, "verified": bool(u.email_verified_at),
        "two_step": u.totp_enabled, "admin_role": (u.admin_role or "owner") if u.is_platform_admin else None, "created_at": u.created_at, "last_seen_at": last_seen,
        "credits": {"balance": wallet.balance, "allowance": wallet.allowance}, "usage_30_days": {"replies": replies, "credits": int(credits)},
        "plan": {"name": current.plan.name, "status": current.status, "period_end": current.period_end, "source": current.source} if current else None,
        "suspended_plan": any(s.status == "suspended" for s in subs),
        "plans": [{"name": s.plan.name, "status": s.status, "source": s.source, "start": s.period_start, "end": s.period_end} for s in subs],
        "payments": [{"id": p.id, "plan": n, "amount_paise": p.amount_paise, "status": p.status, "invoice": p.invoice_number, "date": p.paid_at or p.created_at}
                     for p, n in pays] if see_money else None,
        "workspaces": [{"name": n, "role": r, "seat": s} for n, r, s in orgs],
        "notes": [{"id": n.id, "by": n.author_email, "body": n.body, "at": n.created_at} for n in db.scalars(select(UserNote).where(UserNote.user_id == u.id).order_by(UserNote.created_at.desc()))],
        "tickets": [{"id": t.id, "subject": t.subject, "status": t.status, "at": t.updated_at} for t in db.scalars(select(Ticket).where(Ticket.user_id == u.id).order_by(Ticket.updated_at.desc()).limit(10))],
        "history": [{"at": h.created_at, "by": h.actor_email, "action": h.action} for h in history],
        "can": allowed_actions(staff_user),
    }


class Action(BaseModel):
    action: str = Field(pattern="^(suspend|restore|verify_email|resend_verification|logout_everywhere|reset_two_step|change_email|set_admin_role|"
                                "grant_plan|extend|adjust_credits|suspend_plan|restore_plan|end_plan|delete_account)$")
    reason: str = Field(min_length=3, max_length=300)
    plan: str | None = Field(None, max_length=40)
    days: int | None = Field(None, ge=1, le=366)
    credits: int | None = Field(None, ge=-1_000_000, le=1_000_000)
    email: EmailStr | None = None
    role: str | None = Field(None, pattern="^(owner|finance|support|none)$")
    confirm: str | None = Field(None, max_length=254)


def owners_left(db, without: str) -> int:
    return db.scalar(select(func.count()).select_from(User).where(User.is_platform_admin, or_(User.admin_role == "owner", User.admin_role.is_(None)),
                                                                  User.status == "active", User.id != without))


@router.post("/{user_id}/actions")
def act(user_id: str, body: Action, request: Request, staff_user: User = Depends(staff("people.view")), db: Session = Depends(get_db)):
    target = person(db, user_id)
    if body.action not in allowed_actions(staff_user):
        raise forbidden("Your role can't do this. Ask an owner administrator.")
    if target.id == staff_user.id and body.action in ("suspend", "set_admin_role", "delete_account", "reset_two_step", *PLAN_ACTIONS):
        raise AppError(409, "self", "You can't do this to your own account. Ask another administrator.")
    if target.is_platform_admin and role_of(staff_user) != "owner" and body.action in ("suspend", "logout_everywhere", *PLAN_ACTIONS):
        raise forbidden("Only an owner can change other administrators' accounts.")
    sub = current_subscription(db, user_id=target.id)
    a = body.action
    detail = body.model_dump(exclude={"action", "confirm"}, exclude_none=True)
    if a == "suspend":
        target.status = "suspended"
        db.execute(delete(LoginSession).where(LoginSession.user_id == target.id))
    elif a == "restore":
        target.status = "active"
    elif a == "verify_email":
        target.email_verified_at = target.email_verified_at or now()
    elif a == "resend_verification":
        if target.email_verified_at:
            raise AppError(409, "verified", "This email address is already confirmed.")
        send_verification(db, target)
    elif a == "logout_everywhere":
        db.execute(delete(LoginSession).where(LoginSession.user_id == target.id))
    elif a == "reset_two_step":
        if not target.totp_enabled:
            raise AppError(409, "off", "Two-step login is already off for this person.")
        target.totp_enabled, target.totp_secret_enc = False, None
        db.execute(delete(LoginSession).where(LoginSession.user_id == target.id))
        send_mail(target.email, "Two-step login was turned off", "Our team turned off two-step login on your account at your request. Turn it on again in Settings.",
                  f"{settings.public_url}/app/settings")
    elif a == "change_email":
        new = str(body.email or "").strip().lower()
        if not new:
            raise AppError(422, "missing", "Enter the new email address.")
        if db.scalar(select(User.id).where(User.email == new)):
            raise AppError(409, "taken", "Another account already uses that email address.")
        old, target.email = target.email, new
        db.execute(delete(LoginSession).where(LoginSession.user_id == target.id))
        detail["old_email"] = old
        send_mail(old, "Your login email was changed", f"Your Gyaanlytics AI login is now {new}. If you didn't ask for this, reply to this email straight away.")
        send_mail(new, "This is now your login email", "Our team changed your Gyaanlytics AI login to this address. Log in with it from now on.", f"{settings.public_url}/login")
    elif a == "set_admin_role":
        if not body.role:
            raise AppError(422, "missing", "Choose a role.")
        if target.is_platform_admin and (target.admin_role or "owner") == "owner" and body.role != "owner" and not owners_left(db, target.id):
            raise AppError(409, "last_owner", "There must always be at least one owner.")
        if body.role != "none" and not target.email_verified_at:
            raise AppError(409, "unverified", "This person must confirm their email address before becoming an administrator.")
        target.is_platform_admin, target.admin_role = body.role != "none", None if body.role == "none" else body.role
        db.execute(delete(LoginSession).where(LoginSession.user_id == target.id))  # new rights take effect at the next login
    elif a == "grant_plan":
        plan = db.scalar(select(Plan).where(Plan.code == body.plan, Plan.audience == "b2c", Plan.price_paise > 0))
        if not plan or not body.days:
            raise AppError(422, "missing", "Choose a plan and a number of days.")
        if billing.is_paid(sub) and sub.source == "payment":
            raise AppError(409, "has_paid_plan", "This person is on a paid plan. Extend it instead, so they don't lose what they paid for.")
        if sub:
            sub.status = "replaced"
        new_sub = Subscription(user_id=target.id, plan_id=plan.id, source="promotion", cancel_at_period_end=True,
                               period_end=now() + timedelta(days=body.days), credits_refresh_at=add_months(now(), 1))
        new_sub.plan = plan
        db.add(new_sub)
        grant_allowance(db, new_sub)
        send_mail(target.email, f"You've been given {plan.name}", f"Our team gave you {plan.name} for {body.days} days. Enjoy!", f"{settings.public_url}/app")
    elif a == "extend":
        if not billing.is_paid(sub) or not body.days:
            raise AppError(409, "no_paid_plan", "There's no dated plan to extend.")
        sub.period_end = max(sub.period_end, now()) + timedelta(days=body.days)
        sub.status, sub.reminded_days = "active", None
        billing.tell(db, target.id, None, f"{sub.plan.name} extended", f"Our team extended your plan by {billing.plural_days(body.days)}. It now runs until {sub.period_end:%d %B %Y}.")
    elif a == "adjust_credits":
        if not body.credits:
            raise AppError(422, "missing", "Enter how many credits to add, or a negative number to remove.")
        wallet = get_wallet(db, user_id=target.id, lock=True)
        wallet.balance = max(0, wallet.balance + body.credits)
        wallet.allowance = max(wallet.allowance, wallet.balance)
        wallet.notified_percent = 0
        if body.credits > 0:
            billing.tell(db, target.id, None, f"{body.credits:,} credits added", f"Our team added {body.credits:,} credits. You now have {wallet.balance:,}.", email=False)
    elif a == "suspend_plan":
        if not sub:
            raise AppError(409, "no_plan", "There's no active plan to suspend.")
        sub.status = "suspended"
    elif a == "restore_plan":
        held = db.scalar(select(Subscription).where(Subscription.user_id == target.id, Subscription.status == "suspended").order_by(Subscription.created_at.desc()).limit(1))
        if not held or (sub and billing.is_paid(sub)):
            raise AppError(409, "no_plan", "There's no suspended plan to restore.")
        if sub:
            sub.status = "replaced"  # the free plan that filled the gap
        held.status = "active"
    elif a == "end_plan":
        if not billing.is_paid(sub):
            raise AppError(409, "no_plan", "There's no paid plan to end.")
        billing.end_subscription(db, sub, "expired")
    elif a == "delete_account":
        if (body.confirm or "").strip().lower() != target.email:
            raise AppError(422, "confirm", "Type the person's email address to confirm.")
        erase_account(db, target)
    audit(db, request, staff_user, f"user.{a}", "user", target.id, **detail)
    db.commit()
    return {"ok": True}


class NoteIn(BaseModel):
    body: str = Field(min_length=2, max_length=1000)


@router.post("/{user_id}/notes", status_code=201)
def add_note(user_id: str, body: NoteIn, staff_user: User = Depends(staff("people.view")), db: Session = Depends(get_db)):
    u = person(db, user_id)
    db.add(UserNote(user_id=u.id, author_email=staff_user.email, body=body.body.strip()))
    db.commit()
    return {"ok": True}
