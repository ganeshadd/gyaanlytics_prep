import logging
from datetime import timedelta

import pyotp
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from .. import store
from ..access import current_subscription, load_access, start_free_plan, validity
from ..accounts import erase_account
from ..config import get_settings
from ..db import get_db
from ..deps import COOKIE, audit, client_ip, current_session, current_user, permissions
from ..errors import AppError
from ..inference import demo_active
from ..mailer import send_mail
from ..models import (AssessmentAttempt, Conversation, Document, LoginSession, Membership, Message, Notification, OneTimeToken,
                      Organization, Report, Subscription, TopicProgress, User, now)
from ..security import (check_totp, decrypt, encrypt, hash_password, hash_token, new_token, password_problem, verify_password)

router = APIRouter(tags=["Authentication"])
settings = get_settings()
log = logging.getLogger("gyaan.auth")


class Register(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(max_length=200)
    mobile: str | None = Field(None, max_length=20, pattern=r"^[+0-9 ()-]*$")
    account_type: str = Field("learner", pattern="^(learner|professional|trainer|institution)$")
    accept_terms: bool


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)
    code: str | None = Field(None, max_length=10)


class EmailOnly(BaseModel):
    email: EmailStr


class TokenOnly(BaseModel):
    token: str = Field(max_length=200)


class Reset(TokenOnly):
    password: str = Field(max_length=200)


