import json
import logging
import smtplib
import ssl
from datetime import timedelta
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr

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
    # Inboxes distrust mail without these, so they're always set here rather than left to the mail server.
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=parseaddr(s.mail_from)[1].rpartition("@")[2] or None)
    msg["Auto-Submitted"] = "auto-generated"  # stops out-of-office replies
    msg.set_content(body + (f"\n\n{link}" if link else "") + "\n\nGyaanlytics AI")
    connect = smtplib.SMTP_SSL if s.smtp_security == "ssl" else smtplib.SMTP
    extra = {"context": ssl.create_default_context()} if s.smtp_security == "ssl" else {}
    with connect(s.smtp_host, s.smtp_port, timeout=20, **extra) as server:
        if s.smtp_security == "starttls":
            server.starttls(context=ssl.create_default_context())
        if s.smtp_user:
            server.login(s.smtp_user, s.smtp_password)
        server.send_message(msg)


def send_now(to: str, subject: str, body: str) -> str:
    """Sends straight away, for the admin's test button. Returns "" or what went wrong, without secrets."""
    if not get_settings().smtp_host:
        send_mail(to, subject, body)
        return ""
    try:
        _deliver(to, subject, body, "")
        return ""
    except smtplib.SMTPAuthenticationError:
        return "The mail server refused the username or password."
    except smtplib.SMTPRecipientsRefused:
        return "The mail server refused the address."
    except (OSError, smtplib.SMTPException) as e:
        return f"Couldn't send: {type(e).__name__}. Check SMTP_HOST, SMTP_PORT and SMTP_SECURITY, and that the mail service is running."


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
