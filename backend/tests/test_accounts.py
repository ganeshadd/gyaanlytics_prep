import pyotp
import pytest
from sqlalchemy import select

from app.config import Settings
from app.models import AuditLog, LoginSession, Payment, User

from .conftest import PASSWORD, WEB, Person, TestClient, app, code, mail


def test_unverified_account_cannot_log_in():
    c = TestClient(app, headers=WEB)
    c.post("/auth/register", json={"name": "Ravi", "email": "ravi@new.in", "password": PASSWORD, "accept_terms": True})
    assert code(c.post("/auth/login", json={"email": "ravi@new.in", "password": PASSWORD})) == "unverified"


def test_registration_does_not_reveal_existing_accounts():
    a = Person()
    c = TestClient(app, headers=WEB)
    new = c.post("/auth/register", json={"name": "x", "email": "someone@else.in", "password": PASSWORD, "accept_terms": True})
    old = c.post("/auth/register", json={"name": "x", "email": a.email, "password": PASSWORD, "accept_terms": True})
    assert (new.status_code, new.json()) == (old.status_code, old.json())
    assert a.login().status_code == 200


@pytest.mark.parametrize("password", ["short", "password1234", "aaaaaaaaaaaa"])
def test_weak_passwords_are_refused(password):
    c = TestClient(app, headers=WEB)
    assert code(c.post("/auth/register", json={"name": "x", "email": "w@x.in", "password": password, "accept_terms": True})) == "weak_password"


def test_links_work_once_and_reset_logs_out_everywhere(db):
    a = Person()
    a.post("/auth/forgot-password", json={"email": a.email})
    token = mail(a.email)["link"].split("#")[1]
    assert a.post("/auth/reset-password", json={"token": token, "password": "a brand new phrase"}).status_code == 200
    assert a.get("/users/me").status_code == 401
    assert code(a.post("/auth/reset-password", json={"token": token, "password": "another new phrase"})) == "link_expired"


def test_secrets_are_stored_hashed(db):
    a = Person()
    u = db.get(User, a.id)
    token = a.cookies["gyaan_session"]
    assert PASSWORD not in u.password_hash and u.password_hash.startswith("$argon2id$")
    assert all(s.token_hash != token for s in db.scalars(select(LoginSession)))


def test_password_guessing_is_limited_and_logged(db):
    a = Person()
    out = [a.post("/auth/login", json={"email": a.email, "password": f"guess number {i}"}) for i in range(10)]
    assert out[0].status_code == 401 and out[-1].status_code == 429
    logged = db.scalars(select(AuditLog).where(AuditLog.action == "login.failed", AuditLog.object_id == a.id)).all()
    assert logged and "guess" not in str([x.detail for x in logged])


def test_cross_site_requests_are_refused():
    a = Person()
    body = {"name": "Changed"}
    assert code(a.patch("/users/me", json=body, headers={"Origin": "https://evil.example"})) == "cross_site"
    assert code(a.patch("/users/me", json=body, headers={"X-Gyaan": ""})) == "cross_site"


def test_two_step_login_and_code_replay():
    a = Person()
    secret = a.post("/users/me/two-step/start", json={"password": PASSWORD}).json()["secret"]
    used = pyotp.TOTP(secret).now()
    assert a.post("/users/me/two-step/confirm", json={"code": used}).status_code == 200
    assert code(a.login()) == "code_required"
    assert code(a.login(code=used)) == "wrong_code"  # a code works once
    import time
    assert a.login(code=pyotp.TOTP(secret).at(time.time() + 30)).status_code == 200


def test_deleting_an_account_erases_it_but_keeps_payments(db):
    a = Person(plan="starter")
    a.chat()
    assert code(a.post("/users/me/delete", json={"password": "not my password"})) == "wrong_password"
    assert a.post("/users/me/delete", json={"password": PASSWORD}).status_code == 200
    assert a.get("/users/me").status_code == 401
    u = db.get(User, a.id)
    assert u.name == "Deleted account" and a.email not in u.email
    assert db.scalar(select(Payment).where(Payment.user_id == a.id))


def test_every_private_route_needs_a_login():
    """Walks the whole API, so a new route can't be added without protection by accident."""
    public = {"/auth/register", "/auth/login", "/auth/verify-email", "/auth/resend-verification", "/auth/forgot-password", "/auth/reset-password",
              "/subscriptions/plans", "/subscriptions/offers", "/site", "/webhooks/razorpay", "/health", "/dev/mailbox"}
    c, learner = TestClient(app, headers=WEB), Person()
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        if path in public:
            continue
        url = path.replace("{", "").replace("}", "")
        for method in methods:
            assert c.request(method, url, json={}).status_code == 401, (method, path)
            if path.startswith("/admin"):
                assert learner.request(method, url, json={}).status_code == 404, (method, path)
            checked += 1
    assert checked > 60


def test_production_refuses_unsafe_settings():
    with pytest.raises(ValueError) as e:
        Settings(_env_file=None, env="production")
    for word in ("SECRET_KEY", "PAYMENTS", "INFERENCE_ENGINE", "https", "ADMIN_REQUIRE_2FA"):
        assert word in str(e.value)