class ChangePassword(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


class PasswordOnly(BaseModel):
    password: str = Field(max_length=200)


class Code(BaseModel):
    code: str = Field(max_length=10)


class Profile(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    mobile: str | None = Field(None, max_length=20, pattern=r"^[+0-9 ()-]*$")


def norm(email: str) -> str:
    return email.strip().lower()


def issue_link(db: Session, user: User, purpose: str, hours: int) -> str:
    db.execute(update(OneTimeToken).where(OneTimeToken.user_id == user.id, OneTimeToken.purpose == purpose, OneTimeToken.used_at.is_(None)).values(used_at=now()))
    token, hashed = new_token()
    db.add(OneTimeToken(user_id=user.id, purpose=purpose, token_hash=hashed, expires_at=now() + timedelta(hours=hours)))
    return token


def redeem(db: Session, token: str, purpose: str) -> User:
    row = db.scalar(select(OneTimeToken).where(OneTimeToken.token_hash == hash_token(token), OneTimeToken.purpose == purpose).with_for_update())
    if not row or row.used_at or row.expires_at < now():
        raise AppError(400, "link_expired", "This link has expired or was already used. Ask for a new one.")
    row.used_at = now()
    return db.get(User, row.user_id)


def send_verification(db: Session, user: User):
    token = issue_link(db, user, "verify", 24)
    db.commit()
    send_mail(user.email, "Confirm your email", f"Hello {user.name},\n\nConfirm your email to start using Gyaanlytics AI. The link works for 24 hours.",
              f"{settings.public_url}/verify#{token}")


def start_session(db: Session, request: Request, response: Response, user: User, passed_2fa: bool):
    token, hashed = new_token()
    life = timedelta(hours=settings.admin_session_hours) if user.is_platform_admin else timedelta(days=settings.session_days)
    db.add(LoginSession(user_id=user.id, token_hash=hashed, expires_at=now() + life, passed_2fa=passed_2fa,
                        device=request.headers.get("user-agent", "")[:160]))
    response.set_cookie(COOKIE, token, max_age=int(life.total_seconds()), httponly=True, secure=settings.is_prod, samesite="lax", path="/")


SENT = {"message": "Check your email for a link to continue."}


@router.post("/auth/register", status_code=202)
def register(body: Register, request: Request, db: Session = Depends(get_db)):
    store.limit("register", client_ip(request), 10, 3600)
    if not body.accept_terms:
        raise AppError(422, "terms", "Accept the terms and privacy policy to create an account.")
    email = norm(body.email)
    if problem := password_problem(body.password, email):
        raise AppError(422, "weak_password", problem)
    hashed = hash_password(body.password)
    existing = db.scalar(select(User).where(User.email == email))
    if existing:
        # Same answer either way, so this form can't be used to find out who has an account.
        store.limit("mail", email, 5, 3600)
        if existing.email_verified_at:
            send_mail(email, "You already have an account", "Someone tried to register with your email. If it was you, log in or reset your password.", f"{settings.public_url}/login")
        else:
            send_verification(db, existing)
        return SENT
    user = User(email=email, name=body.name.strip(), mobile=body.mobile or None, password_hash=hashed, account_type=body.account_type, terms_accepted_at=now())
    db.add(user)
    db.flush()
    start_free_plan(db, user.id)
    db.commit()
    send_verification(db, user)
    return SENT


@router.post("/auth/verify-email")
def verify_email(body: TokenOnly, db: Session = Depends(get_db)):
    user = redeem(db, body.token, "verify")
    user.email_verified_at = user.email_verified_at or now()
    db.commit()
    return {"message": "Email confirmed. You can log in now."}


@router.post("/auth/resend-verification", status_code=202)
def resend(body: EmailOnly, request: Request, db: Session = Depends(get_db)):
    store.limit("mail-ip", client_ip(request), 20, 3600)
    store.limit("mail", norm(body.email), 5, 3600)
    user = db.scalar(select(User).where(User.email == norm(body.email), User.status == "active"))
    if user and not user.email_verified_at:
        send_verification(db, user)
    return SENT


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response, db: Session = Depends(get_db)):
    ip, email = client_ip(request), norm(body.email)
    store.limit("login-ip", ip, 40, 900)
    store.limit("login-pair", f"{ip}|{email}", 8, 900)
    store.limit("login-email", email, 60, 900)
    user = db.scalar(select(User).where(User.email == email))
    if not verify_password(user.password_hash if user else None, body.password) or user.status == "deleted":
        audit(db, request, None, "login.failed", "user", user.id if user else "")
        db.commit()
        log.warning("login failed ip=%s", ip)
        raise AppError(401, "wrong_login", "That email and password don't match. Check both, or reset your password.")
    if user.status == "suspended":
        raise AppError(403, "suspended", "This account is suspended. Contact support to restore it.")
    if not user.email_verified_at:
        raise AppError(403, "unverified", "Confirm your email first. We can send the link again.")
    if user.totp_enabled:
        if not body.code:
            store.clear_limit("login-pair", f"{ip}|{email}")
            raise AppError(401, "code_required", "Enter the 6-digit code from your authenticator app.")
        store.limit("totp", user.id, 6, 900)
        step = check_totp(decrypt(user.totp_secret_enc), body.code, user.totp_last_step)
        if step is None:
            raise AppError(401, "wrong_code", "That code isn't right. Wait for the next one and try again.")
        user.totp_last_step = step
        store.clear_limit("totp", user.id)
    store.clear_limit("login-pair", f"{ip}|{email}")
    start_session(db, request, response, user, user.totp_enabled)
    if user.is_platform_admin:
        audit(db, request, user, "admin.login", "user", user.id)
    db.commit()
    return {"ok": True}


@router.post("/auth/logout")
def logout(response: Response, session: LoginSession = Depends(current_session), db: Session = Depends(get_db)):
    db.delete(session)
    db.commit()
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.post("/auth/forgot-password", status_code=202)
def forgot(body: EmailOnly, request: Request, db: Session = Depends(get_db)):
    store.limit("mail-ip", client_ip(request), 20, 3600)
    store.limit("mail", norm(body.email), 5, 3600)
    user = db.scalar(select(User).where(User.email == norm(body.email), User.status == "active"))
    if user:
        token = issue_link(db, user, "reset", 1)
        db.commit()
        send_mail(user.email, "Reset your password", "Use this link to choose a new password. It works for one hour. If you didn't ask for it, ignore this email.", f"{settings.public_url}/reset#{token}")
    return SENT


@router.post("/auth/reset-password")
def reset(body: Reset, db: Session = Depends(get_db)):
    if problem := password_problem(body.password):
        raise AppError(422, "weak_password", problem)
    user = redeem(db, body.token, "reset")
    user.password_hash = hash_password(body.password)
    user.email_verified_at = user.email_verified_at or now()
    db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
    db.commit()
    send_mail(user.email, "Your password was changed", "You were logged out everywhere. If this wasn't you, reset your password now.", f"{settings.public_url}/forgot")
    return {"message": "Password changed. Log in with your new password."}


# ---------- the signed-in person ----------
@router.get("/users/me", tags=["Users"])
def me(user: User = Depends(current_user), session: LoginSession = Depends(current_session), db: Session = Depends(get_db)):
    access = load_access(db, user)
    orgs = db.execute(select(Organization, Membership).join(Membership, Membership.organization_id == Organization.id)
                      .where(Membership.user_id == user.id).order_by(Organization.created_at)).all()
    from ..access import get_wallet
    wallet = get_wallet(db, user_id=user.id)
    unread = db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None)))
    return {"id": user.id, "name": user.name, "email": user.email, "mobile": user.mobile, "account_type": user.account_type,
            "is_platform_admin": user.is_platform_admin, "admin_role": (user.admin_role or "owner") if user.is_platform_admin else None, "two_step": user.totp_enabled,
            "admin_ready": user.is_platform_admin and (session.passed_2fa or not (user.totp_enabled or settings.admin_require_2fa)),
            "admin_perms": permissions(user),
            "plan": {"code": access.personal.plan.code, "name": access.personal.plan.name, "status": access.personal.status, **validity(access.personal)} if access.personal else None,
            "credits": {"balance": wallet.balance, "allowance": wallet.allowance, "refill_at": access.personal.credits_refresh_at if access.personal else None},
            "organizations": [{"id": o.id, "name": o.name, "kind": o.kind, "role": m.role, "has_seat": m.has_seat, "active": o.id in access.org_subs,
                               "plan": {"name": sub.plan.name, **validity(sub)} if sub else None}
                              for o, m in orgs for sub in [access.org_subs.get(o.id) or current_subscription(db, org_id=o.id)]],
            "unread": unread, "demo_engine": demo_active(), "sandbox_payments": settings.payments == "sandbox"}


