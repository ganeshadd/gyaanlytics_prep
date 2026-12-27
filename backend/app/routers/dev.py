"""Development only. main.py does not mount this router in production."""
import json
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import current_user
from ..errors import not_found
from ..mailer import DEV_BOX
from ..models import Payment, User
from .. import paymentcfg
from ..security import sign_webhook
from ..store import r
from .billing import accept_webhook, payment_status

router = APIRouter(prefix="/dev", tags=["Development"])


@router.get("/mailbox")
def mailbox():
    return [json.loads(m) for m in r.lrange(DEV_BOX, 0, 49)]


class Pay(BaseModel):
    succeed: bool
    payment_id: str = Field(max_length=36)


def deliver(db, event):
    raw = json.dumps(event).encode()
    return accept_webhook(db, raw, sign_webhook(raw, paymentcfg.keys().webhook_secret))


@router.post("/pay")
def pay(body: Pay, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Plays the part of Razorpay: builds and signs a webhook, then sends it down the real path."""
    payment_status(body.payment_id, user, db)
    p = db.get(Payment, body.payment_id)
    if p.provider != "sandbox":
        raise not_found("That payment")
    entity = {"id": "pay_sandbox_" + uuid.uuid4().hex[:16], "order_id": p.provider_order_id, "amount": p.amount_paise, "currency": "INR"}
    if not body.succeed:
        entity["error_description"] = "The bank declined the payment."
    return deliver(db, {"event": "payment.captured" if body.succeed else "payment.failed", "payload": {"payment": {"entity": entity}}})
