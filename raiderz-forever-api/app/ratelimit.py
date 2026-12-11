"""In-process sliding-window rate limiter, keyed by client IP.

Good enough for a single worker. With several workers or instances each one counts
on its own, so put a shared limiter (reverse proxy / Redis) in front in that case.
"""

import os
import time
from collections import deque

from fastapi import Request
from fastapi.responses import JSONResponse

TRUST_PROXY = os.getenv("TRUST_PROXY", "").strip().lower() in {"1", "true", "yes"}

# (max requests, window seconds) per bucket.
LIMITS: dict[str, tuple[int, float]] = {
    # Each uncached character lookup costs several Blizzard calls.
    "heavy": (int(os.getenv("RATE_LIMIT_HEAVY", "12")), 60.0),
    "light": (int(os.getenv("RATE_LIMIT_LIGHT", "120")), 60.0),
    "admin": (10, 60.0),
}

_HEAVY_PATHS = ("/api/forever/character",)
_ADMIN_PREFIXES = ("/api/forever/guild/", "/api/forever/admin/")
_MAX_TRACKED = 20_000


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[tuple[str, str], deque[float]] = {}
        self._calls = 0

    def check(self, ip: str, bucket: str, now: float | None = None) -> float:
        """Record a hit. Returns 0 if allowed, else seconds until a slot frees up."""
        now = time.monotonic() if now is None else now
        limit, window = LIMITS[bucket]
        hits = self._hits.setdefault((ip, bucket), deque())
        while hits and hits[0] <= now - window:
            hits.popleft()
        if len(hits) >= limit:
            return max(0.1, hits[0] + window - now)
        hits.append(now)
        self._sweep(now)
        return 0.0

    def _sweep(self, now: float) -> None:
        self._calls += 1
        if self._calls % 500 and len(self._hits) < _MAX_TRACKED:
            return
        longest = max(w for _, w in LIMITS.values())
        for key in [k for k, q in self._hits.items() if not q or q[-1] <= now - longest]:
            del self._hits[key]


limiter = SlidingWindowLimiter()


def bucket_for(path: str) -> str | None:
    if path.startswith(_ADMIN_PREFIXES):
        return "admin"
    if path in _HEAVY_PATHS:
        return "heavy"
    if path.startswith("/api/"):
        return "light"
    return None


def client_ip(request: Request) -> str:
    if TRUST_PROXY:
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def rate_limit_middleware(request: Request, call_next):
    if request.method == "OPTIONS":
        return await call_next(request)
    bucket = bucket_for(request.url.path)
    if bucket:
        wait = limiter.check(client_ip(request), bucket)
        if wait:
            return JSONResponse(
                {"detail": "Too many requests, slow down."},
                status_code=429,
                headers={"Retry-After": str(int(wait) + 1)},
            )
    return await call_next(request)
