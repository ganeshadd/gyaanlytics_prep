"""The JD-to-resume builder: honesty checks, privacy, scoring, files and credits."""
import http.server
import io
import json
import threading
import zipfile

import pytest
from docx import Document
from sqlalchemy import delete, select, update

from app import inference
from app import resume as R
from app.models import Assistant, LlmModel, Provider, UsageRecord, Wallet

from .conftest import Person, SessionLocal, code

JD = """Job title: GenAI Engineer
Acme Analytics is hiring in Bengaluru.
You must know Python, SQL, LangChain and RAG, and have built LLM applications.
Experience with Docker is required.
Nice to have: Kubernetes and AWS."""

PROFILE = {
    "contact": {"name": "Meera Iyer", "email": "meera.iyer@example.in", "phone": "+91 98450 11122", "location": "Pune", "links": ["linkedin.com/in/meera-iyer"]},
    "headline": "Data analyst moving into GenAI",
    "summary": "Data analyst with two years of SQL and Python work.",
    "experience": [{"title": "Data Analyst", "company": "Northwind", "location": "Pune", "start": "Jun 2023", "end": "Present",
                    "bullets": ["Built Power BI dashboards used by 12 teams", "Wrote SQL pipelines in PostgreSQL", "Prototyped a RAG chatbot with LangChain over policy documents"]}],
    "projects": [{"name": "Resume screener", "link": "github.com/meera/screener", "bullets": ["Used an LLM to rank 300 resumes"]}],
    "education": [{"degree": "B.Tech, Computer Science", "school": "COEP", "year": "2023", "score": "8.4 CGPA"}],
    "skills": ["Python", "SQL", "LangChain", "RAG", "Power BI", "PostgreSQL"],
    "certifications": [],
}


def with_profile(plan=None):
    p = Person("Meera", plan=plan)
    assert p.put("/career", json=PROFILE).status_code == 200
    return p


def test_profile_round_trip_and_validation():
    p = Person()
    assert p.get("/career").json()["profile"]["experience"] == []
    saved = p.put("/career", json={**PROFILE, "skills": ["Python", "python ", "SQL"]}).json()["profile"]
    assert saved["skills"] == ["Python", "SQL"] and saved["experience"][0]["id"]
    assert p.put("/career", json={**PROFILE, "contact": {**PROFILE["contact"], "links": ["not a link at all"]}}).status_code == 422
    assert p.put("/career", json={**PROFILE, "summary": "x" * 1600}).status_code == 422


def test_needs_a_profile_first():
    assert code(Person().post("/resumes", json={"jd": JD})) == "profile_needed"


def test_demo_resume_is_honest_and_scored():
    p = with_profile()
    res = p.post("/resumes", json={"jd": JD})
    assert res.status_code == 201, res.text
    r = res.json()
    assert r["title"] == "GenAI Engineer"
    assert {"Python", "SQL", "LangChain", "RAG", "Docker"} <= set(r["analysis"]["must_have"])
    assert set(r["analysis"]["nice_to_have"]) >= {"Kubernetes", "AWS"}
    assert r["content"]["skills"][:4] == ["Python", "SQL", "LangChain", "RAG"]
    assert r["content"]["experience"][0]["title"] == "Data Analyst" and r["flags"] == []
    assert "Docker" in r["match"]["missing_must"] and 0 < r["score"] < 100
    assert any("Email and phone" in c["text"] and c["ok"] for c in r["checks"])
    assert p.get("/resumes").json()[0]["id"] == r["id"]
    assert Person().get(f"/resumes/{r['id']}").status_code == 404


def test_edits_are_checked_again():
    p = with_profile()
    r = p.post("/resumes", json={"jd": JD}).json()
    content = r["content"]
    content["skills"].append("Docker")
    content["experience"][0]["bullets"].append("Cut cloud costs by 35% with Docker")
    after = p.put(f"/resumes/{r['id']}", json={"title": "GenAI Engineer, Acme", "content": content}).json()
    problems = " ".join(f["problem"] for f in after["flags"])
    assert "Docker" in problems and "35%" in problems
    # Docker is on the resume now, but the profile doesn't back it, so the score doesn't go up.
    assert after["score"] == r["score"] and after["match"]["unsupported"] == ["Docker"] and after["title"] == "GenAI Engineer, Acme"
    bullet = next(f for f in after["flags"] if "35%" in f["text"])
    assert "Docker" in bullet["problem"] and "35%" in bullet["problem"]


