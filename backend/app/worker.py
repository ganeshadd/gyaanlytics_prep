"""Background work: reads documents and keeps subscriptions up to date. Run as many as you need."""
import logging
import signal
import threading
import time

import httpx
from sqlalchemy import delete

from . import store
from .billing import reconcile, sweep
from .mailer import flush_outbox
from .config import get_settings
from .db import SessionLocal
from .models import Invitation, LoginSession, OneTimeToken, now
from .rag import process_next

log = logging.getLogger("gyaan.worker")


def tidy():
    with SessionLocal() as db:
        sweep(db)
        reconcile(db)
        for model in (LoginSession, OneTimeToken, Invitation):
            db.execute(delete(model).where(model.expires_at < now()))
        db.commit()


def read_gpu():
    """Copies readings from the GPU server into Redis, where the dashboard finds them."""
    url = get_settings().gpu_metrics_url
    if not url:
        return
    try:
        from .inference import ollama_headers
        data = httpx.get(url, timeout=3, headers=ollama_headers()).raise_for_status().json()
        store.r.hset("gpu:latest", mapping={k: str(data[k]) for k in ("utilization", "memory_used", "memory_total")})
        store.r.expire("gpu:latest", 90)
    except (httpx.HTTPError, KeyError, ValueError):
        log.warning("GPU readings unavailable")


def run(stop: threading.Event):
    next_tidy = next_gpu = 0.0
    while not stop.is_set():
        busy = False
        try:
            store.r.set("worker:beat", "1", ex=300)
            if time.time() >= next_tidy:
                next_tidy = time.time() + 120
                tidy()
            if time.time() >= next_gpu:
                next_gpu = time.time() + 20
                read_gpu()
            flush_outbox()
            busy = process_next()
        except Exception:
            log.exception("worker error; retrying")
            stop.wait(5)
        if not busy:
            stop.wait(1.5)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    stopping = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stopping.set())
    signal.signal(signal.SIGINT, lambda *_: stopping.set())
    run(stopping)
