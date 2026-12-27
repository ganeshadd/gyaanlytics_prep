from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from .errors import AppError
from .models import (AssessmentAttempt, Conversation, Document, LoginSession, Membership, Notification, OneTimeToken, Report, Subscription,
                     TopicProgress, User, UserNote)


def erase_account(db: Session, user: User):
    """Erases personal data and content. Payment records stay, without a name, because tax law requires them."""
    if user.is_platform_admin:
        raise AppError(409, "admin_account", "Remove the administrator role first.")
    for m in db.scalars(select(Membership).where(Membership.user_id == user.id, Membership.role == "admin")):
        others = db.scalar(select(func.count()).select_from(Membership).where(Membership.organization_id == m.organization_id, Membership.role == "admin",
                                                                              Membership.user_id != user.id))
        if not others:
            raise AppError(409, "last_admin", "This person is the only admin of a workspace. Make someone else an admin there first.")
    from .rag import delete_document
    for doc in db.scalars(select(Document).where(Document.user_id == user.id)).all():
        delete_document(db, doc)
    db.execute(delete(Report).where(Report.user_id == user.id))
    for model in (Conversation, TopicProgress, AssessmentAttempt, Membership, Notification, LoginSession, OneTimeToken, UserNote):
        db.execute(delete(model).where(model.user_id == user.id))
    db.execute(update(Subscription).where(Subscription.user_id == user.id, Subscription.status.in_(("active", "grace"))).values(status="expired"))
    user.email, user.name, user.mobile, user.billing_state = f"deleted-{user.id}@invalid", "Deleted account", None, None
    user.password_hash, user.totp_secret_enc, user.totp_enabled, user.status = "!", None, False, "deleted"
