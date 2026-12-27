from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app import billing, site
from app.models import AuditLog, Notification, Payment, Plan, Subscription, now
from app.seed import PLANS
from app.site import Site, split_gst

from .conftest import Person, code


@pytest.fixture
def admin():
    a = Person("Admin", admin=True)
    yield a
    a.put("/admin/settings", json=Site().model_dump())
    site.forget()


def settings(admin, **changes):
    return admin.put("/admin/settings", json={**admin.get("/admin/settings").json(), **changes})


def current(db, p):
    db.expire_all()
    return db.scalar(select(Subscription).where(Subscription.user_id == p.id).order_by(Subscription.created_at.desc()).limit(1))


def test_launch_prices():
    plans = {p["code"]: p for p in PLANS}
    assert (plans["pro"]["price_paise"], plans["pro"]["list_price_paise"]) == (49900, 99900)
    on_sale = {c for c, p in plans.items() if p.get("is_active", True)}
    assert on_sale == {"free", "pro", "seats-50", "seats-100", "seats-250", "seats-500"}
    assert all(p["price_paise"] == p["seats"] * 19900 for c, p in plans.items() if c.startswith("seats"))


def test_people_pay_the_discounted_price_with_gst_inside_it():
    a = Person()
    o = a.post("/subscriptions/checkout", json={"plan": "pro"}).json()
    assert (o["amount_paise"], o["before_gst_paise"], o["gst_paise"]) == (49900, 42288, 7612)
    a.buy("pro")
    assert all(x["allowed"] for x in a.get("/assistants").json())


@pytest.mark.parametrize("amount", [100, 19900, 49900, 995000, 33333])
@pytest.mark.parametrize("rate", [0, 5, 18])
def test_gst_parts_always_add_up(amount, rate):
    s = split_gst(amount, rate)
    assert s["before_gst_paise"] + s["gst_paise"] == amount and s["gst_paise"] >= 0


def test_receipt_keeps_its_rate_and_belongs_to_the_payer(admin, db):
    a = Person(plan="pro")
    pid = db.scalar(select(Payment.id).where(Payment.user_id == a.id))
    assert settings(admin, gst_percent=5, gstin="27abcde1234f1z5").status_code == 200
    r = a.get(f"/payments/{pid}/receipt").json()
    assert r["gst_percent"] == 18 and r["gst_paise"] == 7612
    assert r["seller"]["gstin"] == "" and not r["tax_invoice"]  # issued before the GSTIN was added, so it stays a receipt
    assert Person().get(f"/payments/{pid}/receipt").status_code == 404
    assert a.post("/subscriptions/quote", json={"plan": "pro"}).json()["gst_percent"] == 5


def test_only_administrators_change_settings_and_prices(admin, db):
    a = Person()
    plan = db.scalar(select(Plan).where(Plan.code == "pro"))
    assert a.put("/admin/settings", json=Site().model_dump()).status_code == 404
    assert a.put(f"/admin/plans/{plan.id}", json={"name": "Pro", "price_paise": 100, "monthly_credits": 1}).status_code == 404
    assert settings(admin, grace_days=5).status_code == 200
    log = db.scalar(select(AuditLog).where(AuditLog.action == "settings.changed", AuditLog.actor_id == admin.id))
    assert log.detail["changes"] == {"grace_days": [3, 5]}
    assert "reminder_message" not in a.get("/site").json()


def test_bad_settings_are_refused(admin):
    for bad in ({"gstin": "123"}, {"gst_percent": 90}, {"reminder_days": [0]}, {"reminder_days": [45]}, {"grace_days": -1}, {"support_email": "nope"}):
        assert settings(admin, **bad).status_code == 422, bad
    assert "GSTIN isn't valid" in settings(admin, gstin="123").json()["error"]["message"]


def test_original_price_must_be_higher(admin, db):
    p = next(x for x in admin.get("/admin/plans").json() if x["code"] == "pro")
    assert code(admin.put(f"/admin/plans/{p['id']}", json={**p, "list_price_paise": 49900})) == "list_price"
    assert admin.put(f"/admin/plans/{p['id']}", json=p).status_code == 200


def test_reminders_go_out_once_for_each_day(admin, db):
    settings(admin, reminder_days=[3, 10, 1], reminder_message="Your seat is waiting.")
    a = Person(plan="pro")

    def sweep_at(**left):
        db.execute(update(Subscription).where(Subscription.user_id == a.id, Subscription.status == "active").values(period_end=now() + timedelta(**left)))
        db.commit()
        billing.sweep(db)
        billing.sweep(db)
        return db.scalars(select(Notification).where(Notification.user_id == a.id, Notification.title.contains(" ends ")).order_by(Notification.created_at)).all()
    assert len(sweep_at(days=12)) == 0
    assert code(a.post("/subscriptions/checkout", json={"plan": "pro"})) == "too_early"
    assert len(sweep_at(days=9, hours=12)) == 1
    assert a.get("/subscriptions/me").json()["subscription"]["can_renew"]
    assert len(sweep_at(days=5)) == 1
    assert len(sweep_at(days=2, hours=12)) == 2
    sent = sweep_at(hours=20)
    assert len(sent) == 3 and "ends tomorrow" in sent[-1].title and sent[-1].body == "Your seat is waiting."
    a.buy("pro")  # paying clears the reminders for the next period
    assert current(db, a).reminded_days is None and len(sweep_at(days=20)) == 3


def test_grace_days_follow_the_setting(admin, db):
    a = Person(plan="pro")
    db.execute(update(Subscription).where(Subscription.user_id == a.id, Subscription.status == "active").values(period_end=now() - timedelta(days=4)))
    db.commit()
    assert a.get("/users/me").json()["plan"] is None
    settings(admin, grace_days=6)
    assert a.get("/users/me").json()["plan"]["code"] == "pro"


def test_taking_a_plan_off_sale_keeps_its_subscribers(db):
    a, b = Person(plan="annual-pro"), Person()
    db.execute(update(Plan).where(Plan.code == "annual-pro").values(is_active=False))
    db.execute(update(Subscription).where(Subscription.user_id == a.id, Subscription.status == "active").values(period_end=now() + timedelta(days=2)))
    db.commit()
    assert a.post("/subscriptions/checkout", json={"plan": "annual-pro"}).status_code == 201
    assert b.post("/subscriptions/checkout", json={"plan": "annual-pro"}).status_code == 404
