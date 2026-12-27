"""Mail sending: the three connection modes, the headers inboxes expect, and the admin test button."""
import smtplib

import pytest
from pydantic import ValidationError

from app import mailer
from app.config import Settings, get_settings

from .conftest import Person, code


class FakeSMTP:
    sent: list = []

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port, self.ssl, self.tls, self.user = host, port, context is not None, False, None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def starttls(self, context=None):
        self.tls = True

    def login(self, user, password):
        self.user = user

    def send_message(self, msg):
        FakeSMTP.sent.append((self, msg))


@pytest.fixture
def smtp(monkeypatch):
    FakeSMTP.sent = []
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", type("FakeSSL", (FakeSMTP,), {}))
    s = get_settings()
    monkeypatch.setattr(s, "mail_from", "Gyaanlytics <no-reply@prep.gyaanlytics.com>")
    return s


@pytest.mark.parametrize("mode,port,tls,ssl,user", [("none", 25, False, False, ""), ("starttls", 587, True, False, "emailapikey"), ("ssl", 465, False, True, "u")])
def test_connection_modes(smtp, monkeypatch, mode, port, tls, ssl, user):
    monkeypatch.setattr(smtp, "smtp_host", "mail")
    monkeypatch.setattr(smtp, "smtp_security", mode)
    monkeypatch.setattr(smtp, "smtp_port", port)
    monkeypatch.setattr(smtp, "smtp_user", user)
    mailer._deliver("a@example.com", "Hello", "Body", "https://prep.gyaanlytics.com/x")
    conn, msg = FakeSMTP.sent[-1]
    assert (conn.port, conn.tls, conn.ssl, conn.user) == (port, tls, ssl, user or None)
    assert msg["Date"] and msg["Message-ID"].endswith("@prep.gyaanlytics.com>") and msg["Auto-Submitted"] == "auto-generated"


def test_production_refuses_unencrypted_smtp_across_the_internet():
    base = dict(env="production", secret_key="x" * 40, qdrant_url="http://qdrant:6333", inference_engine="hosted", payments="razorpay",
                public_url="https://prep.gyaanlytics.com", admin_require_2fa=True)
    Settings(**base, smtp_host="mail", smtp_security="none")
    with pytest.raises(ValidationError, match="SMTP_SECURITY=none"):
        Settings(**base, smtp_host="smtp.example.com", smtp_security="none")


def test_admin_test_email(smtp, monkeypatch):
    owner, support = Person("Owner", admin=True), Person("Support", admin=True)  # made before switching to SMTP: they confirm through the dev mailbox
    monkeypatch.setattr(smtp, "smtp_host", "mail")
    monkeypatch.setattr(smtp, "smtp_security", "none")
    r = owner.post("/admin/settings/test-email")
    assert r.status_code == 200 and FakeSMTP.sent[-1][1]["To"] == r.json()["to"]

    def refuse(*a, **k):
        raise smtplib.SMTPAuthenticationError(535, b"no")
    monkeypatch.setattr(mailer, "_deliver", refuse)
    r = owner.post("/admin/settings/test-email")
    assert code(r) == "mail_failed" and "username or password" in r.json()["error"]["message"]
    from sqlalchemy import update

    from app.models import User

    from .conftest import SessionLocal
    with SessionLocal() as db:
        db.execute(update(User).where(User.id == support.id).values(admin_role="support"))
        db.commit()
    assert support.post("/admin/settings/test-email").status_code == 403
