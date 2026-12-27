import pytest
from sqlalchemy import select, update

from app.content.questions import BANK, BY_ID
from app.grading import grade, run_sql
from app.models import AuditLog, Membership

from .conftest import Person, code, mail


@pytest.fixture(scope="module")
def college():
    from app import store
    store.r.flushdb()
    boss, trainer, asha, ravi = Person("Boss"), Person("Trainer"), Person("Asha"), Person("Ravi")
    org = boss.post("/organizations", json={"name": "ABC College"}).json()["id"]
    boss.buy("seats-50", org)

    def join(p, role, cohort=None):
        assert boss.post(f"/organizations/{org}/invitations", json={"emails": [p.email], "role": role, "cohort_id": cohort}).status_code == 201
        r = p.post("/invitations/accept", json={"token": mail(p.email)["link"].split("#")[1]})
        assert r.status_code == 200, r.text
    join(trainer, "trainer")
    mine = boss.post(f"/organizations/{org}/cohorts", json={"name": "Batch A", "trainer_id": trainer.id}).json()["id"]
    other = boss.post(f"/organizations/{org}/cohorts", json={"name": "Batch B"}).json()["id"]
    join(asha, "learner", mine)
    join(ravi, "learner", other)
    sql = next(a["id"] for a in asha.get("/assistants").json() if a["slug"] == "sql-mentor")
    trainer.put(f"/organizations/{org}/cohorts/{mine}/assistants", json={"assistant_ids": [sql]})
    return dict(boss=boss, trainer=trainer, asha=asha, ravi=ravi, org=org, mine=mine, other=other, sql=sql)


def test_assignment_gives_access_and_the_workspace_pays(college):
    asha, ravi, boss, org = college["asha"], college["ravi"], college["boss"], college["org"]
    assert ravi.post("/conversations", json={"assistant_id": "sql-mentor"}).status_code == 402
    before = boss.get(f"/organizations/{org}").json()["credits"]["balance"]
    own = asha.get("/users/me").json()["credits"]["balance"]
    asha.chat("sql-mentor", "What is HAVING?")
    assert boss.get(f"/organizations/{org}").json()["credits"]["balance"] < before
    assert asha.get("/users/me").json()["credits"]["balance"] == own


def test_trainers_stay_inside_their_cohorts(college):
    t, org = college["trainer"], college["org"]
    o = t.get(f"/organizations/{org}").json()
    assert [c["name"] for c in o["cohorts"]] == ["Batch A"] and college["ravi"].email not in str(o)
    assert t.put(f"/organizations/{org}/cohorts/{college['other']}/assistants", json={"assistant_ids": []}).status_code == 404
    assert t.delete(f"/organizations/{org}/cohorts/{college['other']}").status_code == 404
    assert code(t.post(f"/organizations/{org}/invitations", json={"emails": ["x@y.in"], "role": "admin"})) == "forbidden"
    assert code(t.patch(f"/organizations/{org}/members/{college['asha'].id}", json={"role": "admin"})) == "forbidden"
    assert t.patch(f"/organizations/{org}/members/{college['ravi'].id}", json={"cohort_ids": [college["mine"]]}).status_code == 404
    names = [r["name"] for r in t.get(f"/organizations/{org}/analytics").json()["learners"]]
    assert names == ["Asha"]


def test_learners_and_outsiders_see_nothing_of_the_workspace(college):
    org, outsider = college["org"], Person("Out")
    for url in (f"/organizations/{org}", f"/organizations/{org}/analytics"):
        assert college["asha"].get(url).status_code == 403
        assert outsider.get(url).status_code == 404
    assert outsider.get(f"/subscriptions/me?organization_id={org}").status_code == 404
    assert outsider.post("/subscriptions/checkout", json={"plan": "seats-50", "organization_id": org}).status_code == 404


def test_trainer_reports_hold_no_conversation_text(college):
    college["asha"].chat("sql-mentor", "my private question about having")
    text = college["trainer"].get(f"/organizations/{college['org']}/analytics").text
    assert "private question" not in text


def test_seats_are_counted_and_losing_one_ends_access(college, db):
    boss, org = college["boss"], college["org"]
    assert boss.get(f"/organizations/{org}").json()["seats"] == {"used": 3, "total": 50}
    boss.patch(f"/organizations/{org}/members/{college['asha'].id}", json={"has_seat": False})
    assert college["asha"].post("/conversations", json={"assistant_id": "sql-mentor"}).status_code == 402
    boss.patch(f"/organizations/{org}/members/{college['asha'].id}", json={"has_seat": True})
    assert code(boss.patch(f"/organizations/{org}/members/{boss.id}", json={"role": "learner"})) == "last_admin"


