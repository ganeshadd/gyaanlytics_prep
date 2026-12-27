import json
import uuid
from datetime import timedelta
from unittest import mock

import pytest
from sqlalchemy import select, update

from app import billing, paymentcfg, site
from app.models import AuditLog, Coupon, CouponRedemption, Outbox, Payment, now
from app.security import sign_webhook

from .conftest import Person, SessionLocal, code


@pytest.fixture
def owner():
    a = Person("Owner", admin=True)
    yield a
    site.forget()


def coupon(owner, **kw):
    body = {"code": kw.pop("code", "DIWALI50"), "kind": "percent", "value": 50, **kw}
    r = owner.post("/admin/coupons", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def quote(p, plan="pro", c="", org=""):
    return p.post("/subscriptions/quote", json={"plan": plan, "coupon": c, "organization_id": org})


# ---------- coupons ----------
def test_a_percentage_coupon_lowers_the_price_and_is_counted_once_paid(owner, db):
    c = coupon(owner, code="half-off", description="Launch offer")
    a = Person()
    q = quote(a, c=" half-off ").json()
    assert (q["amount_paise"], q["discount_paise"], q["coupon"]["description"]) == (24950, 24950, "Launch offer")
    o = a.post("/subscriptions/checkout", json={"plan": "pro", "coupon": "HALF-OFF"}).json()
    assert o["amount_paise"] == 24950
    a.post("/dev/pay", json={"succeed": True, "payment_id": o["payment_id"]})
    p = db.get(Payment, o["payment_id"])
    assert (p.status, p.discount_paise, p.list_amount_paise) == ("paid", 24950, 49900) and p.invoice_number
    assert owner.get("/admin/coupons").json()[0]["used"] == 1
    assert code(quote(a, c="HALF-OFF")) == "coupon"  # one use each, by default


def test_failed_payments_give_the_coupon_back(owner, db):
    coupon(owner, code="ONCE", max_uses=1)
    a, b = Person(), Person()
    o = a.post("/subscriptions/checkout", json={"plan": "pro", "coupon": "ONCE"}).json()
    assert "maximum" in quote(b, c="ONCE").json()["error"]["message"]  # held while a is paying
    a.post("/dev/pay", json={"succeed": False, "payment_id": o["payment_id"]})
    assert quote(b, c="ONCE").status_code == 200


def test_abandoned_checkouts_let_go_after_a_while(owner, db):
    coupon(owner, code="SHORT", max_uses=1)
    a, b = Person(), Person()
    o = a.post("/subscriptions/checkout", json={"plan": "pro", "coupon": "SHORT"}).json()
    db.execute(update(CouponRedemption).where(CouponRedemption.payment_id == o["payment_id"]).values(created_at=now() - timedelta(minutes=31)))
    db.commit()
    assert quote(b, c="SHORT").status_code == 200


@pytest.mark.parametrize("kw,expected", [
    ({"ends_at": "2020-01-01T00:00:00Z"}, "expired"), ({"starts_at": "2099-01-01T00:00:00Z"}, "works from"), ({"plan_codes": ["seats-50"]}, "can't be used for Pro"),
    ({"audience": "b2b"}, "workspace plans"), ({"is_active": False}, "isn't valid")])
def test_coupon_rules(owner, kw, expected):
    name = "RULE" + uuid.uuid4().hex[:6].upper()
    coupon(owner, code=name, **kw)
    assert expected in quote(Person(), c=name).json()["error"]["message"]


def test_new_customers_only(owner):
    coupon(owner, code="WELCOME", new_customers_only=True)
    assert quote(Person(), c="WELCOME").status_code == 200
    assert "first-time" in quote(Person(plan="starter"), c="WELCOME").json()["error"]["message"]


def test_a_full_discount_starts_the_plan_without_razorpay(owner, db):
    coupon(owner, code="FREEMONTH", value=100)
    a = Person()
    o = a.post("/subscriptions/checkout", json={"plan": "pro", "coupon": "FREEMONTH"}).json()
    assert (o["provider"], o["status"], o["amount_paise"]) == ("coupon", "paid", 0)
    assert a.get("/users/me").json()["plan"]["code"] == "pro"
    admin_refund = owner.post(f"/admin/payments/{o['payment_id']}/refund", json={"reason": "test"})
    assert code(admin_refund) == "nothing_paid"


def test_flat_coupons_never_go_below_zero_or_leave_paise(owner):
    coupon(owner, code="FLAT", kind="flat", value=49850)  # leaves 50 paise, which Razorpay can't take
    assert quote(Person(), c="FLAT").json()["amount_paise"] == 0


def test_codes_cannot_be_guessed_quickly(owner):
    a = Person()
    out = [quote(a, c=f"GUESS{i}").status_code for i in range(32)]
    assert out[0] == 422 and out[-1] == 429


def test_advertised_offers_and_bad_coupon_input(owner):
    coupon(owner, code="SHOWN", show_on_pricing=True, description="New year: half price")
    coupon(owner, code="HIDDEN")
    assert [o["code"] for o in Person().get("/subscriptions/offers").json()] == ["SHOWN"]
    for bad in ({"code": "x"}, {"code": "OK1", "value": 150}, {"code": "OK2", "plan_codes": ["nope"]},
                {"code": "OK3", "starts_at": "2030-01-02T00:00:00Z", "ends_at": "2030-01-01T00:00:00Z"}):
        assert owner.post("/admin/coupons", json={"kind": "percent", "value": 10, **bad}).status_code == 422, bad


# ---------- payment setup ----------
def test_payment_keys_are_saved_encrypted_and_never_shown(owner, db, monkeypatch):
    r = owner.put("/admin/payments/setup", json={"key_id": "rzp_test_ABC123xyz", "key_secret": "very-secret-1", "webhook_secret": "hook-secret-1"})
    assert r.status_code == 200 and "very-secret" not in r.text and r.json()["has_key_secret"]
    from app.models import SiteSettings
    raw = json.dumps(db.get(SiteSettings, 2).values)
    assert "very-secret-1" not in raw and "hook-secret-1" not in raw
    k = paymentcfg.keys()
    assert (k.key_id, k.key_secret) == ("rzp_test_ABC123xyz", "very-secret-1")
    owner.put("/admin/payments/setup", json={"key_id": "rzp_test_ABC123xyz"})  # blank secrets keep the saved ones
    site.forget()
    assert paymentcfg.keys().key_secret == "very-secret-1"
    assert db.scalar(select(AuditLog).where(AuditLog.action == "payments.keys_changed"))
    assert owner.put("/admin/payments/setup", json={"key_id": "sk_live_nope"}).status_code == 422
    assert Person().put("/admin/payments/setup", json={"key_id": ""}).status_code == 404


def test_connection_check_explains_problems(owner, monkeypatch):
    monkeypatch.setattr(paymentcfg.get_settings(), "payments", "razorpay")
    owner.put("/admin/payments/setup", json={"key_id": "rzp_live_ABC123xyz", "key_secret": "s", "webhook_secret": "w"})
    site.forget()
    with mock.patch("app.paymentcfg.httpx.get", return_value=mock.Mock(status_code=401)):
        assert "didn't accept" in owner.post("/admin/payments/setup/check").json()["message"]
    with mock.patch("app.paymentcfg.httpx.get", return_value=mock.Mock(status_code=200)):
        r = owner.post("/admin/payments/setup/check").json()
        assert r["ok"] and "live mode" in r["message"]
    owner.put("/admin/payments/setup", json={"key_id": ""})


def test_missed_webhooks_are_caught_by_asking_razorpay(db, monkeypatch):
    a = Person()
    o = a.post("/subscriptions/checkout", json={"plan": "pro"}).json()
    p = db.get(Payment, o["payment_id"])
    p.provider, p.created_at = "razorpay", now() - timedelta(minutes=10)
    db.commit()
    monkeypatch.setattr(paymentcfg, "keys", lambda: paymentcfg.Keys("rzp_test_x", "s", "w", False))
    item = {"id": "pay_late1", "order_id": p.provider_order_id, "amount": 49900, "currency": "INR", "status": "captured"}
    with mock.patch("app.billing.httpx.get", return_value=mock.Mock(status_code=200, json=lambda: {"items": [item]}, raise_for_status=lambda: None)):
        assert billing.reconcile(db) == 1
        assert billing.reconcile(db) == 0  # once only
    assert a.get("/users/me").json()["plan"]["code"] == "pro"


def test_abandoned_checkouts_expire(db):
    a = Person()
    o = a.post("/subscriptions/checkout", json={"plan": "pro"}).json()
    db.execute(update(Payment).where(Payment.id == o["payment_id"]).values(created_at=now() - timedelta(hours=49)))
    db.commit()
    billing.reconcile(db)
    db.expire_all()
    assert db.get(Payment, o["payment_id"]).status == "expired"


def test_checkout_says_when_payments_are_not_set_up(monkeypatch):
    monkeypatch.setattr(paymentcfg.get_settings(), "payments", "razorpay")
    monkeypatch.setattr(paymentcfg, "keys", lambda: paymentcfg.Keys("", "", "", False))
    assert code(Person().post("/subscriptions/checkout", json={"plan": "pro"})) == "payments_not_set_up"


def test_webhooks_are_refused_without_a_secret(monkeypatch):
    monkeypatch.setattr(paymentcfg, "keys", lambda: paymentcfg.Keys("", "", "", False))
    raw = b'{"event":"payment.captured"}'
    assert Person().post("/webhooks/razorpay", content=raw, headers={"X-Razorpay-Signature": sign_webhook(raw, "")}).status_code == 400


# ---------- invoices ----------
def test_invoices_number_in_order_and_split_tax_by_state(owner, db):
    settings = owner.get("/admin/settings").json()
    owner.put("/admin/settings", json={**settings, "gstin": "27ABCDE1234F1Z5", "business_state": "27"})
    site.forget()
    boss = Person("Boss")
    org = boss.post("/organizations", json={"name": "Pune College"}).json()["id"]
    c = boss.post("/subscriptions/checkout", json={"plan": "seats-50", "organization_id": org, "buyer": {"name": "Pune College Trust", "gstin": "29ABCDE1234F1Z5"}}).json()
    boss.post("/dev/pay", json={"succeed": True, "payment_id": c["payment_id"]})
    inv = boss.get(f"/payments/{c['payment_id']}/receipt").json()
    assert inv["tax_invoice"] and inv["buyer_state"] == "Karnataka" and inv["igst_paise"] > 0 and inv["cgst_paise"] == 0
    assert inv["before_gst_paise"] + inv["igst_paise"] == 995000
    a = Person()
    c2 = a.post("/subscriptions/checkout", json={"plan": "pro", "buyer": {"state": "27"}}).json()
    a.post("/dev/pay", json={"succeed": True, "payment_id": c2["payment_id"]})
    inv2 = a.get(f"/payments/{c2['payment_id']}/receipt").json()
    assert inv2["cgst_paise"] + inv2["sgst_paise"] == inv2["gst_paise"] and inv2["igst_paise"] == 0
    n1, n2 = int(inv["number"].rsplit("/", 1)[1]), int(inv2["number"].rsplit("/", 1)[1])
    assert n2 == n1 + 1 and inv["number"].startswith("GA/20")
    # the invoice keeps the business details of the day
    owner.put("/admin/settings", json={**settings, "business_name": "Renamed Ltd"})
    site.forget()
    assert a.get(f"/payments/{c2['payment_id']}/receipt").json()["seller"]["name"] != "Renamed Ltd"
    owner.put("/admin/settings", json=settings)
    site.forget()
    assert boss.post("/subscriptions/checkout", json={"plan": "seats-50", "organization_id": org, "buyer": {"gstin": "bad"}}).status_code == 422


def test_accounting_export(owner):
    Person(plan="pro")
    r = owner.get(f"/admin/payments/export?start={(now() - timedelta(days=1)).date()}&end={now().date()}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    lines = r.text.strip().splitlines()
    assert lines[0].startswith("Invoice number,Date,Customer") and len(lines) >= 2 and "499.00" in r.text


def test_invoice_numbers_never_repeat_under_load(db):
    from concurrent.futures import ThreadPoolExecutor
    from app import invoices
    payers = [Person() for _ in range(6)]
    ids = [p.post("/subscriptions/checkout", json={"plan": "pro"}).json()["payment_id"] for p in payers]

    def pay(pid):
        with SessionLocal() as s:
            p = s.get(Payment, pid)
            p.paid_at = now()
            invoices.assign(s, p)
            s.commit()
            return p.invoice_number
    with ThreadPoolExecutor(6) as pool:
        numbers = list(pool.map(pay, ids))
    assert len(set(numbers)) == 6


# ---------- email outbox ----------
def test_emails_wait_in_the_outbox_and_are_retried(monkeypatch, db):
    from app import mailer
    monkeypatch.setattr(__import__("app.config", fromlist=["x"]).get_settings(), "smtp_host", "smtp.example.com")
    mailer.send_mail("x@example.com", "Hello", "Body", "https://link")
    attempts = []

    class Flaky:
        def __init__(self, *a, **k):
            attempts.append(1)
            if len(attempts) == 1:
                raise OSError("down")

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def starttls(self, **k):
            pass

        def send_message(self, m):
            pass
    monkeypatch.setattr(mailer.smtplib, "SMTP", Flaky)
    assert mailer.flush_outbox() == 0
    m = db.scalar(select(Outbox).where(Outbox.to == "x@example.com"))
    assert m.error == "OSError" and m.sent_at is None
    db.execute(update(Outbox).where(Outbox.id == m.id).values(next_try_at=now()))
    db.commit()
    assert mailer.flush_outbox() == 1
