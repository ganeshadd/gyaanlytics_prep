from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import store
from ..access import current_subscription, get_wallet
from ..config import get_settings
from ..db import get_db
from ..deps import audit, current_user, org_access
from ..errors import AppError, not_found
from ..mailer import send_mail
from ..models import (AssessmentAttempt, Assistant, Cohort, CohortAssistant, CohortMember, Invitation, Membership,
                      Organization, TopicProgress, UsageRecord, User, now)
from ..security import hash_token, new_token

router = APIRouter(tags=["Organizations"])
settings = get_settings()


class OrgIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    kind: str = Field("institution", pattern="^(institution|trainer)$")


class CohortIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    trainer_id: str | None = Field(None, max_length=36)


class AssignIn(BaseModel):
    assistant_ids: list[str] = Field(max_length=50)


class InviteIn(BaseModel):
    emails: list[EmailStr] = Field(min_length=1, max_length=100)
    role: str = Field("learner", pattern="^(learner|trainer|admin)$")
    cohort_id: str | None = Field(None, max_length=36)


class MemberIn(BaseModel):
    role: str | None = Field(None, pattern="^(learner|trainer|admin)$")
    has_seat: bool | None = None
    cohort_ids: list[str] | None = Field(None, max_length=50)


class TokenIn(BaseModel):
    token: str = Field(max_length=200)


def my_cohorts(org: Organization, membership: Membership):
    """Admins see every cohort. Trainers see only those assigned to them."""
    q = select(Cohort).where(Cohort.organization_id == org.id)
    return q if membership.role == "admin" else q.where(Cohort.trainer_id == membership.user_id)


def get_cohort(db, org, membership, cohort_id) -> Cohort:
    c = db.scalar(my_cohorts(org, membership).where(Cohort.id == cohort_id))
    if not c:
        raise not_found("That cohort")
    return c


def seats(db, org_id) -> tuple[int, int]:
    sub = current_subscription(db, org_id=org_id)
    used = db.scalar(select(func.count()).select_from(Membership).where(Membership.organization_id == org_id, Membership.has_seat))
    return used, sub.plan.seats if sub else 0


def give_seat(db, membership: Membership):
    used, total = seats(db, membership.organization_id)
    get_wallet(db, org_id=membership.organization_id, lock=True)  # one seat change at a time in each workspace
    used = db.scalar(select(func.count()).select_from(Membership).where(Membership.organization_id == membership.organization_id, Membership.has_seat))
    if not membership.has_seat and used >= total:
        raise AppError(409, "no_seats", "All seats are taken. Free one, or move to a bigger plan." if total
                       else "Choose a plan for this workspace before giving out seats.")
    membership.has_seat = True


def last_admin(db, org_id, user_id) -> bool:
    return not db.scalar(select(func.count()).select_from(Membership).where(
        Membership.organization_id == org_id, Membership.role == "admin", Membership.user_id != user_id))


