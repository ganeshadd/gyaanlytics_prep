import json
import logging
import smtplib
import ssl
from datetime import timedelta
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr

from sqlalchemy import select

from .store import r

log = logging.getLogger("gyaan.mail")
DEV_BOX = "dev:mailbox"
RETRY_MINUTES = [1, 5, 30, 120, 360]


def send_mail(to: str, subject: str, body: str, link: str = ""):
    """Queues an email. The worker sends it and retries if the mail server is down."""
    from . import mailcfg
    if not mailcfg.current().host:
        # Development only: production refuses to start without SMTP. Read it at /dev/mailbox.
        r.lpush(DEV_BOX, json.dumps({"to": to, "subject": subject, "body": body, "link": link}))
        r.ltrim(DEV_BOX, 0, 49)
        return
    from .db import SessionLocal
    from .models import Outbox
    with SessionLocal() as db:  # its own transaction, so the email is queued even if the caller's isn't committed yet
        db.add(Outbox(to=to, subject=subject[:200], body=body, link=link[:500]))
        db.commit()


def _deliver(to, subject, body, link, cfg=None):
    from . import mailcfg
    m = cfg or mailcfg.current()
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = m.from_header, to, subject
    if m.reply_to:
        msg["Reply-To"] = m.reply_to
    # Inboxes distrust mail without these, so they're always set here rather than left to the mail server.
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=parseaddr(m.from_address)[1].rpartition("@")[2] or None)
    msg["Auto-Submitted"] = "auto-generated"  # stops out-of-office replies
    msg.set_content(body + (f"\n\n{link}" if link else "") + "\n\nGyaanlytics AI")
    connect = smtplib.SMTP_SSL if m.security == "ssl" else smtplib.SMTP
    extra = {"context": ssl.create_default_context()} if m.security == "ssl" else {}
    with connect(m.host, m.port, timeout=20, **extra) as server:
        if m.security == "starttls":
            server.starttls(context=ssl.create_default_context())
        if m.username:
            server.login(m.username, m.password)
        server.send_message(msg)


def send_now(to: str, subject: str, body: str, cfg=None) -> str:
    """Sends straight away, for the admin's test button. Returns "" or what went wrong, without secrets."""
    from . import mailcfg
    m = cfg or mailcfg.current()
    if not m.host:
        send_mail(to, subject, body)
        return ""
    try:
        _deliver(to, subject, body, "", m)
        return ""
    except smtplib.SMTPAuthenticationError:
        return "The mail server refused the username or password. Many providers need an app password here, not the normal one."
    except smtplib.SMTPSenderRefused:
        return "The mail server refused the From address. Use the mailbox's own address, or an alias it's allowed to send as."
    except smtplib.SMTPRecipientsRefused:
        return "The mail server refused the address."
    except smtplib.SMTPNotSupportedError:
        return "The mail server doesn't support that security setting. Try SSL on port 465, or STARTTLS on port 587."
    except ssl.SSLError:
        return "The secure connection failed. Use SSL with port 465, or STARTTLS with port 587."
    except (TimeoutError, ConnectionRefusedError, OSError) as e:
        if isinstance(e, smtplib.SMTPException):
            return f"The mail server answered with an error ({type(e).__name__})."
        return "Couldn't reach the mail server. Check the host and port, and that the server can make outgoing connections on that port."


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
