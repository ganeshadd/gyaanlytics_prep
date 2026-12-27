import pyotp
import pytest
from sqlalchemy import select, update

from app import site
from app.models import Assistant, AuditLog, LoginSession, User

from .conftest import PASSWORD, Person, SessionLocal, code, mail


def make_support():
    s = Person("Support", admin=True)
    with SessionLocal() as db:
        db.execute(update(User).where(User.id == s.id).values(admin_role="support"))
        db.commit()
    return s


def act(staff, target, **body):
    return staff.post(f"/admin/users/{target.id}/actions", json={"reason": "Asked by email", **body})


def test_person_page_shows_what_staff_need():
    owner, a = Person("Owner", admin=True), Person(plan="pro")
    a.chat()
    d = owner.get(f"/admin/users/{a.id}").json()
    assert d["plan"]["name"] == "Pro" and d["usage_30_days"]["replies"] == 1 and d["payments"][0]["invoice"]
    assert "password_hash" not in str(d) and "totp" not in str(d)


def test_support_staff_help_but_cannot_touch_money_or_prompts():
    s, a = make_support(), Person()
    assert s.get(f"/admin/users/{a.id}").json()["payments"] is None
    assert act(s, a, action="logout_everywhere").status_code == 200
    for body in ({"action": "adjust_credits", "credits": 100}, {"action": "grant_plan", "plan": "pro", "days": 30}, {"action": "set_admin_role", "role": "owner"}):
        assert code(act(s, a, **body)) == "forbidden"
    for url in ("/admin/assistants", "/admin/plans", "/admin/coupons", "/admin/payments", "/admin/settings", "/admin/payments/setup", "/admin/audit"):
        assert s.get(url).status_code == 403, url
    for url in ("/admin/dashboard", "/admin/users", "/admin/support", "/admin/reports"):
        assert s.get(url).status_code == 200, url
    assert s.get("/users/me").json()["admin_role"] == "support"


def test_special_cases(db):
    owner, a = Person("Owner", admin=True), Person()
    assert act(owner, a, action="adjust_credits", credits=-1000).status_code == 200
    assert a.get("/users/me").json()["credits"]["balance"] == 0
    assert act(owner, a, action="grant_plan", plan="pro", days=10).status_code == 200
    assert act(owner, a, action="end_plan").status_code == 200
    assert a.get("/users/me").json()["plan"]["code"] == "free"
    owner.post(f"/admin/users/{a.id}/notes", json={"body": "Gave extra time after a payment failure"})
    assert owner.get(f"/admin/users/{a.id}").json()["notes"][0]["body"].startswith("Gave extra")
    assert "Gave extra" not in a.get("/users/me/export").text


def test_lost_phone_and_changed_email(db):
    owner, a = Person("Owner", admin=True), Person()
    secret = a.post("/users/me/two-step/start", json={"password": PASSWORD}).json()["secret"]
    a.post("/users/me/two-step/confirm", json={"code": pyotp.TOTP(secret).now()})
    assert act(owner, a, action="reset_two_step").status_code == 200
    assert a.get("/users/me").status_code == 401 and a.login().status_code == 200
    assert code(act(owner, a, action="change_email", email=owner.email)) == "taken"
    assert act(owner, a, action="change_email", email="new.address@example.com").status_code == 200
    assert mail("new.address@example.com") and mail(a.email)  # both addresses are told
    a.email = "new.address@example.com"
    assert a.login().status_code == 200


def test_roles_need_an_owner_left(db):
    owner = Person("Owner", admin=True)
    with SessionLocal() as s:  # leave only this owner
        s.execute(update(User).where(User.is_platform_admin, User.id != owner.id).values(is_platform_admin=False, admin_role=None))
        s.commit()
    b = Person("Second")
    assert act(owner, b, action="set_admin_role", role="support").status_code == 200
    assert code(act(owner, owner, action="set_admin_role", role="none")) == "self"
    assert act(owner, b, action="set_admin_role", role="owner").status_code == 200
    b.login()
    assert act(b, owner, action="set_admin_role", role="support").status_code == 200
    assert code(act(b, b, action="set_admin_role", role="none")) == "self"


def test_account_deletion_on_request_needs_the_email_typed(db):
    owner, a = Person("Owner", admin=True), Person()
    assert code(act(owner, a, action="delete_account", confirm="wrong@example.com")) == "confirm"
    assert act(owner, a, action="delete_account", confirm=a.email).status_code == 200
    assert db.get(User, a.id).status == "deleted" and a.get("/users/me").status_code == 401


