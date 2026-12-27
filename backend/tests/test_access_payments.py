"""Staff roles, payment links with approval, workspace special cases, and what learners see about their plan."""
import pytest
from sqlalchemy import select, update

from app.models import CouponRedemption, Membership, Notification, Payment, User

from .conftest import Person, SessionLocal, code


def make_staff(role: str, name=None) -> Person:
    p = Person(name or role.title(), admin=True)
    with SessionLocal() as db:
        db.execute(update(User).where(User.id == p.id).values(admin_role=role))
        db.commit()
    return p


# ---------- Roles ----------
OWNER_ONLY = ["/admin/assistants", "/admin/models", "/admin/providers", "/admin/settings", "/admin/plans", "/admin/coupons", "/admin/payments/setup", "/admin/payment-links", "/admin/audit"]


@pytest.mark.parametrize("role,allowed,blocked", [
    ("finance", ["/admin/dashboard", "/admin/users", "/admin/payments", "/admin/payments/claims", "/admin/workspaces"], OWNER_ONLY + ["/admin/support", "/admin/reports"]),
    ("support", ["/admin/dashboard", "/admin/users", "/admin/support", "/admin/reports"], OWNER_ONLY + ["/admin/payments", "/admin/payments/claims", "/admin/workspaces"]),
])
def test_each_role_sees_only_its_work(role, allowed, blocked):
    s = make_staff(role)
    for url in allowed:
        assert s.get(url).status_code == 200, url
    for url in blocked:
        assert s.get(url).status_code == 403, url
    assert "people.view" in s.get("/users/me").json()["admin_perms"]


def test_learners_get_nothing_from_admin():
    a = Person()
    for url in ["/admin/dashboard", "/admin/users", "/admin/payments", "/admin/workspaces", "/admin/payment-links"]:
        assert a.get(url).status_code == 404  # admin pages don't admit they exist
    assert a.get("/users/me").json()["admin_perms"] == []


def test_person_actions_follow_the_role():
    finance, support, learner = make_staff("finance"), make_staff("support"), Person()
    page = finance.get(f"/admin/users/{learner.id}").json()
    assert "extend" in page["can"] and "suspend" not in page["can"] and page["payments"] is not None
    assert support.get(f"/admin/users/{learner.id}").json()["payments"] is None
    grant = {"action": "grant_plan", "plan": "pro", "days": 30, "reason": "Scholarship"}
    assert finance.post(f"/admin/users/{learner.id}/actions", json=grant).status_code == 200
    assert support.post(f"/admin/users/{learner.id}/actions", json={**grant, "action": "extend"}).status_code == 403
    assert finance.post(f"/admin/users/{learner.id}/actions", json={"action": "suspend", "reason": "Abuse"}).status_code == 403
    assert finance.post(f"/admin/users/{learner.id}/actions", json={"action": "set_admin_role", "role": "owner", "reason": "Promote"}).status_code == 403
    # Extending tells the person the new date.
    assert finance.post(f"/admin/users/{learner.id}/actions", json={"action": "extend", "days": 10, "reason": "Outage"}).status_code == 200
    with SessionLocal() as db:
        assert db.scalar(select(Notification.body).where(Notification.user_id == learner.id, Notification.title.like("%extended"))).startswith("Our team extended")


def test_owners_can_make_finance_staff():
    owner, p = Person("Owner", admin=True), Person()
    assert owner.post(f"/admin/users/{p.id}/actions", json={"action": "set_admin_role", "role": "finance", "reason": "Accounts"}).status_code == 200
    with SessionLocal() as db:
        assert db.get(User, p.id).admin_role == "finance"


# ---------- Payment links ----------
def link(owner, **kw):
    body = {"label": "UPI", "url": "upi://pay?pa=gyaan@okicici&pn=Gyaanlytics", "instructions": "Pay the amount shown, then enter the UPI reference.", **kw}
    r = owner.put("/admin/payment-links/new", json=body)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def owner():
    o = Person("Owner", admin=True)
    yield o
    with SessionLocal() as db:
        from app.models import PaymentLink
        db.execute(update(Payment).where(Payment.link_id.is_not(None)).values(link_id=None))
        for x in db.scalars(select(PaymentLink)):
            db.delete(x)
        db.commit()


