import os
import tempfile

os.environ.update(ENV="test", QDRANT_URL=":memory:", STORAGE_PATH=tempfile.mkdtemp(), REDIS_URL=os.getenv("TEST_REDIS_URL", "redis://localhost:6379/9"),
                  DATABASE_URL=os.getenv("TEST_DATABASE_URL", "postgresql+psycopg://gyaan:gyaan@localhost:5432/gyaan_test"))

import json  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select, update  # noqa: E402

from app import rag, store  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.mailer import DEV_BOX  # noqa: E402
from app.models import Assistant, AssistantVersion, Plan, User  # noqa: E402
from app.seed import seed  # noqa: E402

PASSWORD = "marigold kettle river"
WEB = {"X-Gyaan": "web", "Origin": "http://localhost:3000"}


@pytest.fixture(scope="session", autouse=True)
def database():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    seed()
    with SessionLocal() as s:  # the older plans give the tests several levels to move between
        s.execute(update(Plan).values(is_active=True))
        s.commit()


@pytest.fixture(autouse=True)
def clean_redis():
    store.r.flushdb()


@pytest.fixture
def db():
    with SessionLocal() as s:
        yield s


def mail(to):
    for m in map(json.loads, store.r.lrange(DEV_BOX, 0, -1)):
        if m["to"] == to:
            return m


_n = 0


class Person(TestClient):
    """A signed-in browser."""

    def __init__(self, name="Asha", plan=None, admin=False):
        super().__init__(app, headers=WEB)
        global _n
        _n += 1
        self.email = f"{name.lower()}{_n}@example.com"
        body = {"name": name, "email": self.email, "password": PASSWORD, "accept_terms": True}
        assert self.post("/auth/register", json=body).status_code == 202
        self.post("/auth/verify-email", json={"token": mail(self.email)["link"].split("#")[1]})
        if admin:
            with SessionLocal() as s:
                s.execute(update(User).where(User.email == self.email).values(is_platform_admin=True))
                s.commit()
        store.r.delete("rl:register:testclient")
        assert self.login().status_code == 200
        self.id = self.get("/users/me").json()["id"]
        if plan:
            self.buy(plan)

    def login(self, **extra):
        return self.post("/auth/login", json={"email": self.email, "password": PASSWORD, **extra})

    def buy(self, plan, org="", ok=True):
        c = self.post("/subscriptions/checkout", json={"plan": plan, "organization_id": org})
        assert c.status_code == 201, c.text
        assert self.post("/dev/pay", json={"succeed": ok, "payment_id": c.json()["payment_id"]}).status_code == 200
        return c.json()

    def chat(self, slug="prompt-coach", text="Review this prompt", conversation=None, **extra):
        cid = conversation or self.post("/conversations", json={"assistant_id": slug}).json()["id"]
        res = self.post("/chat/completions", json={"conversation_id": cid, **({} if extra.get("regenerate") else {"message": text}), **extra})
        return cid, res

    def upload(self, name, data, **form):
        res = self.post("/documents/upload", files={"file": (name, data)}, data=form)
        while rag.process_next():
            pass
        return res


def events(res):
    out = []
    for block in res.text.strip().split("\n\n"):
        if block.startswith("event:"):
            kind, data = block.split("\n", 1)
            out.append((kind[7:], json.loads(data[6:])))
    return out


def code(res):
    return res.json()["error"]["code"]


def prompt_of(slug):
    with SessionLocal() as s:
        a = s.scalar(select(Assistant).where(Assistant.slug == slug))
        return s.get(AssistantVersion, a.published_version_id)