@router.patch("/users/me", tags=["Users"])
def update_profile(body: Profile, user: User = Depends(current_user), db: Session = Depends(get_db)):
    user.name, user.mobile = body.name.strip(), body.mobile or None
    db.commit()
    return {"ok": True}


@router.post("/users/me/password", tags=["Users"])
def change_password(body: ChangePassword, user: User = Depends(current_user), session: LoginSession = Depends(current_session), db: Session = Depends(get_db)):
    store.limit("password", user.id, 8, 900)
    if not verify_password(user.password_hash, body.current_password):
        raise AppError(403, "wrong_password", "Your current password isn't right.")
    if problem := password_problem(body.new_password, user.email):
        raise AppError(422, "weak_password", problem)
    user.password_hash = hash_password(body.new_password)
    db.execute(delete(LoginSession).where(LoginSession.user_id == user.id, LoginSession.id != session.id))
    db.commit()
    send_mail(user.email, "Your password was changed", "Other devices were logged out. If this wasn't you, reset your password now.", f"{settings.public_url}/forgot")
    return {"ok": True}


@router.get("/users/me/sessions", tags=["Users"])
def sessions(user: User = Depends(current_user), session: LoginSession = Depends(current_session), db: Session = Depends(get_db)):
    rows = db.scalars(select(LoginSession).where(LoginSession.user_id == user.id, LoginSession.expires_at > now()).order_by(LoginSession.last_seen_at.desc()))
    return [{"id": s.id, "device": s.device, "last_seen_at": s.last_seen_at, "current": s.id == session.id} for s in rows]