def test_links_are_validated(owner):
    assert owner.put("/admin/payment-links/new", json={"label": "Bad", "url": "http://pay.example.com"}).status_code == 422
    assert owner.put("/admin/payment-links/new", json={"label": "Bad", "url": "javascript:alert(1)"}).status_code == 422
    assert owner.put("/admin/payment-links/new", json={"label": "Bad", "url": "https://rzp.io/l/pro", "plan_codes": ["nope"]}).status_code == 422
    x = link(owner, label="Razorpay page", url="https://rzp.io/l/gyaan-pro", plan_codes=["pro"])
    a = Person()
    q = a.post("/subscriptions/quote", json={"plan": "pro"}).json()
    assert [l["label"] for l in q["links"]] == ["Razorpay page"] and q["online"]
    boss = Person("Boss")
    org = boss.post("/organizations", json={"name": "Link College"}).json()["id"]
    assert boss.post("/subscriptions/quote", json={"plan": "seats-50", "organization_id": org}).json()["links"] == []
    owner.put(f"/admin/payment-links/{x['id']}", json={**{k: x[k] for k in ("label", "url", "instructions", "plan_codes", "position")}, "is_enabled": False})
    assert a.post("/subscriptions/quote", json={"plan": "pro"}).json()["links"] == []


def test_pay_by_link_then_approve(owner):
    x = link(owner)
    coupon = owner.post("/admin/coupons", json={"code": "LINK20", "kind": "percent", "value": 20, "max_uses": 1}).json()
    a, finance = Person(), make_staff("finance", "Accounts")
    body = {"plan": "pro", "coupon": "LINK20", "link_id": x["id"], "reference": "UPI 4321 9876 5555", "buyer": {"state": "29"}}
    r = a.post("/subscriptions/claim", json=body)
    assert r.status_code == 201, r.text
    pid = r.json()["payment_id"]
    assert r.json()["status"] == "claimed" and r.json()["amount_paise"] == 39920
    # Waiting doesn't start the plan, and the coupon is held for this person.
    assert a.get("/users/me").json()["plan"]["code"] == "free"
    assert code(Person().post("/subscriptions/quote", json={"plan": "pro", "coupon": "LINK20"})) == "coupon"
    assert code(a.post("/subscriptions/claim", json={**body, "coupon": "", "reference": "ANOTHER123"})) == "claim_waiting"
    with SessionLocal() as db:
        assert db.scalar(select(Notification).where(Notification.user_id == finance.id, Notification.link == "/app/admin/payments"))
    waiting = finance.get("/admin/payments/claims").json()
    assert waiting[0]["reference"] == "UPI 4321 9876 5555" and waiting[0]["link"] == "UPI"
    out = finance.post(f"/admin/payments/{pid}/approve").json()
    assert out["invoice"]
    me = a.get("/users/me").json()
    assert me["plan"]["code"] == "pro" and me["plan"]["days_left"] >= 28 and me["plan"]["state"] == "active"
    assert a.get(f"/payments/{pid}/receipt").json()["discount_paise"] == 9980
    with SessionLocal() as db:
        assert db.scalar(select(CouponRedemption.status).where(CouponRedemption.payment_id == pid)) == "used"
    assert code(finance.post(f"/admin/payments/{pid}/approve")) == "not_waiting"
    # The same reference can't be used twice.
    b = Person()
    assert code(b.post("/subscriptions/claim", json={**body, "coupon": "", "reference": "upi 4321 9876 5555"})) == "reference_used"
    # A link payment is refunded by hand: recording it ends the plan.
    assert finance.post(f"/admin/payments/{pid}/refund", json={"reason": "Asked within 7 days"}).json()["manual"]
    assert a.get("/users/me").json()["plan"]["code"] == "free"


def test_rejected_claim_frees_the_coupon_and_explains(owner):
    x = link(owner)
    owner.post("/admin/coupons", json={"code": "ONCE10", "kind": "percent", "value": 10, "max_uses": 1})
    a = Person()
    pid = a.post("/subscriptions/claim", json={"plan": "pro", "coupon": "ONCE10", "link_id": x["id"], "reference": "NEFT00012345"}).json()["payment_id"]
    assert code(owner.post(f"/admin/payments/{pid}/reject", json={"reason": ""})) == "reason"
    assert owner.post(f"/admin/payments/{pid}/reject", json={"reason": "No payment with this reference has arrived."}).status_code == 200
    with SessionLocal() as db:
        assert db.get(Payment, pid).status == "rejected"
        assert "No payment with this reference" in db.scalar(select(Notification.body).where(Notification.user_id == a.id, Notification.title == "We couldn't confirm your payment"))
    assert Person().post("/subscriptions/quote", json={"plan": "pro", "coupon": "ONCE10"}).status_code == 200
    assert a.get("/subscriptions/me").json()["payments"][0]["status"] == "rejected"
    assert owner.delete(f"/admin/payment-links/{x['id']}").status_code == 200


