import json
import logging
import smtplib
import ssl
from datetime import timedelta
from email.message import EmailMessage

from sqlalchemy import select

from .config import get_settings
from .store import r

log = logging.getLogger("gyaan.mail")
DEV_BOX = "dev:mailbox"
RETRY_MINUTES = [1, 5, 30, 120, 360]


def send_mail(to: str, subject: str, body: str, link: str = ""):
    """Queues an email. The worker sends it and retries if the mail server is down."""
    if not get_settings().smtp_host:
        # Development only: production refuses to start without SMTP. Read it at /dev/mailbox.
        r.lpush(DEV_BOX, json.dumps({"to": to, "subject": subject, "body": body, "link": link}))
        r.ltrim(DEV_BOX, 0, 49)
        return
    from .db import SessionLocal
    from .models import Outbox
    with SessionLocal() as db:  # its own transaction, so the email is queued even if the caller's isn't committed yet
        db.add(Outbox(to=to, subject=subject[:200], body=body, link=link[:500]))
        db.commit()


def _deliver(to, subject, body, link):
    s = get_settings()
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s.mail_from, to, subject
    msg.set_content(body + (f"\n\n{link}" if link else "") + "\n\nGyaanlytics AI")
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as server:
        server.starttls(context=ssl.create_default_context())
        if s.smtp_user:
            server.login(s.smtp_user, s.smtp_password)
        server.send_message(msg)


def flush_outbox(limit: int = 30) -> int:
    from .db import SessionLocal
    from .models import Outbox, now
    sent = 0
    with SessionLocal() as db:
        rows = db.scalars(select(Outbox).where(Outbox.sent_at.is_(None), Outbox.next_try_at <= now(), Outbox.attempts < len(RETRY_MINUTES) + 1)
                          .order_by(Outbox.next_try_at).limit(limit).with_for_update(skip_locked=True)).all()
        for m in rows:
            try:
                _deliver(m.to, m.subject, m.body, m.link)
                m.sent_at, m.error = now(), None
                sent += 1
            except (OSError, smtplib.SMTPException) as e:
                m.error = type(e).__name__  # never the body or link
                m.next_try_at = now() + timedelta(minutes=RETRY_MINUTES[min(m.attempts, len(RETRY_MINUTES) - 1)])
                log.warning("mail delivery failed, will retry")
            m.attempts += 1
        db.commit()
    return sent