@router.delete("/users/me/sessions/{session_id}", tags=["Users"])
def end_session(session_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(delete(LoginSession).where(LoginSession.id == session_id, LoginSession.user_id == user.id))
    db.commit()
    return {"ok": True}


@router.post("/users/me/two-step/start", tags=["Users"])
def two_step_start(body: PasswordOnly, user: User = Depends(current_user), db: Session = Depends(get_db)):
    store.limit("password", user.id, 8, 900)
    if not verify_password(user.password_hash, body.password):
        raise AppError(403, "wrong_password", "Your password isn't right.")
    if user.totp_enabled:
        raise AppError(409, "already_on", "Two-step login is already on.")
    secret = pyotp.random_base32()
    user.totp_secret_enc = encrypt(secret)
    db.commit()
    return {"secret": secret, "uri": pyotp.TOTP(secret).provisioning_uri(user.email, issuer_name="Gyaanlytics AI")}


@router.post("/users/me/two-step/confirm", tags=["Users"])
def two_step_confirm(body: Code, request: Request, user: User = Depends(current_user), session: LoginSession = Depends(current_session), db: Session = Depends(get_db)):
    store.limit("totp", user.id, 6, 900)
    step = check_totp(decrypt(user.totp_secret_enc), body.code, user.totp_last_step) if user.totp_secret_enc and not user.totp_enabled else None
    if step is None:
        raise AppError(422, "wrong_code", "That code isn't right. Check the app and try the next one.")
    user.totp_enabled, user.totp_last_step, session.passed_2fa = True, step, True
    db.execute(delete(LoginSession).where(LoginSession.user_id == user.id, LoginSession.id != session.id))
    audit(db, request, user, "two_step.enabled", "user", user.id)
    db.commit()
    return {"ok": True}


@router.post("/users/me/two-step/disable", tags=["Users"])
def two_step_disable(body: Login, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    store.limit("totp", user.id, 6, 900)
    if user.is_platform_admin and settings.admin_require_2fa:
        raise AppError(403, "required", "Administrators must keep two-step login on.")
    if not verify_password(user.password_hash, body.password) or check_totp(decrypt(user.totp_secret_enc or encrypt("A" * 32)), body.code or "", user.totp_last_step) is None:
        raise AppError(403, "wrong_code", "The password or code isn't right.")
    user.totp_enabled, user.totp_secret_enc = False, None
    audit(db, request, user, "two_step.disabled", "user", user.id)
    db.commit()
    return {"ok": True}


@router.get("/users/me/export", tags=["Users"])
def export(user: User = Depends(current_user), db: Session = Depends(get_db)):
    store.limit("export", user.id, 5, 3600)
    chats = db.scalars(select(Conversation).where(Conversation.user_id == user.id).order_by(Conversation.created_at)).all()
    messages: dict[str, list] = {}
    for m in db.scalars(select(Message).join(Conversation).where(Conversation.user_id == user.id).order_by(Message.position)):
        messages.setdefault(m.conversation_id, []).append({"role": m.role, "content": m.content, "at": m.created_at})
    return {"profile": {"name": user.name, "email": user.email, "mobile": user.mobile, "created_at": user.created_at},
            "conversations": [{"title": c.title, "created_at": c.created_at, "messages": messages.get(c.id, [])} for c in chats],
            "documents": [{"filename": d.filename, "uploaded_at": d.created_at} for d in db.scalars(select(Document).where(Document.user_id == user.id))],
            "learning": [{"subject": p.subject, "topic": p.topic, "status": p.status} for p in db.scalars(select(TopicProgress).where(TopicProgress.user_id == user.id))],
            "assessments": [{"subject": a.subject, "score": a.score, "answers": a.answers, "submitted_at": a.submitted_at}
                            for a in db.scalars(select(AssessmentAttempt).where(AssessmentAttempt.user_id == user.id))]}


@router.post("/users/me/delete", tags=["Users"])
def delete_account(body: PasswordOnly, request: Request, response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Erases personal data and content. Payment records are kept without a name, as accounts must be."""
    store.limit("password", user.id, 8, 900)
    if not verify_password(user.password_hash, body.password):
        raise AppError(403, "wrong_password", "Your password isn't right.")
    erase_account(db, user)
    audit(db, request, None, "account.deleted", "user", user.id)
    db.commit()
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/notifications", tags=["Users"])
def notifications(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Notification).where(Notification.user_id == user.id).order_by(Notification.created_at.desc()).limit(30))
    return [{"id": n.id, "title": n.title, "body": n.body, "link": n.link, "read": bool(n.read_at), "created_at": n.created_at} for n in rows]


@router.post("/notifications/read", tags=["Users"])
def read_notifications(user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None)).values(read_at=now()))
    db.commit()
    return {"ok": True}
