"""Help requests from learners, answered by staff in Administration > Support."""
from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import store
from ..config import get_settings
from ..db import get_db
from ..deps import audit, current_user, staff
from ..errors import AppError, not_found
from ..mailer import send_mail
from ..models import Notification, Ticket, TicketMessage, User, now
from ..site import get_site

router = APIRouter(tags=["Support"])
settings = get_settings()
CATEGORIES = {"billing": "Payments and plans", "technical": "Something isn't working", "account": "My account", "content": "An assistant's answers", "other": "Something else"}


class NewTicket(BaseModel):
    subject: str = Field(min_length=3, max_length=160)
    category: str = Field(pattern="^(billing|technical|account|content|other)$")
    message: str = Field(min_length=5, max_length=5000)


class Reply(BaseModel):
    message: str = Field(min_length=1, max_length=5000)


def ticket_out(db, t: Ticket, staff=False) -> dict:
    msgs = db.scalars(select(TicketMessage).where(TicketMessage.ticket_id == t.id).order_by(TicketMessage.created_at)).all()
    out = {"id": t.id, "subject": t.subject, "category": t.category, "category_name": CATEGORIES[t.category], "status": t.status, "created_at": t.created_at,
           "updated_at": t.updated_at, "messages": [{"from_staff": m.from_staff, "body": m.body, "at": m.created_at} for m in msgs]}
    if staff:
        u = db.get(User, t.user_id) if t.user_id else None
        out["person"] = {"id": u.id, "name": u.name, "email": u.email} if u else None
    return out


def mine(db, user, ticket_id) -> Ticket:
    t = db.scalar(select(Ticket).where(Ticket.id == ticket_id, Ticket.user_id == user.id))
    if not t:
        raise not_found("That request")
    return t


@router.get("/support/tickets")
def my_tickets(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Ticket).where(Ticket.user_id == user.id).order_by(Ticket.updated_at.desc()).limit(50))
    return {"categories": CATEGORIES, "support_email": get_site().support_email,
            "tickets": [{"id": t.id, "subject": t.subject, "status": t.status, "updated_at": t.updated_at} for t in rows]}


@router.post("/support/tickets", status_code=201)
def open_ticket(body: NewTicket, user: User = Depends(current_user), db: Session = Depends(get_db)):
    store.limit("ticket", user.id, 10, 86400)
    t = Ticket(user_id=user.id, subject=body.subject.strip(), category=body.category)
    db.add(t)
    db.flush()
    db.add(TicketMessage(ticket_id=t.id, author_id=user.id, body=body.message.strip()))
    db.commit()
    if get_site().support_email:
        send_mail(get_site().support_email, f"New help request: {t.subject}", f"{user.name} ({user.email}) wrote about {CATEGORIES[t.category].lower()}.",
                  f"{settings.public_url}/app/admin/support?ticket={t.id}")
    return {"id": t.id}


@router.get("/support/tickets/{ticket_id}")
def read_ticket(ticket_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return ticket_out(db, mine(db, user, ticket_id))


@router.post("/support/tickets/{ticket_id}/reply")
def reply(ticket_id: str, body: Reply, user: User = Depends(current_user), db: Session = Depends(get_db)):
    store.limit("ticket-reply", user.id, 60, 3600)
    t = mine(db, user, ticket_id)
    db.add(TicketMessage(ticket_id=t.id, author_id=user.id, body=body.message.strip()))
    t.status, t.updated_at = "open", now()  # replying reopens a closed request
    db.commit()
    return ticket_out(db, t)


@router.post("/support/tickets/{ticket_id}/close")
def close_mine(ticket_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    t = mine(db, user, ticket_id)
    t.status, t.updated_at = "closed", now()
    db.commit()
    return ticket_out(db, t)


# ---------- staff ----------
@router.get("/admin/support", tags=["Admin"])
def inbox(status: str = Query("open", pattern="^(open|answered|closed|all)$"), staff: User = Depends(staff("support")), db: Session = Depends(get_db)):
    q = select(Ticket, User.name, User.email).outerjoin(User, User.id == Ticket.user_id)
    if status != "all":
        q = q.where(Ticket.status == status)
    counts = dict(db.execute(select(Ticket.status, func.count()).group_by(Ticket.status)).all())
    return {"counts": counts, "tickets": [{"id": t.id, "subject": t.subject, "category": CATEGORIES[t.category], "status": t.status, "updated_at": t.updated_at,
                                           "person": n or "Deleted account", "email": e or ""} for t, n, e in db.execute(q.order_by(Ticket.updated_at.desc()).limit(200))]}


@router.get("/admin/support/{ticket_id}", tags=["Admin"])
def staff_read(ticket_id: str, staff: User = Depends(staff("support")), db: Session = Depends(get_db)):
    t = db.get(Ticket, ticket_id)
    if not t:
        raise not_found("That request")
    return ticket_out(db, t, staff=True)


class StaffReply(Reply):
    close: bool = False


@router.post("/admin/support/{ticket_id}/reply", tags=["Admin"])
def staff_reply(ticket_id: str, body: StaffReply, request: Request, staff: User = Depends(staff("support")), db: Session = Depends(get_db)):
    t = db.get(Ticket, ticket_id)
    if not t:
        raise not_found("That request")
    db.add(TicketMessage(ticket_id=t.id, author_id=staff.id, from_staff=True, body=body.message.strip()))
    t.status, t.updated_at = "closed" if body.close else "answered", now()
    person = db.get(User, t.user_id) if t.user_id else None
    if person and person.status == "active":
        db.add(Notification(user_id=person.id, title=f"Reply to “{t.subject}”", body=body.message.strip()[:200], link=f"/app/help?ticket={t.id}"))
        send_mail(person.email, f"Re: {t.subject}", body.message.strip(), f"{settings.public_url}/app/help?ticket={t.id}")
    audit(db, request, staff, "support.replied", "ticket", t.id)
    db.commit()
    return ticket_out(db, t, staff=True)


class StatusIn(BaseModel):
    status: str = Field(pattern="^(open|closed)$")


@router.post("/admin/support/{ticket_id}/status", tags=["Admin"])
def staff_status(ticket_id: str, body: StatusIn, staff: User = Depends(staff("support")), db: Session = Depends(get_db)):
    t = db.get(Ticket, ticket_id)
    if not t:
        raise not_found("That request")
    t.status, t.updated_at = body.status, now()
    db.commit()
    return ticket_out(db, t, staff=True)
