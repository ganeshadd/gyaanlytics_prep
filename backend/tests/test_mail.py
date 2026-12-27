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
    r = owner.post("/admin/mail/test", json={})
    assert r.status_code == 200 and FakeSMTP.sent[-1][1]["To"] == r.json()["to"]

    def refuse(*a, **k):
        raise smtplib.SMTPAuthenticationError(535, b"no")
    monkeypatch.setattr(mailer, "_deliver", refuse)
    r = owner.post("/admin/mail/test", json={})
    assert code(r) == "mail_failed" and "username or password" in r.json()["error"]["message"]
    from sqlalchemy import update

    from app.models import User

    from .conftest import SessionLocal
    with SessionLocal() as db:
        db.execute(update(User).where(User.id == support.id).values(admin_role="support"))
        db.commit()
    assert support.post("/admin/mail/test", json={}).status_code == 403
    assert support.get("/admin/mail").status_code == 403


ZOHO = {"host": "smtp.zoho.in", "port": 465, "security": "ssl", "username": "prep@gyaanlytics.com", "password": "app-pass-1234",
        "from_name": "Gyaanlytics Prep", "from_address": "prep@gyaanlytics.com", "reply_to": "support@gyaanlytics.com"}


@pytest.fixture
def clean_mail():
    yield
    from app.models import SiteSettings
    from app.site import forget

    from .conftest import SessionLocal
    with SessionLocal() as db:
        row = db.get(SiteSettings, 4)
        if row:
            db.delete(row)
            db.commit()
    forget()


def test_owner_sets_a_mailbox_as_the_sender(smtp, clean_mail):
    owner = Person("Owner", admin=True)
    # Test before saving: the on-screen settings are used, nothing is stored.
    r = owner.post("/admin/mail/test", json={"settings": ZOHO, "to": "someone@example.com"})
    assert r.status_code == 200
    conn, msg = FakeSMTP.sent[-1]
    assert (conn.host, conn.port, conn.ssl, conn.user) == ("smtp.zoho.in", 465, True, "prep@gyaanlytics.com")
    assert msg["From"] == "Gyaanlytics Prep <prep@gyaanlytics.com>" and msg["Reply-To"] == "support@gyaanlytics.com" and msg["To"] == "someone@example.com"
    assert owner.get("/admin/mail").json()["saved"] is False

    saved = owner.put("/admin/mail", json=ZOHO).json()
    assert saved["source"] == "admin" and saved["has_password"] and "password" not in saved
    from app.models import AuditLog, SiteSettings

    from .conftest import SessionLocal
    with SessionLocal() as db:
        stored = db.get(SiteSettings, 4).values
        assert "app-pass-1234" not in str(stored) and stored["password"]
        assert "app-pass-1234" not in str(db.scalars(select_audit()).all())
    # Everything the app sends now goes through the mailbox.
    mailer._deliver("learner@example.com", "Welcome", "Hi", "")
    assert FakeSMTP.sent[-1][0].host == "smtp.zoho.in" and FakeSMTP.sent[-1][1]["From"] == "Gyaanlytics Prep <prep@gyaanlytics.com>"
    # Saving again without the password keeps it.
    owner.put("/admin/mail", json={**ZOHO, "password": "", "from_name": "Gyaanlytics"})
    mailer._deliver("learner@example.com", "Again", "Hi", "")
    assert FakeSMTP.sent[-1][1]["From"] == "Gyaanlytics <prep@gyaanlytics.com>"
    # And the server's .env settings come back after a reset.
    assert owner.delete("/admin/mail").json()["source"] == "server"


def select_audit():
    from sqlalchemy import select

    from app.models import AuditLog
    return select(AuditLog.detail).where(AuditLog.action == "settings.mail")


@pytest.mark.parametrize("change,word", [
    ({"host": "localhost"}, "public name"), ({"host": "10.0.0.5"}, "public name"), ({"host": "169.254.169.254"}, "public name"), ({"host": "intranet"}, "public name"),
    ({"security": "none"}, "Unencrypted"), ({"port": 8080}, "465"), ({"from_address": "not-an-address"}, "email address"),
    ({"from_name": "Evil <x@y.z>"}, "sender name"), ({"username": ""}, "username"),
])
def test_unsafe_mail_settings_are_refused(change, word, clean_mail):
    owner = Person("Owner", admin=True)
    r = owner.put("/admin/mail", json={**ZOHO, **change})
    assert r.status_code == 422 and word in r.text


def test_built_in_server_needs_no_password(smtp, clean_mail):
    owner = Person("Owner", admin=True)
    r = owner.put("/admin/mail", json={"host": "mail", "port": 25, "security": "none", "from_name": "Gyaanlytics", "from_address": "prep@gyaanlytics.com"})
    assert r.status_code == 200 and r.json()["host"] == "mail"
    presets = owner.get("/admin/mail").json()["presets"]
    assert {p["key"] for p in presets} >= {"zoho_in", "google", "microsoft", "builtin"}