def test_claims_need_a_valid_reference_and_link(owner):
    x = link(owner, plan_codes=["pro"])
    a = Person()
    assert a.post("/subscriptions/claim", json={"plan": "pro", "link_id": x["id"], "reference": "<script>"}).status_code == 422
    assert a.post("/subscriptions/claim", json={"plan": "pro", "link_id": "nope", "reference": "REF12345"}).status_code == 404
    assert code(make_staff("support").post("/admin/payments/x/approve")) == "forbidden"


# ---------- Workspaces ----------
def college():
    boss = Person("Principal")
    org = boss.post("/organizations", json={"name": "Grant College"}).json()["id"]
    return boss, org


def test_staff_can_give_and_extend_a_workspace_plan():
    finance, support = make_staff("finance"), make_staff("support")
    boss, org = college()
    listed = finance.get("/admin/workspaces", params={"q": "grant col"}).json()
    assert listed[0]["id"] == org and listed[0]["plan"] is None
    assert support.get(f"/admin/workspaces/{org}").status_code == 403
    r = finance.post(f"/admin/workspaces/{org}/actions", json={"action": "grant_plan", "plan": "seats-50", "days": 90, "reason": "Pilot"})
    assert r.status_code == 200, r.text
    page = finance.get(f"/admin/workspaces/{org}").json()
    assert page["plan"]["name"] and page["plan"]["seats"] == 50 and page["plan"]["days_left"] in (89, 90) and page["credits"]["balance"] > 0
    assert page["admins"][0]["id"] == boss.id
    end = page["plan"]["valid_until"]
    finance.post(f"/admin/workspaces/{org}/actions", json={"action": "extend", "days": 30, "reason": "Exams moved"})
    assert finance.get(f"/admin/workspaces/{org}").json()["plan"]["valid_until"] > end
    finance.post(f"/admin/workspaces/{org}/actions", json={"action": "adjust_credits", "credits": 5000, "reason": "Workshop"})
    assert finance.get(f"/admin/workspaces/{org}").json()["credits"]["balance"] >= 5000
    with SessionLocal() as db:
        titles = list(db.scalars(select(Notification.title).where(Notification.user_id == boss.id)))
        assert any("extended" in t for t in titles) and any("added to Grant College" in t for t in titles)
    assert finance.post(f"/admin/workspaces/{org}/actions", json={"action": "end_plan", "reason": "Pilot over"}).status_code == 200
    assert finance.get(f"/admin/workspaces/{org}").json()["plan"] is None


def test_a_smaller_plan_cant_strand_seat_holders():
    from app.models import Plan
    finance = make_staff("finance")
    boss, org = college()
    helper = Person("Seatholder")
    with SessionLocal() as db:
        db.add(Membership(organization_id=org, user_id=helper.id, role="learner", has_seat=True))
        db.execute(update(Membership).where(Membership.organization_id == org).values(has_seat=True))
        db.execute(update(Plan).where(Plan.code == "seats-50").values(seats=1))  # two people have seats, the plan allows one
        db.commit()
    try:
        assert code(finance.post(f"/admin/workspaces/{org}/actions", json={"action": "grant_plan", "plan": "seats-50", "days": 30, "reason": "Small"})) == "too_few_seats"
        assert finance.post(f"/admin/workspaces/{org}/actions", json={"action": "grant_plan", "plan": "seats-100", "days": 30, "reason": "Bigger"}).status_code == 200
    finally:
        with SessionLocal() as db:
            db.execute(update(Plan).where(Plan.code == "seats-50").values(seats=50))
            db.commit()


# ---------- What learners see ----------
def test_learners_see_validity_for_their_own_plan_and_their_seat():
    a = Person(plan="pro")
    me = a.get("/users/me").json()
    assert me["plan"]["valid_until"] and me["plan"]["state"] == "active" and me["credits"]["refill_at"]
    free = Person().get("/users/me").json()
    assert free["plan"]["state"] == "free" and free["plan"]["valid_until"] is None
    boss, org = college()
    make_staff("finance").post(f"/admin/workspaces/{org}/actions", json={"action": "grant_plan", "plan": "seats-50", "days": 5, "reason": "Short"})
    me = boss.get("/users/me").json()
    ws = next(o for o in me["organizations"] if o["id"] == org)
    assert ws["plan"]["days_left"] == 5 and ws["plan"]["state"] == "ending"