def test_invitation_belongs_to_one_address(college):
    boss, org, thief = college["boss"], college["org"], Person("Thief")
    boss.post(f"/organizations/{org}/invitations", json={"emails": ["friend@example.com"], "role": "learner"})
    token = mail("friend@example.com")["link"].split("#")[1]
    assert code(thief.post("/invitations/accept", json={"token": token})) == "wrong_account"


# ---------- admin ----------
def test_reading_a_prompt_is_recorded(db):
    admin = Person(admin=True)
    listing = admin.get("/admin/assistants")
    assert "system_prompt" not in listing.text
    a = listing.json()[0]
    assert "prompt" in admin.post(f"/admin/assistants/{a['id']}/versions/{a['published_version_id']}/reveal").json()["system_prompt"]
    assert db.scalar(select(AuditLog).where(AuditLog.action == "prompt.viewed", AuditLog.actor_id == admin.id))


def test_admin_pages_answer():
    admin = Person(admin=True)
    for p in ("dashboard", "health", "users", "payments", "assistants", "plans", "models", "reports", "audit", "knowledge"):
        assert admin.get(f"/admin/{p}").status_code == 200, p
    assert admin.get("/admin/dashboard").json()["mrr_paise"] > 0


# ---------- learning and checks ----------
def test_question_bank_is_sound():
    for q in BY_ID.values():
        if q["type"] in ("choice", "truefalse"):
            assert 0 <= q["answer"] < len(q["options"]) and grade(q, str(q["answer"]))["points"] == 1
        elif q["type"] == "sql":
            assert run_sql(q["setup"], q["solution"]) and grade(q, q["solution"])["points"] == 1
        elif q["type"] == "code":
            assert grade(q, q["answer"])["points"] == 1
        else:
            assert grade(q, q["model"])["points"] == 1, q["id"]
        assert grade(q, None)["points"] == 0
    assert all(len(v) >= 6 for v in BANK.values())
    from app.content.learning import BY_SLUG
    for s, qs in BANK.items():
        assert {q["topic"] for q in qs} <= {t["slug"] for t in BY_SLUG[s]["topics"]}


def test_a_wrong_query_cannot_pass_by_luck():
    """No question accepts another question's answer, or that answer with its filter or left join removed."""
    qs = [q for q in BY_ID.values() if q["type"] == "sql"]
    for q in qs:
        others = [o["solution"] for o in qs if o["id"] != q["id"]]
        weaker = [q["solution"].split(" WHERE ")[0], q["solution"].replace("LEFT JOIN", "JOIN"), q["solution"].replace("c.city IS NOT NULL", "1=1")]
        for wrong in others + [w for w in weaker if w != q["solution"]]:
            assert grade(q, wrong)["points"] == 0, (q["id"], wrong)


def test_code_question_answers_are_true():
    import contextlib
    import io
    import re
    for q in BANK["python"]:
        if q["type"] == "code":
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                exec(re.search(r"```python\n(.*?)```", q["text"], re.S).group(1), {})
            assert buf.getvalue().strip() == q["answer"], q["id"]


def test_a_check_hides_answers_until_submitted():
    a = Person()
    t = a.post("/assessments", json={"subject": "sql"}).json()
    raw = a.get(f"/assessments/{t['id']}").text
    assert '"solution"' not in raw and '"answer"' not in raw and '"why"' not in raw and len(t["questions"]) == 5
    answers = {q["id"]: BY_ID[q["id"]].get("solution", BY_ID[q["id"]].get("answer")) for q in t["questions"]}
    r = a.post(f"/assessments/{t['id']}/submit", json={"answers": answers}).json()
    assert r["score"] == 100
    assert code(a.post(f"/assessments/{t['id']}/submit", json={"answers": {}})) == "already_submitted"
    assert Person().get(f"/assessments/{t['id']}").status_code == 404
    b = a.post("/assessments", json={"subject": "genai"}).json()
    a.post(f"/assessments/{b['id']}/submit", json={"answers": {}})
    nxt = a.get("/learning/paths").json()["next"]
    assert nxt["subject"] == "genai" and "0%" in nxt["reason"]


@pytest.mark.parametrize("q", ["DROP TABLE customers", "INSERT INTO customers VALUES (9,'x','y')", "ATTACH '/etc/passwd' AS p", "PRAGMA table_info(customers)",
                               "SELECT load_extension('x')", "WITH RECURSIVE a(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM a) SELECT max(n) FROM a",
                               "SELECT length(zeroblob(2000000000))", "SELECT 1; DROP TABLE customers"])
def test_learner_sql_is_contained(q):
    with pytest.raises(ValueError):
        run_sql(BY_ID["sq1"]["setup"], q)


def test_progress_and_recommendation():
    a = Person()
    assert a.get("/learning/paths").json()["next"] is None
    a.post("/learning/paths/python/values", json={"status": "done"})
    nxt = a.get("/learning/paths").json()["next"]
    assert nxt["topic"] == "collections" and "next unfinished" in nxt["reason"]