@router.post("/organizations", status_code=201)
def create(body: OrgIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    store.limit("org", user.id, 5, 86400)
    org = Organization(name=body.name.strip(), kind=body.kind)
    db.add(org)
    db.flush()
    db.add(Membership(organization_id=org.id, user_id=user.id, role="admin"))
    get_wallet(db, org_id=org.id)
    audit(db, request, user, "organization.created", "organization", org.id, org_id=org.id)
    db.commit()
    return {"id": org.id}


@router.get("/organizations/{org_id}")
def overview(org_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, me = org_access(db, user, org_id, "admin", "trainer")
    cohorts = db.scalars(my_cohorts(org, me).order_by(Cohort.created_at)).all()
    ids = [c.id for c in cohorts]
    members = db.execute(select(CohortMember.cohort_id, CohortMember.user_id).where(CohortMember.cohort_id.in_(ids))).all()
    assigned = db.execute(select(CohortAssistant.cohort_id, CohortAssistant.assistant_id).where(CohortAssistant.cohort_id.in_(ids))).all()
    people = select(User, Membership).join(Membership, Membership.user_id == User.id).where(Membership.organization_id == org.id)
    if me.role != "admin":
        people = people.where(User.id.in_([u for _, u in members] + [user.id]))
    used, total = seats(db, org.id)
    wallet = get_wallet(db, org_id=org.id)
    invites = db.scalars(select(Invitation).where(Invitation.organization_id == org.id, Invitation.accepted_at.is_(None),
                                                  Invitation.expires_at > now()).order_by(Invitation.created_at.desc()))
    catalogue = db.scalars(select(Assistant).where(Assistant.published_version_id.is_not(None), Assistant.is_available, Assistant.archived_at.is_(None)).order_by(Assistant.position))
    return {
        "id": org.id, "name": org.name, "kind": org.kind, "role": me.role, "seats": {"used": used, "total": total},
        "credits": {"balance": wallet.balance, "allowance": wallet.allowance},
        "cohorts": [{"id": c.id, "name": c.name, "trainer_id": c.trainer_id, "members": sum(1 for x, _ in members if x == c.id),
                     "assistant_ids": [a for x, a in assigned if x == c.id]} for c in cohorts],
        "members": [{"user_id": u.id, "name": u.name, "email": u.email, "role": m.role, "has_seat": m.has_seat,
                     "cohort_ids": [c for c, x in members if x == u.id]} for u, m in db.execute(people.order_by(User.name))],
        "invitations": [{"id": i.id, "email": i.email, "role": i.role} for i in invites if me.role == "admin" or i.cohort_id in ids],
        "assistants": [{"id": a.id, "name": a.name, "cover": a.cover} for a in catalogue],
    }


@router.post("/organizations/{org_id}/cohorts", status_code=201)
def create_cohort(org_id: str, body: CohortIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, me = org_access(db, user, org_id, "admin", "trainer")
    trainer = user.id if me.role == "trainer" else body.trainer_id
    if trainer and not db.scalar(select(Membership.id).where(Membership.organization_id == org.id, Membership.user_id == trainer, Membership.role != "learner")):
        raise not_found("That trainer")
    c = Cohort(organization_id=org.id, name=body.name.strip(), trainer_id=trainer)
    db.add(c)
    db.flush()
    audit(db, request, user, "cohort.created", "cohort", c.id, org_id=org.id, name=c.name)
    db.commit()
    return {"id": c.id}


@router.delete("/organizations/{org_id}/cohorts/{cohort_id}")
def delete_cohort(org_id: str, cohort_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, me = org_access(db, user, org_id, "admin", "trainer")
    c = get_cohort(db, org, me, cohort_id)
    audit(db, request, user, "cohort.deleted", "cohort", c.id, org_id=org.id, name=c.name)
    db.delete(c)
    db.commit()
    return {"ok": True}


@router.put("/organizations/{org_id}/cohorts/{cohort_id}/assistants")
def assign(org_id: str, cohort_id: str, body: AssignIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, me = org_access(db, user, org_id, "admin", "trainer")
    c = get_cohort(db, org, me, cohort_id)
    valid = set(db.scalars(select(Assistant.id).where(Assistant.id.in_(body.assistant_ids))))
    db.execute(delete(CohortAssistant).where(CohortAssistant.cohort_id == c.id))
    db.add_all([CohortAssistant(cohort_id=c.id, assistant_id=a) for a in valid])
    audit(db, request, user, "cohort.assistants_changed", "cohort", c.id, org_id=org.id, count=len(valid))
    db.commit()
    return {"ok": True}


@router.post("/organizations/{org_id}/invitations", status_code=201)
def invite(org_id: str, body: InviteIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, me = org_access(db, user, org_id, "admin", "trainer")
    if me.role == "trainer" and (body.role != "learner" or not body.cohort_id):
        raise AppError(403, "forbidden", "Trainers can invite learners into their own cohorts.")
    if body.cohort_id:
        get_cohort(db, org, me, body.cohort_id)
    store.limit("invite", org.id, 20, 3600)
    links = []
    for email in {str(e).strip().lower() for e in body.emails}:
        token, hashed = new_token()
        db.execute(delete(Invitation).where(Invitation.organization_id == org.id, Invitation.email == email, Invitation.accepted_at.is_(None)))
        db.add(Invitation(organization_id=org.id, cohort_id=body.cohort_id, email=email, role=body.role, token_hash=hashed,
                          expires_at=now() + timedelta(days=14)))
        links.append((email, token))
    audit(db, request, user, "members.invited", "organization", org.id, org_id=org.id, count=len(links), role=body.role)
    db.commit()
    for email, token in links:
        send_mail(email, f"Join {org.name} on Gyaanlytics AI", f"{user.name} invited you to {org.name} as a {body.role}. The link works for 14 days.",
                  f"{settings.public_url}/join#{token}")
    return {"ok": True}


@router.delete("/organizations/{org_id}/invitations/{invitation_id}")
def revoke(org_id: str, invitation_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org_access(db, user, org_id, "admin")
    db.execute(delete(Invitation).where(Invitation.id == invitation_id, Invitation.organization_id == org_id))
    db.commit()
    return {"ok": True}


@router.post("/invitations/accept")
def accept(body: TokenIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    inv = db.scalar(select(Invitation).where(Invitation.token_hash == hash_token(body.token)).with_for_update())
    if not inv or inv.accepted_at or inv.expires_at < now():
        raise AppError(400, "link_expired", "This invitation has expired or was already used. Ask for a new one.")
    if inv.email != user.email:
        raise AppError(403, "wrong_account", "This invitation was sent to a different email address. Log in with that address to accept it.")
    m = db.scalar(select(Membership).where(Membership.organization_id == inv.organization_id, Membership.user_id == user.id))
    if not m:
        m = Membership(organization_id=inv.organization_id, user_id=user.id, role=inv.role)
        db.add(m)
        db.flush()
    inv.accepted_at = now()
    if inv.cohort_id and not db.scalar(select(CohortMember.id).where(CohortMember.cohort_id == inv.cohort_id, CohortMember.user_id == user.id)):
        db.add(CohortMember(cohort_id=inv.cohort_id, user_id=user.id))
    try:
        give_seat(db, m)
    except AppError:
        pass  # they join without a seat; an admin can give one later
    audit(db, request, user, "member.joined", "user", user.id, org_id=inv.organization_id)
    db.commit()
    return {"organization": db.get(Organization, inv.organization_id).name, "has_seat": m.has_seat}


@router.patch("/organizations/{org_id}/members/{user_id}")
def edit_member(org_id: str, user_id: str, body: MemberIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, me = org_access(db, user, org_id, "admin", "trainer")
    m = db.scalar(select(Membership).where(Membership.organization_id == org.id, Membership.user_id == user_id))
    if not m:
        raise not_found("That member")
    if me.role != "admin" and (body.role is not None or body.has_seat is not None):
        raise AppError(403, "forbidden", "Only workspace admins can change roles and seats.")
    if body.role and body.role != m.role:
        if m.role == "admin" and last_admin(db, org.id, user_id):
            raise AppError(409, "last_admin", "A workspace needs at least one admin.")
        m.role = body.role
    if body.has_seat is True:
        give_seat(db, m)
    elif body.has_seat is False:
        m.has_seat = False
    if body.cohort_ids is not None:
        manageable = {c.id for c in db.scalars(my_cohorts(org, me))}
        # A trainer may only reach learners they already teach.
        if me.role != "admin" and not db.scalar(select(CohortMember.id).where(CohortMember.user_id == user_id, CohortMember.cohort_id.in_(manageable)).limit(1)):
            raise not_found("That member")
        db.execute(delete(CohortMember).where(CohortMember.user_id == user_id, CohortMember.cohort_id.in_(manageable)))
        db.add_all([CohortMember(cohort_id=c, user_id=user_id) for c in set(body.cohort_ids) & manageable])
    audit(db, request, user, "member.changed", "user", user_id, org_id=org.id, **body.model_dump(exclude_none=True))
    db.commit()
    return {"ok": True}


@router.delete("/organizations/{org_id}/members/{user_id}")
def remove_member(org_id: str, user_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    roles = () if user_id == user.id else ("admin",)  # anyone may leave; only admins remove others
    org, _ = org_access(db, user, org_id, *roles)
    if last_admin(db, org.id, user_id):
        raise AppError(409, "last_admin", "A workspace needs at least one admin.")
    db.execute(delete(CohortMember).where(CohortMember.user_id == user_id, CohortMember.cohort_id.in_(select(Cohort.id).where(Cohort.organization_id == org.id))))
    db.execute(delete(Membership).where(Membership.organization_id == org.id, Membership.user_id == user_id))
    audit(db, request, user, "member.removed", "user", user_id, org_id=org.id)
    db.commit()
    return {"ok": True}


@router.get("/organizations/{org_id}/analytics")
def analytics(org_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Activity and marks only. No route gives a trainer a learner's conversations."""
    org, me = org_access(db, user, org_id, "admin", "trainer")
    cohorts = db.scalars(my_cohorts(org, me).order_by(Cohort.name)).all()
    links = db.execute(select(CohortMember.cohort_id, CohortMember.user_id).where(CohortMember.cohort_id.in_([c.id for c in cohorts]))).all()
    people = select(User.id, User.name).join(Membership, Membership.user_id == User.id).where(Membership.organization_id == org.id, Membership.role == "learner")
    if me.role != "admin":
        people = people.where(User.id.in_([u for _, u in links]))
    learners = db.execute(people.order_by(User.name)).all()
    ids = [i for i, _ in learners]
    since = now() - timedelta(days=30)
    in_org = (UsageRecord.organization_id == org.id, UsageRecord.user_id.in_(ids), UsageRecord.created_at >= since)
    used = {u: (n, int(c or 0), last) for u, n, c, last in db.execute(
        select(UsageRecord.user_id, func.count(), func.sum(UsageRecord.credits), func.max(UsageRecord.created_at)).where(*in_org).group_by(UsageRecord.user_id))}
    marks = {u: (n, round(float(s))) for u, n, s in db.execute(
        select(AssessmentAttempt.user_id, func.count(), func.avg(AssessmentAttempt.score))
        .where(AssessmentAttempt.user_id.in_(ids), AssessmentAttempt.submitted_at >= since).group_by(AssessmentAttempt.user_id))}
    topics = {u: n for u, n in db.execute(select(TopicProgress.user_id, func.count()).where(
        TopicProgress.user_id.in_(ids), TopicProgress.status == "done").group_by(TopicProgress.user_id))}
    by_assistant = db.execute(select(Assistant.name, func.count()).join(UsageRecord, UsageRecord.assistant_id == Assistant.id)
                              .where(*in_org).group_by(Assistant.name).order_by(func.count().desc())).all()
    rows = []
    for i, name in learners:
        replies, credits, last = used.get(i, (0, 0, None))
        checks, average = marks.get(i, (0, None))
        rows.append({"user_id": i, "name": name, "replies": replies, "credits": credits, "last_active": last, "checks": checks,
                     "average": average, "topics_done": topics.get(i, 0)})
    active = {r["user_id"] for r in rows if r["replies"] or r["checks"]}
    return {"learners": rows, "active": len(active), "assistants": [{"name": n, "replies": c} for n, c in by_assistant],
            "cohorts": [{"name": c.name, "members": sum(x == c.id for x, _ in links), "active": sum(x == c.id and u in active for x, u in links)} for c in cohorts]}
