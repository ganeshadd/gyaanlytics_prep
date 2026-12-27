import json
from datetime import timedelta

from sqlalchemy import func, select, update

from app import billing, paymentcfg
from app.config import get_settings
from app.models import AuditLog, Payment, Subscription, Wallet, now
from app.security import sign_webhook

from .conftest import Person, code


def send(client, event, secret=None):
    raw = json.dumps(event).encode()
    sig = sign_webhook(raw, secret or paymentcfg.keys().webhook_secret)
    return client.post("/webhooks/razorpay", content=raw, headers={"X-Razorpay-Signature": sig})


def captured(order, amount, pid="pay_1", **extra):
    return {"event": "payment.captured", "payload": {"payment": {"entity": {"id": pid, "order_id": order, "amount": amount, "currency": "INR", **extra}}}}


def plan(p):
    return p.get("/users/me").json()["plan"]["code"]


def sub(db, p):
    db.expire_all()
    return db.scalar(select(Subscription).where(Subscription.user_id == p.id).order_by(Subscription.created_at.desc()).limit(1))


def test_only_a_signed_webhook_activates_a_plan():
    a = Person()
    c = a.post("/subscriptions/checkout", json={"plan": "starter"}).json()
    ev = captured(c["order_id"], c["amount_paise"], "pay_sig")
    assert code(send(a, ev, "guessed-secret")) == "bad_signature"
    assert a.post("/webhooks/razorpay", json=ev).status_code == 400
    assert plan(a) == "free"
    assert send(a, ev).status_code == 200
    assert plan(a) == "starter" and a.get("/users/me").json()["credits"]["balance"] == 1500


def test_replays_and_wrong_amounts(db):
    a = Person()
    c = a.post("/subscriptions/checkout", json={"plan": "starter"}).json()
    send(a, captured(c["order_id"], 100, "pay_cheap"))
    assert plan(a) == "free" and db.scalar(select(AuditLog).where(AuditLog.action == "payment.amount_mismatch"))
    ev = captured(c["order_id"], c["amount_paise"], "pay_rep")
    send(a, ev)
    end = sub(db, a).period_end
    assert send(a, ev).json().get("duplicate")
    send(a, captured(c["order_id"], c["amount_paise"], "pay_rep", note="changed bytes"))
    assert sub(db, a).period_end == end
    assert db.scalar(select(func.count()).select_from(Subscription).where(Subscription.user_id == a.id, Subscription.status == "active")) == 1


def test_failed_payment_gives_nothing_then_retry_works():
    a = Person()
    a.buy("starter", ok=False)
    assert plan(a) == "free"
    assert a.get("/subscriptions/me").json()["payments"][0]["status"] == "failed"
    a.buy("starter")
    assert plan(a) == "starter"


def test_the_browser_cannot_set_a_price():
    a = Person()
    c = a.post("/subscriptions/checkout", json={"plan": "career-pro", "amount_paise": 1, "price_paise": 1}).json()
    assert c["amount_paise"] == 99900


def test_upgrade_credits_unused_time(db):
    a = Person(plan="learner-pro")
    s = sub(db, a)
    s.period_start, s.period_end = now() - timedelta(days=15), now() + timedelta(days=15)
    db.commit()
    q = a.post("/subscriptions/quote", json={"plan": "career-pro"}).json()
    assert q["kind"] == "upgrade" and abs(q["credit_paise"] - 29950) < 5 and q["amount_paise"] == 99900 - q["credit_paise"]
    a.buy("career-pro")
    assert plan(a) == "career-pro"


def test_downgrade_waits_and_renewal_extends(db):
    a = Person(plan="career-pro")
    assert code(a.post("/subscriptions/checkout", json={"plan": "starter"})) == "downgrade"
    assert a.post("/subscriptions/change", json={"plan": "starter"}).json()["next_plan"]["code"] == "starter"
    assert plan(a) == "career-pro"
    assert code(a.post("/subscriptions/checkout", json={"plan": "starter"})) == "too_early"
    s = sub(db, a)
    s.period_end = now() - timedelta(hours=1)
    db.commit()
    a.buy("starter")
    assert plan(a) == "starter"

    b = Person(plan="starter")
    assert code(b.post("/subscriptions/checkout", json={"plan": "starter"})) == "too_early"
    s = sub(db, b)
    s.period_end = end = now() + timedelta(days=3)
    db.commit()
    b.buy("starter")
    assert timedelta(days=27) < sub(db, b).period_end - end < timedelta(days=32)


def test_grace_then_expiry_then_free(db):
    a = Person(plan="starter")
    s = sub(db, a)
    s.period_end = now() - timedelta(hours=1)
    db.commit()
    billing.sweep(db)
    assert sub(db, a).status == "grace" and a.post("/conversations", json={"assistant_id": "sql-mentor"}).status_code == 201
    s = sub(db, a)
    s.period_end = now() - timedelta(days=4)
    db.commit()
    # access stops on time even before the sweep runs
    assert code(a.post("/conversations", json={"assistant_id": "sql-mentor"})) == "plan_required"
    billing.sweep(db)
    assert plan(a) == "free" and a.get("/users/me").json()["credits"]["balance"] == 100


def test_cancel_keeps_access_until_the_end(db):
    a = Person(plan="starter")
    assert a.post("/subscriptions/cancel", json={}).json()["cancel_at_period_end"]
    assert plan(a) == "starter"
    s = sub(db, a)
    s.period_end = now() - timedelta(minutes=1)
    db.commit()
    billing.sweep(db)
    assert plan(a) == "free"


def test_monthly_refill_once(db):
    a = Person()
    db.execute(update(Wallet).where(Wallet.user_id == a.id).values(balance=0))
    db.execute(update(Subscription).where(Subscription.user_id == a.id).values(credits_refresh_at=now() - timedelta(minutes=1)))
    db.commit()
    assert a.get("/users/me").json()["credits"]["balance"] == 100
    a.chat()
    assert a.get("/users/me").json()["credits"]["balance"] < 100


def test_refund_ends_the_plan(db):
    admin, a = Person(admin=True), Person(plan="starter")
    p = db.scalar(select(Payment).where(Payment.user_id == a.id))
    assert admin.post(f"/admin/payments/{p.id}/refund", json={"reason": "Asked within a day"}).status_code == 200
    assert plan(a) == "free"
    assert a.get("/subscriptions/me").json()["payments"][0]["status"] == "refunded"


def test_admin_promotion_and_suspension():
    admin, a = Person(admin=True), Person()
    act = lambda **k: admin.post(f"/admin/users/{a.id}/actions", json={"reason": "pilot user", **k})  # noqa: E731
    assert act(action="grant_plan", plan="career-pro", days=30).status_code == 200
    assert plan(a) == "career-pro"
    assert act(action="suspend").status_code == 200
    assert a.get("/users/me").status_code == 401 and code(a.login()) == "suspended"