def test_word_file_is_plain_and_complete():
    p = with_profile()
    r = p.post("/resumes", json={"jd": JD}).json()
    res = p.get(f"/resumes/{r['id']}/docx")
    assert res.status_code == 200 and res.content[:2] == b"PK"
    assert "Meera Iyer GenAI Engineer resume.docx" in res.headers["content-disposition"]
    doc = Document(io.BytesIO(res.content))
    text = "\n".join(par.text for par in doc.paragraphs)
    assert "Meera Iyer" in text and "meera.iyer@example.in" in text and "Data Analyst – Northwind" in text and "COEP" in text
    assert not doc.tables and not any(s.header.paragraphs[0].text for s in doc.sections)
    assert "<w:txbxContent" not in zipfile.ZipFile(io.BytesIO(res.content)).read("word/document.xml").decode()


def test_practice_needs_the_interview_coach():
    free = with_profile()
    r = free.post("/resumes", json={"jd": JD}).json()
    assert code(free.post(f"/resumes/{r['id']}/practice")) == "plan_required"
    pro = with_profile(plan="pro")
    r = pro.post("/resumes", json={"jd": JD}).json()
    out = pro.post(f"/resumes/{r['id']}/practice").json()
    assert "GenAI Engineer" in out["message"] and "Docker" in out["message"]
    assert pro.get(f"/conversations/{out['conversation_id']}").json()["assistant"]["slug"] == "interview-coach"


def test_the_builder_isnt_a_chat_and_can_be_switched_off():
    p = with_profile()
    assert "resume-builder" not in {a["slug"] for a in p.get("/assistants").json()}
    assert p.post("/conversations", json={"assistant_id": "resume-builder"}).status_code == 404
    with SessionLocal() as db:
        db.execute(update(Assistant).where(Assistant.kind == "resume").values(is_available=False))
        db.commit()
    try:
        assert code(p.post("/resumes", json={"jd": JD})) == "assistant_unavailable"
        assert not p.get("/career").json()["builder"]["available"]
    finally:
        with SessionLocal() as db:
            db.execute(update(Assistant).where(Assistant.kind == "resume").values(is_available=True))
            db.commit()
    assert p.post("/resumes", json={"jd": "too short"}).status_code == 422
    assert p.post("/resumes", json={"jd": "x" * 15001}).status_code == 422


def make_docx(text: str) -> bytes:
    d = Document()
    for line in text.splitlines():
        d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


UPLOAD = """MEERA IYER
meera.iyer@example.in | +91 98450 11122 | linkedin.com/in/meera-iyer
Data analyst with two years of experience building dashboards and SQL pipelines for operations teams in Pune.
Experience
Data Analyst, Northwind, Jun 2023 to Present
Built Power BI dashboards. Wrote SQL in PostgreSQL. Python automation.
Skills: Python, SQL, Power BI, LangChain"""


def test_import_keeps_contact_details_local():
    p = Person()
    res = p.post("/career/import", files={"file": ("resume.docx", make_docx(UPLOAD))})
    assert res.status_code == 200, res.text
    draft = res.json()["profile"]
    assert draft["contact"]["name"] == "Meera Iyer" and draft["contact"]["email"] == "meera.iyer@example.in" and draft["contact"]["links"] == ["linkedin.com/in/meera-iyer"]
    assert {"python", "sql", "power bi", "langchain"} <= {s.lower() for s in draft["skills"]}
    assert code(p.post("/career/import", files={"file": ("x.pptx", b"PK\x03\x04")})) in ("file_type", "file_mismatch")


def test_contact_split_and_matching_units():
    c, rest = R.split_contact(UPLOAD)
    assert c.phone == "+91 98450 11122" and "meera" not in rest.lower() and "98450" not in rest
    n = R.norm("Built LLM apps with GenAI and k8s; Node.js")
    assert R.has(n, "large language model") and R.has(n, "generative ai") and R.has(n, "Kubernetes") and R.has(n, "node.js")
    assert not R.has(R.norm("Rust and Go"), "R") and R.has(R.norm("R and Python"), "R")
    assert R.surface("we use rag daily", "retrieval augmented generation") == "rag"
    assert R.numbers("Cut 35% of 1,200 tickets in 2 weeks") == {"35%", "1200", "2"}


