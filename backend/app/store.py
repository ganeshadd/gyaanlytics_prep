"""Redis: rate limits and the inference queue, shared by every API process."""
import asyncio
import time
import uuid
from contextlib import asynccontextmanager

import redis
import redis.asyncio as aredis

from .config import get_settings
from .errors import AppError

settings = get_settings()
r = redis.Redis.from_url(settings.redis_url, decode_responses=True)

_HIT = r.register_script("""
local n = redis.call('INCR', KEYS[1])
if n == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return {n, redis.call('TTL', KEYS[1])}
""")


def limit(bucket: str, who: str, max_hits: int, seconds: int):
    count, ttl = _HIT(keys=[f"rl:{bucket}:{who}"], args=[seconds])
    if count > max_hits:
        wait = max(int(ttl), 1)
        human = f"{wait} seconds" if wait < 90 else f"{round(wait / 60)} minutes"
        raise AppError(429, "rate_limited", f"Too many attempts. Try again in {human}.", headers={"Retry-After": str(wait)})


def clear_limit(bucket: str, who: str):
    r.delete(f"rl:{bucket}:{who}")


# Waiting tickets are served in order. Both sets hold leases, so a crashed process never blocks the queue.
_ENTER = """
local now, lease, cap = tonumber(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now)
redis.call('ZREMRANGEBYSCORE', KEYS[3], '-inf', now)
for _, t in ipairs(redis.call('ZRANGE', KEYS[2], 0, -1)) do
  if not redis.call('ZSCORE', KEYS[3], t) then redis.call('ZREM', KEYS[2], t) end
end
redis.call('ZADD', KEYS[3], now + 10, ARGV[4])
local rank = redis.call('ZRANK', KEYS[2], ARGV[4])
if not rank then return -1 end
local free = cap - redis.call('ZCARD', KEYS[1])
if rank < free then
  redis.call('ZREM', KEYS[2], ARGV[4]); redis.call('ZREM', KEYS[3], ARGV[4])
  redis.call('ZADD', KEYS[1], now + lease, ARGV[4])
  return 0
end
return rank - free + 1
"""
RUN, WAIT, ALIVE = "gen:running", "gen:waiting", "gen:alive"


def queue_state() -> dict:
    r.zremrangebyscore(RUN, "-inf", time.time())
    return {"running": r.zcard(RUN), "waiting": r.zcard(WAIT), "capacity": settings.max_concurrent_generations}


@asynccontextmanager
async def generation_slot(on_wait=None):
    """Wait for a place on the GPU. Raises understandable errors when full or too slow."""
    ar = aredis.Redis.from_url(settings.redis_url, decode_responses=True)
    ticket = uuid.uuid4().hex
    try:
        if await ar.zcard(WAIT) >= settings.max_queue_length:
            raise AppError(503, "queue_full", "The assistants are very busy right now. Your credits were not used. Try again in a minute.")
        started = time.time()
        await ar.zadd(ALIVE, {ticket: started + 10})
        await ar.zadd(WAIT, {ticket: started})
        last = None
        while True:
            place = int(await ar.eval(_ENTER, 3, RUN, WAIT, ALIVE, time.time(),
                                      settings.generation_timeout_seconds + 30, settings.max_concurrent_generations, ticket))
            if place == 0:
                break
            if place < 0 or time.time() - started > settings.queue_timeout_seconds:
                raise AppError(503, "queue_timeout", "The wait was too long, so this request was dropped. Your credits were not used. Try again shortly.")
            if place != last and on_wait:
                last = place
                await on_wait(place)
            await asyncio.sleep(0.2)
        yield int((time.time() - started) * 1000)
    finally:
        await ar.zrem(RUN, ticket)
        await ar.zrem(WAIT, ticket)
        await ar.zrem(ALIVE, ticket)
        await ar.aclose()
