import logging
import threading
import time
import uuid
from contextlib import asynccontextmanager

import redis
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text

from . import store
from .config import get_settings
from .db import engine
from .deps import COOKIE
from .errors import AppError
from .routers import admin, admin_ai, admin_commerce, admin_people, admin_workspaces, auth, billing, chat, documents, learning, orgs, resume, support

settings = get_settings()


class JsonLogs(logging.Formatter):
    """One JSON object per line, for log collectors such as Loki or CloudWatch."""

    def format(self, record):
        import json
        out = {"time": self.formatTime(record), "level": record.levelname, "logger": record.name, "message": record.getMessage()}
        if record.exc_info:
            out["error"] = self.formatException(record.exc_info)
        return json.dumps(out)


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
if settings.log_format == "json":
    for handler in logging.getLogger().handlers:
        handler.setFormatter(JsonLogs())
if settings.sentry_dsn:
    import sentry_sdk
    sentry_sdk.init(dsn=settings.sentry_dsn, environment=settings.env, traces_sample_rate=0.05, send_default_pii=False)
log = logging.getLogger("gyaan.api")
MAX_BODY = (settings.max_upload_mb + 1) * 1024 * 1024


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.inline_worker:  # development convenience; production runs app.worker as its own process
        from .worker import run
        stop = threading.Event()
        threading.Thread(target=run, args=(stop,), daemon=True).start()
        yield
        stop.set()
    else:
        yield


app = FastAPI(title="Gyaanlytics AI", version="1.0.0", lifespan=lifespan, redoc_url=None,
              docs_url=None if settings.is_prod else "/docs", openapi_url=None if settings.is_prod else "/openapi.json")
for module in (auth, chat, documents, learning, billing, orgs, resume, admin_people, admin_workspaces, admin_commerce, admin_ai, admin, support):
    app.include_router(module.router)
if not settings.is_prod:
    from .routers import dev
    app.include_router(dev.router)


def problem(status: int, code: str, message: str, headers=None):
    return JSONResponse({"error": {"code": code, "message": message}}, status, headers=headers)


@app.middleware("http")
async def guard_requests(request: Request, call_next):
    started, request_id = time.time(), uuid.uuid4().hex[:12]
    declared = request.headers.get("content-length", "0")
    if not declared.isdigit() or int(declared) > MAX_BODY:
        return problem(413, "too_large", f"That's larger than the {settings.max_upload_mb} MB limit.")
    # Cross-site request protection, on top of SameSite cookies. Only our own pages can add this header.
    if request.method not in ("GET", "HEAD", "OPTIONS") and not request.url.path.startswith("/webhooks/"):
        origin = request.headers.get("origin")
        if request.headers.get("x-gyaan") != "web" or (origin and origin != settings.public_url):
            return problem(403, "cross_site", "This request didn't come from the app. Reload the page and try again.")
    response = await call_next(request)
    response.headers["X-Request-Id"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers.setdefault("Cache-Control", "no-store")
    log.info("%s %s %s %dms %s", request.method, request.url.path, response.status_code, (time.time() - started) * 1000, request_id)
    return response


@app.exception_handler(AppError)
async def app_error(request: Request, e: AppError):
    response = problem(e.status, e.code, e.message, e.headers)
    if e.code == "signed_out" and request.cookies.get(COOKIE):
        response.delete_cookie(COOKIE, path="/")
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, e: RequestValidationError):
    first = e.errors()[0]
    field = str(first["loc"][-1]).replace("_", " ") if first.get("loc") else "form"
    message = first["msg"].removeprefix("Value error, ")
    if first["type"] == "value_error" and field != "email":
        return problem(422, "invalid", message)
    return problem(422, "invalid", f"Check the {field}: {message[0].lower() + message[1:]}.")


@app.exception_handler(redis.ConnectionError)
async def redis_down(request: Request, e):
    log.error("redis unavailable")
    return problem(503, "unavailable", "The service is restarting. Try again in a minute.")


@app.exception_handler(Exception)
async def crash(request: Request, e: Exception):
    log.exception("unhandled error on %s", request.url.path)
    return problem(500, "server_error", "Something went wrong on our side. Try again in a minute.")


@app.get("/health", tags=["Health"])
def health():
    checks = {"database": False, "cache": False}
    try:
        with engine.connect() as c:
            c.execute(text("select 1"))
        checks["database"] = True
    except Exception:
        log.error("database unavailable")
    try:
        checks["cache"] = bool(store.r.ping())
    except redis.RedisError:
        log.error("redis unavailable")
    ok = all(checks.values())
    return JSONResponse({"ok": ok, **checks}, 200 if ok else 503)
