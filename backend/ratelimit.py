"""Day 13: a rate limiter, so one caller cannot hammer /agent/chat (each call can cost real LLM money).

Idea (fixed window): for every caller keep a counter in Redis that lives for WINDOW seconds.
Each request adds 1. If the counter goes above LIMIT, answer 429 "Too Many Requests".
The counter and its expiry are set in ONE Lua script, so two requests at the same moment cannot
leave a counter that never expires.
"""
import os

from fastapi import HTTPException, Request

import store

CHAT_LIMIT = int(os.environ.get("CHAT_LIMIT", "10"))            # requests allowed ...
CHAT_WINDOW_SECONDS = int(os.environ.get("CHAT_WINDOW_SECONDS", "60"))   # ... per this many seconds

# INCR the counter; if it was just created, give it an expiry. Return the count and the seconds left.
_HIT = store.r.register_script("""
local n = redis.call('INCR', KEYS[1])
if n == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return {n, redis.call('TTL', KEYS[1])}
""")


def hit(name: str, caller: str, limit: int, window: int):
    """Count one request. Returns (allowed, seconds_until_reset)."""
    n, ttl = _HIT(keys=[f"{store.KEY}:rl:{name}:{caller}"], args=[window])
    return n <= limit, max(int(ttl), 1)


def chat_rate_limit(request: Request):
    """FastAPI dependency: add it to a route and the route is limited per client IP."""
    caller = request.client.host if request.client else "unknown"
    allowed, retry_after = hit("chat", caller, CHAT_LIMIT, CHAT_WINDOW_SECONDS)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Too many chat requests. Try again in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )
