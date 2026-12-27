"""The inference adapter. Models run on the Ollama server in .env, on hosted services with an OpenAI-style API
(DeepInfra, Together AI, OpenRouter and others), or as scripted demo replies. Callers only pass a model name."""
import asyncio
import hashlib
import json
import math
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

import httpx

from .config import get_settings
from .content.demo import demo_answer

settings = get_settings()
transport: httpx.AsyncBaseTransport | None = None  # tests swap in a fake service here
sync_transport: httpx.BaseTransport | None = None


class InferenceError(Exception):
    pass


class ModelUnavailable(InferenceError):
    pass


@dataclass
class Piece:
    text: str = ""
    input_tokens: int | None = None
    output_tokens: int | None = None
    thinking_tokens: int = 0


def estimate_tokens(text: str) -> int:
    """Rough and slightly high. Real counts from the engine replace it once a reply finishes."""
    return math.ceil(len(text.encode()) / 3.2) + 4


def ollama_headers() -> dict:
    return {"Authorization": f"Bearer {settings.ollama_api_key}"} if settings.ollama_api_key else {}


def embed_prefix(model: str, texts: list[str], query: bool) -> list[str]:
    """Some embedding models are trained with instructions in front of the text."""
    low = model.lower()
    if "nomic" in low:
        return [("search_query: " if query else "search_document: ") + t for t in texts]
    if "qwen3-embedding" in low and query:
        return [f"Instruct: Given a learner's question, find passages that answer it\nQuery: {t}" for t in texts]
    return texts


class ThinkFilter:
    """Drops a <think>...</think> block at the start of a reply, in case a provider ignores the setting that turns thinking off."""

    def __init__(self):
        self.buf, self.state = "", "start"  # start | thinking | open

    def feed(self, text: str) -> str:
        if self.state == "open":
            return text
        self.buf += text
        if self.state == "start":
            head = self.buf.lstrip()
            if "<think>".startswith(head) and len(head) < 7:
                return ""
            if not head.startswith("<think>"):
                self.state, out, self.buf = "open", self.buf, ""
                return out
            self.state, self.buf = "thinking", head[7:]
        end = self.buf.find("</think>")
        if end < 0:
            self.buf = self.buf[-8:]
            return ""
        self.state, out, self.buf = "open", self.buf[end + 8:].lstrip(), ""
        return out

    def finish(self) -> str:
        out = self.buf if self.state == "start" else ""
        self.buf = ""
        return out


# ---------- Engines ----------
class OllamaEngine:
    def __init__(self, url: str | None = None, key: str | None = None):
        self._url, self._key = url, key

    @property
    def url(self) -> str:  # the .env server is read each time, so a changed setting applies at once
        return (self._url or settings.ollama_url).rstrip("/")

    @property
    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self._key}"} if self._key else ollama_headers() if self._url is None else {}

    async def chat(self, model, messages, temperature, max_tokens, context, extra=None, json_mode=False) -> AsyncIterator[Piece]:
        body = {"model": model, "messages": messages, "stream": True, "think": False, "keep_alive": "30m",
                "options": {"temperature": temperature, "num_predict": max_tokens, "num_ctx": context}}
        if json_mode:
            body["format"] = "json"
        timeout = httpx.Timeout(settings.generation_timeout_seconds, connect=5)
        try:
            async with httpx.AsyncClient(timeout=timeout, headers=self.headers, transport=transport) as client, client.stream("POST", f"{self.url}/api/chat", json=body) as res:
                if res.status_code == 400 and b"think" in (await res.aread()).lower():
                    # Models without a thinking mode, such as llama3.2, reject the option on some versions.
                    body.pop("think")
                    async with client.stream("POST", f"{self.url}/api/chat", json=body) as again:
                        async for piece in self._read(again):
                            yield piece
                    return
                async for piece in self._read(res):
                    yield piece
        except httpx.ConnectError as e:
            raise ModelUnavailable("cannot reach Ollama") from e
        except httpx.HTTPError as e:
            raise InferenceError(type(e).__name__) from e

    async def _read(self, res) -> AsyncIterator[Piece]:
        if res.status_code == 404:
            raise ModelUnavailable("model not pulled")
        if res.status_code >= 400:
            raise ModelUnavailable(f"Ollama returned {res.status_code}")
        async for line in res.aiter_lines():
            if not line.strip():
                continue
            data = json.loads(line)
            if data.get("error"):
                raise InferenceError("Ollama reported an error")
            if data.get("done"):
                yield Piece("", data.get("prompt_eval_count"), data.get("eval_count"))
            else:
                yield Piece(data.get("message", {}).get("content", ""))

    def embed(self, texts: list[str], query=False, model: str | None = None) -> list[list[float]]:
        model = model or settings.embedding_model
        try:
            res = httpx.Client(transport=sync_transport).post(f"{self.url}/api/embed", json={"model": model, "input": embed_prefix(model, texts, query)}, timeout=120, headers=self.headers)
            res.raise_for_status()
            return res.json()["embeddings"]
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise ModelUnavailable("embedding failed") from e

    def installed(self) -> set[str] | None:
        try:
            tags = httpx.Client(transport=sync_transport).get(f"{self.url}/api/tags", timeout=3, headers=self.headers).raise_for_status().json()["models"]
            return {t["name"] for t in tags} | {t["name"].removesuffix(":latest") for t in tags}
        except (httpx.HTTPError, KeyError, ValueError):
            return None


class HostedEngine:
    """Any service with an OpenAI-style API: DeepInfra, Together AI, OpenRouter, Fireworks, a vLLM server."""

    def __init__(self, url: str, key: str):
        self.url, self.headers = url.rstrip("/"), {"Authorization": f"Bearer {key}"} if key else {}

    async def chat(self, model, messages, temperature, max_tokens, context, extra=None, json_mode=False) -> AsyncIterator[Piece]:
        body = {**(extra or {}), "model": model, "messages": messages, "stream": True, "temperature": temperature,
                "max_tokens": max_tokens, "stream_options": {"include_usage": True}}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        timeout = httpx.Timeout(settings.generation_timeout_seconds, connect=10)
        try:
            async with httpx.AsyncClient(timeout=timeout, headers=self.headers, transport=transport) as client:
                async with client.stream("POST", f"{self.url}/chat/completions", json=body) as res:
                    if res.status_code == 400 and (b"stream_options" in (said := await res.aread()) or b"response_format" in said):
                        # Some providers don't accept one of these. The reply is still parsed and checked either way.
                        body.pop("stream_options" if b"stream_options" in said else "response_format")
                        async with client.stream("POST", f"{self.url}/chat/completions", json=body) as again:
                            async for piece in self._read(again):
                                yield piece
                        return
                    async for piece in self._read(res):
                        yield piece
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise ModelUnavailable("cannot reach the provider") from e
        except httpx.HTTPError as e:
            raise InferenceError(type(e).__name__) from e

    @staticmethod
    def problem(status: int) -> str:
        return {401: "the key was refused", 403: "the key was refused", 404: "the provider doesn't offer this model",
                402: "the provider account has no credit", 429: "the provider is busy or the account limit was reached"}.get(status, f"the provider returned {status}")

    async def _read(self, res) -> AsyncIterator[Piece]:
        if res.status_code >= 400:
            # Every refusal before the first word moves the reply on to the next model in the list.
            raise ModelUnavailable(self.problem(res.status_code))
        think, usage, said = ThinkFilter(), None, ""
        async for line in res.aiter_lines():
            line = line.strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                event = json.loads(data)
            except ValueError:
                continue
            if event.get("error"):
                raise InferenceError("the provider reported an error")
            usage = event.get("usage") or usage
            for choice in event.get("choices") or []:
                text = (choice.get("delta") or {}).get("content") or ""  # reasoning_content is never shown
                if text and (text := think.feed(text)):
                    said += text
                    yield Piece(text)
        if rest := think.finish():
            said += rest
            yield Piece(rest)
        usage = usage or {}
        details = usage.get("completion_tokens_details") or {}
        yield Piece("", usage.get("prompt_tokens"), usage.get("completion_tokens") or estimate_tokens(said), details.get("reasoning_tokens") or 0)

    def embed(self, texts: list[str], query=False, model: str = "") -> list[list[float]]:
        try:
            res = httpx.Client(transport=sync_transport).post(f"{self.url}/embeddings", json={"model": model, "input": embed_prefix(model, texts, query), "encoding_format": "float"},
                                                              timeout=120, headers=self.headers)
            res.raise_for_status()
            rows = sorted(res.json()["data"], key=lambda r: r.get("index", 0))
            return [r["embedding"] for r in rows]
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as e:
            raise ModelUnavailable("embedding failed") from e

    def check(self) -> tuple[bool, set[str], str]:
        """Is the key accepted, and which models does the account see?"""
        try:
            res = httpx.Client(transport=sync_transport).get(f"{self.url}/models", timeout=8, headers=self.headers)
        except httpx.HTTPError:
            return False, set(), "can't reach the provider"
        if res.status_code >= 400:
            return False, set(), self.problem(res.status_code)
        try:
            data = res.json()
            rows = data.get("data", data) if isinstance(data, dict) else data
            return True, {r.get("id", "") for r in rows if isinstance(r, dict)}, ""
        except (ValueError, AttributeError):
            return True, set(), ""


class DemoEngine:
    """Scripted replies, clearly labelled in the interface. Lets you try every screen without a GPU."""

    async def chat(self, model, messages, temperature, max_tokens, context, extra=None, json_mode=False) -> AsyncIterator[Piece]:
        answer = demo_answer(messages)
        for word in re.findall(r"\S+\s*|\s+", answer):
            await asyncio.sleep(0.012 if not settings.env == "test" else 0)
            yield Piece(word)
        yield Piece("", sum(estimate_tokens(m["content"]) for m in messages), estimate_tokens(answer))

    def embed(self, texts: list[str], query=False, model=None) -> list[list[float]]:
        """Hashed word counts: real keyword similarity, no understanding of meaning."""
        out = []
        for text in texts:
            v = [0.0] * 512
            for w in re.findall(r"\w{3,}", text.lower()):
                v[int(hashlib.md5(w.rstrip("s").encode()).hexdigest()[:8], 16) % 512] += 1
            size = math.sqrt(sum(x * x for x in v)) or 1
            out.append([x / size for x in v] if any(v) else [1 / math.sqrt(512)] * 512)
        return out

    def installed(self):
        return {"demo"}


class NoEngine:
    """INFERENCE_ENGINE=hosted: there is no Ollama server, so every model must come from a provider."""

    async def chat(self, model, messages, temperature, max_tokens, context, extra=None, json_mode=False) -> AsyncIterator[Piece]:
        raise ModelUnavailable("there's no Ollama server; this model needs a provider")
        yield Piece()

    def embed(self, texts, query=False, model=None):
        raise ModelUnavailable("choose a provider for document search in Administration > AI models")

    def installed(self):
        return None


# ---------- Routing ----------
@dataclass
class Route:
    provider_id: str
    provider: str
    kind: str
    url: str
    key: str
    model: str
    extra: dict = field(default_factory=dict)
    enabled: bool = True

    def engine(self):
        return OllamaEngine(self.url, self.key) if self.kind == "ollama" else HostedEngine(self.url, self.key)


@dataclass
class Table:
    at: float = 0.0
    routes: dict[str, Route] = field(default_factory=dict)  # model name -> where it runs
    providers: dict[str, Route] = field(default_factory=dict)  # provider id -> connection, model left empty
    default_hosted: bool = False
    search: dict = field(default_factory=dict)


_table = Table()
_checks: dict[str, tuple[float, bool, set[str], str]] = {}
TABLE_SECONDS, CHECK_SECONDS = 15, 300


def forget():
    """Call after a provider, model or search setting changes."""
    _table.at = 0
    _checks.clear()


