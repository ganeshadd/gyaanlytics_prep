from datetime import timedelta

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .errors import AppError, forbidden, not_found
from .models import AuditLog, LoginSession, Membership, Organization, User, now
from .security import hash_token

COOKIE = "gyaan_session"


def client_ip(request: Request) -> str:
    if get_settings().trust_proxy_header:
        # Caddy overwrites X-Real-IP, so a visitor cannot forge it.
        forwarded = request.headers.get("x-real-ip")
        if forwarded:
            return forwarded[:64]
    return request.client.host if request.client else "unknown"


def current_session(request: Request, db: Session = Depends(get_db)) -> LoginSession:
    token = request.cookies.get(COOKIE)
    signed_out = AppError(401, "signed_out", "Your session has ended. Log in to continue.")
    if not token:
        raise signed_out
    session = db.scalar(select(LoginSession).where(LoginSession.token_hash == hash_token(token)))
    t = now()
    if not session or session.expires_at < t or session.last_seen_at < t - timedelta(hours=get_settings().session_idle_hours):
        raise signed_out
    if session.last_seen_at < t - timedelta(minutes=5):
        session.last_seen_at = t
        db.commit()
    return session


def current_user(session: LoginSession = Depends(current_session), db: Session = Depends(get_db)) -> User:
    user = db.get(User, session.user_id)
    if not user or user.status != "active":
        raise AppError(403, "suspended", "This account is suspended. Contact support to restore it.")
    return user


def platform_admin(user: User = Depends(current_user), session: LoginSession = Depends(current_session)) -> User:
    if not user.is_platform_admin:
        raise not_found()  # do not confirm that admin pages exist
    if (user.totp_enabled or get_settings().admin_require_2fa) and not session.passed_2fa:
        raise AppError(403, "two_step_required", "Turn on two-step login in Settings, then log in again to open administration.")
    return user


# ---------- Staff roles. The one place that says who may do what in administration. ----------
STAFF_ROLES = {
    "owner": {"label": "Owner", "about": "Everything, including prompts, AI models, prices, payment setup, settings and other administrators."},
    "finance": {"label": "Finance", "about": "Payments, refunds, payment approvals, invoices and exports. Gives, extends and ends plans and credits for people and workspaces."},
    "support": {"label": "Support", "about": "Help requests and reports. Can suspend or restore accounts, confirm emails and log people out. Can't see payments."},
}
PERMISSIONS = {
    "owner": {"*"},
    "finance": {"dashboard", "people.view", "people.plans", "payments", "workspaces"},
    "support": {"dashboard", "people.view", "people.help", "support", "reports"},
}


def role_of(user: User) -> str:
    return (user.admin_role or "owner") if user.is_platform_admin else ""


def can(user: User, permission: str) -> bool:
    perms = PERMISSIONS.get(role_of(user), set())
    return "*" in perms or permission in perms


def permissions(user: User) -> list[str]:
    if not user.is_platform_admin:
        return []
    perms = PERMISSIONS.get(role_of(user), set())
    every = sorted({p for ps in PERMISSIONS.values() for p in ps if p != "*"} | {"owner"})
    return every if "*" in perms else sorted(perms)


def staff(permission: str):
    """A route dependency: an administrator whose role includes this permission."""
    def check(user: User = Depends(platform_admin)) -> User:
        if not can(user, permission):
            raise forbidden(f"Your role ({STAFF_ROLES[role_of(user)]['label']}) can't do this. Ask an owner.")
        return user
    return check


def owner_admin(user: User = Depends(platform_admin)) -> User:
    """Prompts, AI models, prices, payment setup, settings and staff. Only owners."""
    if role_of(user) != "owner":
        raise forbidden("Only an owner administrator can do this. Ask an owner to make the change.")
    return user


def org_access(db: Session, user: User, org_id: str, *roles: str) -> tuple[Organization, Membership]:
    """The single gate to organization data. Outsiders get 404, so organization ids reveal nothing."""
    membership = db.scalar(select(Membership).where(Membership.organization_id == org_id, Membership.user_id == user.id))
    org = db.get(Organization, org_id) if membership else None
    if not org:
        raise not_found("That workspace")
    if roles and membership.role not in roles:
        raise forbidden("Your role in this workspace doesn't allow that.")
    return org, membership


def audit(db: Session, request: Request | None, actor: User | None, action: str, object_type="", object_id="", org_id=None, **detail):
    db.add(AuditLog(actor_id=actor.id if actor else None, actor_email=actor.email if actor else "system", action=action,
                    object_type=object_type, object_id=str(object_id), organization_id=org_id, detail=detail,
                    ip=client_ip(request) if request else ""))
