"""Hosted providers, tested against a fake service that speaks the OpenAI-style API."""
import http.server
import json
import threading

import pytest
from sqlalchemy import delete, select, update

from app import inference, site
from app.models import AuditLog, Document, LlmModel, Provider, SiteSettings, UsageRecord, User

from .conftest import Person, SessionLocal, code, events


class Service(http.server.BaseHTTPRequestHandler):
    calls: list = []
    reply = "Gross margin is revenue minus cost of goods sold."

    def log_message(self, *a):
        pass

    def key(self):
        return self.headers.get("Authorization", "").removeprefix("Bearer ")

    def send(self, status, body, kind="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())

    def do_GET(self):
        if self.key() == "sk-wrong":
            return self.send(401, {"error": "bad key"})
        self.send(200, {"data": [{"id": "Qwen/Qwen3.5-9B"}, {"id": "Qwen/Qwen3-Embedding-0.6B"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Service.calls.append({"path": self.path, "key": self.key(), **body})
        if self.key() == "sk-wrong":
            return self.send(401, {"error": "bad key"})
        if self.key() == "sk-busy":
            return self.send(429, {"error": "slow down"})
        if self.path.endswith("/embeddings"):
            return self.send(200, {"data": [{"index": i, "embedding": [1.0, float(len(t) % 7), 0.5]} for i, t in enumerate(body["input"])]})
        text = Service.reply
        if self.key() == "sk-thinks":
            text = "<think>The user wants a definition.</think>\n\n" + text
        chunks = [text[i:i + 9] for i in range(0, len(text), 9)]
        lines = [{"choices": [{"delta": {"reasoning_content": "hmm"}}]}]
        lines += [{"choices": [{"delta": {"content": c}}]} for c in chunks]
        lines += [{"choices": [], "usage": {"prompt_tokens": 120, "completion_tokens": 30, "completion_tokens_details": {"reasoning_tokens": 0}}}]
        self.send(200, "".join(f"data: {json.dumps(x)}\n\n" for x in lines).encode() + b"data: [DONE]\n\n", "text/event-stream")


@pytest.fixture(scope="module")
def service():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Service)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()


@pytest.fixture(autouse=True)
def tidy():
    Service.calls.clear()
    yield
    with SessionLocal() as db:  # put the seeded default back for the other test files
        first = db.scalar(select(LlmModel).where(LlmModel.provider_id.is_(None)).order_by(LlmModel.fallback_order))
        db.execute(update(LlmModel).values(is_default=False, is_enabled=True))
        first.is_default = True
        db.execute(delete(LlmModel).where(LlmModel.provider_id.is_not(None)))
        db.execute(delete(Provider))
        db.execute(delete(SiteSettings).where(SiteSettings.id == 3))
        db.commit()
    site.forget()
    inference.forget()


def connect(owner, url, key="sk-live-123456789", name="DeepInfra", **extra):
    body = {"name": name, "kind": "openai", "base_url": url, "api_key": key, "extra": {"chat_template_kwargs": {"enable_thinking": False}},
            "privacy_note": "doesn't store questions or answers", "add_model": {"api_model": "Qwen/Qwen3.5-9B", "label": f"Qwen 3.5 9B ({name})",
                                                                              "price_input_usd": 0.10, "price_output_usd": 0.15}, **extra}
    return owner.put("/admin/providers/new", json=body)


def make_default(owner, model_id):
    m = next(x for x in owner.get("/admin/models").json() if x["id"] == model_id)
    body = {k: m[k] for k in ("name", "label", "provider_id", "api_model", "context_limit", "credits_per_1k_input", "credits_per_1k_output",
                              "price_input_usd", "price_output_usd", "is_enabled", "fallback_order")}
    return owner.put(f"/admin/models/{model_id}", json={**body, "is_default": True})


def test_keys_are_encrypted_and_never_shown(service):
    owner = Person("Owner", admin=True)
    res = connect(owner, service)
    assert res.status_code == 200, res.text
    with SessionLocal() as db:
        p = db.scalar(select(Provider))
        assert "sk-live" not in p.api_key and p.api_key
        assert "sk-live" not in json.dumps(db.scalar(select(AuditLog.detail).where(AuditLog.action == "provider.saved")))
    listed = owner.get("/admin/providers").json()
    assert listed["providers"][0]["key"] == "ending 6789" and "sk-live" not in json.dumps(listed)
    assert {p["key"] for p in listed["presets"]} >= {"deepinfra", "together", "openrouter"}
    # Saving without a key keeps the old one.
    pid = listed["providers"][0]["id"]
    assert owner.put(f"/admin/providers/{pid}", json={"name": "DeepInfra", "kind": "openai", "base_url": service, "api_key": ""}).status_code == 200
    assert owner.get("/admin/providers").json()["providers"][0]["key"] == "ending 6789"


def test_unsafe_settings_are_refused(service):
    owner = Person("Owner", admin=True)
    assert code(connect(owner, "http://api.example.com/v1")) == "bad_url"
    assert code(connect(owner, "https://user:pw@api.example.com/v1")) == "bad_url"
    assert code(connect(owner, service, key="")) == "key_needed"
    assert connect(owner, service, extra={"model": "other"}).status_code == 422
    support = Person("Support", admin=True)
    with SessionLocal() as db:
        db.execute(update(User).where(User.id == support.id).values(admin_role="support"))
        db.commit()
    for url in ("/admin/providers", "/admin/models", "/admin/search"):
        assert support.get(url).status_code == 403


def test_the_test_button_reports_what_happened(service):
    owner = Person("Owner", admin=True)
    pid = connect(owner, service).json()["id"]
    r = owner.post(f"/admin/providers/{pid}/test", json={"embed_model": "Qwen/Qwen3-Embedding-0.6B"}).json()
    assert r["chat"]["ok"] and r["chat"]["reply"].startswith("Gross margin") and r["chat"]["input_tokens"] == 120 and not r["chat"]["thinking"]
    assert r["search"] == {"ok": True, "model": "Qwen/Qwen3-Embedding-0.6B", "size": 3}
    sent = next(c for c in Service.calls if c["path"].endswith("/chat/completions"))
    assert sent["chat_template_kwargs"] == {"enable_thinking": False} and sent["stream"] and sent["stream_options"] == {"include_usage": True}
    bad = connect(owner, service, key="sk-wrong", name="Wrong").json()["id"]
    r = owner.post(f"/admin/providers/{bad}/test", json={}).json()
    assert not r["chat"]["ok"] and "refused" in r["chat"]["error"]


def test_learners_get_hosted_replies_and_spend_is_counted(service):
    owner, a = Person("Owner", admin=True), Person(plan="pro")
    assert a.get("/users/me").json()["demo_engine"]
    mid = connect(owner, service).json()["model_id"]
    assert make_default(owner, mid).status_code == 200
    assert not a.get("/users/me").json()["demo_engine"]
    _, res = a.chat(text="What is gross margin?")
    text = "".join(d["text"] for k, d in events(res) if k == "delta")
    assert text == Service.reply
    with SessionLocal() as db:
        u = db.scalar(select(UsageRecord).where(UsageRecord.user_id == a.id))
        assert u.model == "deepinfra/qwen/qwen3.5-9b" and (u.input_tokens, u.output_tokens) == (120, 30)
    m = next(x for x in owner.get("/admin/models").json() if x["id"] == mid)
    assert m["installed"] and m["provider"] == "DeepInfra" and m["month"]["replies"] == 1
    assert m["month"]["cost_usd"] == round(120 / 1e6 * 0.10 + 30 / 1e6 * 0.15, 6)
    assert owner.get("/admin/health").json()["engine"] == "hosted"
    ai = owner.get("/site").json()["ai"]
    assert ai["hosted"] == [{"name": "DeepInfra", "note": "doesn't store questions or answers"}]


def test_a_busy_provider_hands_over_to_the_next(service):
    owner, a = Person("Owner", admin=True), Person(plan="pro")
    busy = connect(owner, service, key="sk-busy", name="Busy").json()["model_id"]
    connect(owner, service, name="Together AI")
    make_default(owner, busy)
    with SessionLocal() as db:  # the seeded Ollama models would otherwise come next
        db.execute(update(LlmModel).where(LlmModel.provider_id.is_(None)).values(is_enabled=False))
        db.commit()
    _, res = a.chat(text="What is gross margin?")
    assert "".join(d["text"] for k, d in events(res) if k == "delta") == Service.reply
    assert [c["key"] for c in Service.calls if c["path"].endswith("/chat/completions")][:2] == ["sk-busy", "sk-live-123456789"]


def test_a_refused_key_shows_on_the_models_page(service):
    owner = Person("Owner", admin=True)
    mid = connect(owner, service, key="sk-wrong", name="Wrong").json()["model_id"]
    m = next(x for x in owner.get("/admin/models").json() if x["id"] == mid)
    assert not m["installed"] and m["problem"] == "the key was refused"


def test_thinking_is_never_shown(service):
    owner, a = Person("Owner", admin=True), Person(plan="pro")
    make_default(owner, connect(owner, service, key="sk-thinks", name="Thinker").json()["model_id"])
    _, res = a.chat(text="What is gross margin?")
    text = "".join(d["text"] for k, d in events(res) if k == "delta")
    assert text == Service.reply and "think" not in text and "hmm" not in text


def test_think_filter_handles_split_tags():
    f = inference.ThinkFilter()
    out = "".join(f.feed(x) for x in ["<thi", "nk>plan", "ning</th", "ink>\n\nAnswer", " here"]) + f.finish()
    assert out == "Answer here"
    f = inference.ThinkFilter()
    assert "".join(f.feed(x) for x in ["<", "b>Bold</b>"]) + f.finish() == "<b>Bold</b>"
    f = inference.ThinkFilter()
    assert f.feed("<") + f.finish() == "<"


def test_document_search_can_move_to_a_provider(service):
    owner, a = Person("Owner", admin=True), Person(plan="pro")
    a.upload("notes.txt", b"Gross margin is revenue minus cost of goods sold. " * 20)
    pid = connect(owner, service, add_model=None).json()["id"]
    r = owner.put("/admin/search", json={"provider_id": pid, "model": "Qwen/Qwen3-Embedding-0.6B"})
    assert r.status_code == 200 and r.json()["reindexing"] >= 1
    from app import rag
    while rag.process_next():
        pass
    with SessionLocal() as db:
        assert db.scalar(select(Document.status).where(Document.user_id == a.id)) == "ready"
    embeds = [c for c in Service.calls if c["path"].endswith("/embeddings")]
    assert embeds and embeds[-1]["model"] == "Qwen/Qwen3-Embedding-0.6B"
    assert owner.get("/admin/search").json()["provider_id"] == pid
    assert code(owner.delete(f"/admin/providers/{pid}")) == "in_use"
    # A model the provider can't embed with is refused before anything changes.
    bad = connect(owner, service, key="sk-wrong", name="Wrong", add_model=None).json()["id"]
    assert code(owner.put("/admin/search", json={"provider_id": bad, "model": "x"})) == "search_failed"
    assert owner.get("/admin/search").json()["provider_id"] == pid


def test_hosted_mode_has_no_local_fallback(monkeypatch):
    monkeypatch.setattr(inference.engine, "local", inference.NoEngine())
    with pytest.raises(inference.ModelUnavailable):
        inference.engine.embed(["a"])
    import asyncio

    async def ask():
        return [p async for p in inference.engine.chat("qwen3.5:9b", [{"role": "user", "content": "hi"}], 0, 10, 100)]
    with pytest.raises(inference.ModelUnavailable):
        asyncio.run(ask())