def test_verify_email_by_hand():
    from fastapi.testclient import TestClient
    from .conftest import WEB, app
    owner = Person("Owner", admin=True)
    c = TestClient(app, headers=WEB)
    c.post("/auth/register", json={"name": "Lost Mail", "email": "lost@example.com", "password": PASSWORD, "accept_terms": True})
    uid = owner.get("/admin/users?q=lost@example.com").json()[0]["id"]
    owner.post(f"/admin/users/{uid}/actions", json={"action": "verify_email", "reason": "Their school blocks our emails"})
    assert c.post("/auth/login", json={"email": "lost@example.com", "password": PASSWORD}).status_code == 200


# ---------- assistants ----------
def test_create_with_instructions_duplicate_and_archive(db):
    owner, a = Person("Owner", admin=True), Person(plan="pro")
    body = {"slug": "excel-coach", "name": "Excel Coach", "subject": "Excel", "description": "Formulas and pivots.", "min_tier": 0,
            "system_prompt": "You are an Excel coach who explains formulas step by step.", "publish": True}
    new = owner.post("/admin/assistants", json=body).json()["id"]
    assert "excel-coach" in [x["slug"] for x in a.get("/assistants").json()]
    cid, res = a.chat("excel-coach", "What is VLOOKUP?")
    copy = owner.post(f"/admin/assistants/{new}/duplicate").json()["id"]
    dup = next(x for x in owner.get("/admin/assistants").json() if x["id"] == copy)
    assert dup["slug"] == "excel-coach-copy" and not dup["is_available"] and dup["versions"][0]["number"] == 1
    assert "excel-coach-copy" not in [x["slug"] for x in a.get("/assistants").json()]
    assert owner.post(f"/admin/assistants/{new}/archive", json={"archived": True}).status_code == 200
    assert "excel-coach" not in [x["slug"] for x in a.get("/assistants").json()]
    assert a.get(f"/conversations/{cid}").status_code == 200  # old chats stay readable
    assert a.chat("excel-coach", conversation=cid)[1].status_code == 409
    assert owner.post(f"/admin/assistants/{new}/archive", json={"archived": False}).status_code == 200


def test_an_assistant_needs_published_instructions_to_be_available(db):
    owner = Person("Owner", admin=True)
    body = {"slug": "draft-only", "name": "Draft", "subject": "X", "description": "Y", "is_available": True}
    aid = owner.post("/admin/assistants", json=body).json()["id"]
    assert code(owner.put(f"/admin/assistants/{aid}", json={k: v for k, v in body.items() if k != "slug"})) == "not_published"


# ---------- support, announcements, maintenance ----------
def test_help_requests_go_both_ways(db):
    s, a, other = make_support(), Person(), Person()
    t = a.post("/support/tickets", json={"subject": "Charged twice", "category": "billing", "message": "I see two payments of 499."}).json()["id"]
    assert other.get(f"/support/tickets/{t}").status_code == 404
    assert any(x["id"] == t for x in s.get("/admin/support").json()["tickets"])
    s.post(f"/admin/support/{t}/reply", json={"message": "We've refunded the second one."})
    mine = a.get(f"/support/tickets/{t}").json()
    assert mine["status"] == "answered" and mine["messages"][-1]["from_staff"]
    assert mail(a.email)["subject"] == "Re: Charged twice"
    assert any("Charged twice" in n["title"] for n in a.get("/notifications").json())
    a.post(f"/support/tickets/{t}/reply", json={"message": "Thanks!"})
    assert a.get(f"/support/tickets/{t}").json()["status"] == "open"


def test_maintenance_pauses_chat_but_not_for_admins():
    owner, a = Person("Owner", admin=True), Person()
    s = owner.get("/admin/settings").json()
    owner.put("/admin/settings", json={**s, "maintenance": True, "announcement": "New lessons every Monday"})
    site.forget()
    try:
        info = a.get("/site").json()
        assert info["maintenance"] and info["announcement"] == "New lessons every Monday" and info["maintenance_message"]
        assert code(a.chat()[1]) == "maintenance"
        assert owner.chat()[1].status_code == 200
    finally:
        owner.put("/admin/settings", json=s)
        site.forget()