# ---------- With a real (fake) provider ----------
class AI(http.server.BaseHTTPRequestHandler):
    bodies: list = []
    bad_first = False

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        AI.bodies.append(body)
        system = body["messages"][0]["content"]
        if "list what the employer asks" in system:
            out = {"role": "GenAI Engineer", "company": "Acme Analytics", "must_have": ["Python", "SQL", "LangChain", "RAG", "LLM", "Docker", "Rust"],
                   "nice_to_have": ["Kubernetes", "AWS"]}
        elif "turn resume text" in system:
            out = {"headline": "Data analyst", "summary": "Two years of SQL.", "experience": [{"title": "Data Analyst", "company": "Northwind", "start": "Jun 2023", "end": "Present", "bullets": ["Built dashboards"]}],
                   "education": [], "projects": [], "skills": ["Python", "SQL"], "certifications": []}
        else:
            profile = json.loads(body["messages"][1]["content"].split("<candidate_profile>")[1].split("</candidate_profile>")[0])
            job = profile["experience"][0]["id"]
            out = {"headline": "GenAI Engineer with RAG and LangChain experience", "summary": "Analyst who built a RAG chatbot with LangChain.",
                   "skills": ["Python", "LangChain", "RAG", "Docker", "SQL"],
                   "experience": [{"id": job, "title": "Senior ML Engineer", "bullets": ["Built a RAG chatbot with LangChain over policy documents", "Deployed models with Docker, cutting costs 40%"]}]}
        text = json.dumps(out)
        if AI.bad_first and len(body["messages"]) == 2 and "list what the employer asks" in system:
            text = "Sure! Here is the analysis you wanted"
        lines = [{"choices": [{"delta": {"content": text[i:i + 40]}}]} for i in range(0, len(text), 40)] + [{"choices": [], "usage": {"prompt_tokens": 900, "completion_tokens": 300}}]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write("".join(f"data: {json.dumps(x)}\n\n" for x in lines).encode() + b"data: [DONE]\n\n")

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"data":[{"id":"Qwen/Qwen3.5-9B"}]}')


@pytest.fixture
def hosted():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), AI)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    owner = Person("Owner", admin=True)
    body = {"name": "FakeAI", "kind": "openai", "base_url": f"http://127.0.0.1:{server.server_port}/v1", "api_key": "sk-test-000000000",
            "add_model": {"api_model": "Qwen/Qwen3.5-9B", "label": "Qwen"}}
    mid = owner.put("/admin/providers/new", json=body).json()["model_id"]
    with SessionLocal() as db:
        db.execute(update(LlmModel).values(is_default=False))
        db.execute(update(LlmModel).where(LlmModel.id == mid).values(is_default=True))
        db.commit()
    inference.forget()
    AI.bodies.clear()
    AI.bad_first = False
    yield
    server.shutdown()
    with SessionLocal() as db:
        db.execute(update(LlmModel).values(is_default=False))
        db.execute(delete(LlmModel).where(LlmModel.provider_id.is_not(None)))
        db.execute(delete(Provider))
        first = db.scalar(select(LlmModel).order_by(LlmModel.fallback_order))
        first.is_default = True
        db.commit()
    inference.forget()


def test_hosted_resume_never_sees_contact_details_and_is_charged(hosted):
    p = with_profile()
    before = p.get("/subscriptions/me").json()["credits"]["balance"]
    res = p.post("/resumes", json={"jd": JD})
    assert res.status_code == 201, res.text
    r = res.json()
    sent = json.dumps(AI.bodies)
    for secret in ("Meera", "meera", "example.in", "98450", "linkedin.com", "github.com", "Pune"):
        assert secret not in sent
    assert all(b.get("response_format") == {"type": "json_object"} for b in AI.bodies)
    # The employer's list is checked against the JD: "Rust" isn't in it.
    assert "Rust" not in r["analysis"]["must_have"] and r["analysis"]["company"] == "Acme Analytics"
    c = r["content"]
    assert c["contact"]["name"] == "Meera Iyer" and c["experience"][0]["title"] == "Data Analyst"
    assert "Docker" not in c["skills"] and c["skills"][:4] == ["Python", "LangChain", "RAG", "SQL"]
    problems = " ".join(f["problem"] for f in r["flags"])
    assert "Docker" in problems and "40%" in problems
    after = p.get("/subscriptions/me").json()["credits"]["balance"]
    assert before - after == 6  # two calls of 900 tokens read and 300 written, at 1 and 4 credits per 1,000
    with SessionLocal() as db:
        u = db.scalar(select(UsageRecord).where(UsageRecord.user_id == p.id))
        assert u.outcome == "ok" and u.input_tokens == 1800 and u.credits == before - after


def test_unreadable_json_gets_one_retry(hosted):
    AI.bad_first = True
    p = with_profile()
    assert p.post("/resumes", json={"jd": JD}).status_code == 201
    assert len([b for b in AI.bodies if "list what the employer asks" in b["messages"][0]["content"]]) == 2


def test_hosted_import_sees_no_contact_details(hosted):
    p = Person()
    res = p.post("/career/import", files={"file": ("resume.docx", make_docx(UPLOAD))})
    assert res.status_code == 200, res.text
    sent = json.dumps(AI.bodies)
    assert "meera.iyer@example.in" not in sent and "98450" not in sent and "MEERA" not in sent and "[removed]" in sent
    d = res.json()["profile"]
    assert d["contact"]["email"] == "meera.iyer@example.in" and d["experience"][0]["company"] == "Northwind" and res.json()["credits"] > 0


def test_no_credits_no_resume(hosted):
    p = with_profile()
    with SessionLocal() as db:
        db.execute(update(Wallet).where(Wallet.user_id == p.id).values(balance=1))
        db.commit()
    assert code(p.post("/resumes", json={"jd": JD})) == "credits_low"