def table() -> Table:
    if time.monotonic() - _table.at < TABLE_SECONDS:
        return _table
    from sqlalchemy import select

    from .db import SessionLocal
    from .models import LlmModel, Provider
    from .security import decrypt
    from .site import private_row

    with SessionLocal() as db:
        providers = {}
        for p in db.scalars(select(Provider)):
            try:
                key = decrypt(p.api_key) if p.api_key else ""
            except Exception:  # SECRET_KEY changed since the key was saved
                key = ""
            providers[p.id] = Route(p.id, p.name, p.kind, p.base_url, key, "", dict(p.extra or {}), p.is_enabled)
        routes, default_hosted = {}, False
        for m in db.scalars(select(LlmModel)):
            if m.provider_id and (p := providers.get(m.provider_id)):
                routes[m.name] = Route(p.provider_id, p.provider, p.kind, p.url, p.key, m.api_model or m.name, p.extra, p.enabled)
                default_hosted = default_hosted or (m.is_default and m.is_enabled)
    _table.routes, _table.providers, _table.default_hosted = routes, providers, default_hosted
    _table.search = dict(private_row(3))
    _table.at = time.monotonic()
    return _table


class Router:
    """Sends each request to wherever its model runs."""

    def __init__(self):
        self.local = {"ollama": OllamaEngine, "hosted": NoEngine}.get(settings.inference_engine, DemoEngine)()

    async def chat(self, model, messages, temperature, max_tokens, context, json_mode=False) -> AsyncIterator[Piece]:
        route = table().routes.get(model)
        if route is None:
            async for piece in self.local.chat(model, messages, temperature, max_tokens, context, json_mode=json_mode):
                yield piece
            return
        if not route.enabled:
            raise ModelUnavailable(f"{route.provider} is switched off")
        async for piece in route.engine().chat(route.model, messages, temperature, max_tokens, context, route.extra, json_mode=json_mode):
            yield piece

    def search_route(self) -> tuple[Route | None, str]:
        t = table()
        provider = t.providers.get(t.search.get("provider_id") or "")
        return (provider, t.search.get("model") or "") if provider else (None, settings.embedding_model)

    def embed(self, texts: list[str], query=False) -> list[list[float]]:
        route, model = self.search_route()
        if route is None:
            return self.local.embed(texts, query)
        if not route.enabled:
            raise ModelUnavailable(f"{route.provider} is switched off")
        return route.engine().embed(texts, query, model=model)

    def embed_identity(self) -> str:
        """Vectors from different models can't be compared, so each gets its own collection."""
        route, model = self.search_route()
        if route:
            return f"{route.provider_id[:8]}_{model}"
        return {"ollama": settings.embedding_model, "hosted": "none"}.get(settings.inference_engine, "demo")

    def installed(self):
        return self.local.installed()


engine = Router()


def provider_status(route: Route) -> tuple[bool, set[str], str]:
    hit = _checks.get(route.provider_id)
    if hit and time.monotonic() - hit[0] < CHECK_SECONDS:
        return hit[1:]
    if route.kind == "ollama":
        found = OllamaEngine(route.url, route.key).installed()
        result = (found is not None, found or set(), "" if found is not None else "can't reach this Ollama server")
    else:
        result = HostedEngine(route.url, route.key).check()
    _checks[route.provider_id] = (time.monotonic(), *result)
    return result


def model_status(names: list[str]) -> dict[str, tuple[bool, str]]:
    """For each model: is it answering, and if not, why."""
    t, out, local = table(), {}, None
    for n in names:
        route = t.routes.get(n)
        if route is None:
            if local is None:
                local = engine.installed()
            if local == {"demo"}:
                out[n] = (True, "")
            else:
                out[n] = (bool(local and n in local), "" if local and n in local else "not installed in Ollama" if local is not None else "no Ollama server is set up" if settings.inference_engine == "hosted" else "can't reach Ollama")
            continue
        if not route.enabled:
            out[n] = (False, f"{route.provider} is switched off")
            continue
        ok, ids, why = provider_status(route)
        if ok and ids and route.model not in ids:
            ok, why = False, f"{route.provider} doesn't list this model"
        out[n] = (ok, why)
    return out


def model_health(names: list[str]) -> dict[str, bool]:
    return {n: ok for n, (ok, _) in model_status(names).items()}


def demo_active() -> bool:
    """True when learners would get scripted replies: no Ollama and the default model isn't hosted."""
    return settings.inference_engine == "demo" and not table().default_hosted


def engine_label() -> str:
    t = table()
    if t.default_hosted:
        return "hosted"
    return settings.inference_engine
