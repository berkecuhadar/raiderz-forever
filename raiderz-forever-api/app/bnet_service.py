import asyncio
import os
import time
from urllib.parse import quote, urlsplit
import httpx

VALID_REGIONS = {"eu", "us", "kr", "tw", "cn"}
_TRUSTED_API_SUFFIXES = (".api.blizzard.com", ".battlenet.com.cn")

_token_cache: dict[str, tuple[str, float]] = {}
_token_locks: dict[str, asyncio.Lock] = {reg: asyncio.Lock() for reg in VALID_REGIONS}
_shared_http: httpx.AsyncClient | None = None


def is_valid_region(region: str) -> bool:
    return region.lower().strip() in VALID_REGIONS


def _require_region(region: str) -> str:
    reg = region.lower().strip()
    if reg not in VALID_REGIONS:
        # The region becomes part of a hostname: never let an unknown value through,
        # otherwise the bearer token could be sent to an arbitrary host.
        raise ValueError(f"Unsupported region: {region!r}")
    return reg


def get_region_hosts(region: str) -> tuple[str, str]:
    reg = _require_region(region)
    if reg == "cn":
        return "https://oauth.battlenet.com.cn/token", "https://gateway.battlenet.com.cn"
    return "https://oauth.battle.net/token", f"https://{reg}.api.blizzard.com"


def path_segment(value: str) -> str:
    """Encode one URL path segment; '/' and '..' cannot escape it."""
    return quote(value, safe="")


def is_trusted_api_url(url: str) -> bool:
    """Only send the bearer token to Blizzard API hosts (e.g. for media hrefs)."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(
        host.endswith(sfx) or host == sfx.lstrip(".") for sfx in _TRUSTED_API_SUFFIXES
    )


def get_http_client() -> httpx.AsyncClient:
    """Process-wide client for Blizzard calls so connections are reused."""
    global _shared_http
    if _shared_http is None:
        _shared_http = httpx.AsyncClient(
            timeout=20.0,
            limits=httpx.Limits(max_connections=30, max_keepalive_connections=15),
        )
    return _shared_http


async def close_http_client() -> None:
    global _shared_http
    if _shared_http is not None:
        await _shared_http.aclose()
        _shared_http = None


async def get_access_token(region: str) -> str:
    reg = _require_region(region)

    cached = _token_cache.get(reg)
    if cached and cached[1] > time.time() + 60:
        return cached[0]

    # One token request per region even when many coroutines miss the cache at once.
    async with _token_locks[reg]:
        now = time.time()
        cached = _token_cache.get(reg)
        if cached and cached[1] > now + 60:
            return cached[0]

        client_id = os.getenv("BNET_CLIENT_ID", "").strip()
        client_secret = os.getenv("BNET_CLIENT_SECRET", "").strip()
        if not client_id or not client_secret:
            raise RuntimeError("BNET_CLIENT_ID ve BNET_CLIENT_SECRET tanımlanmalı.")

        oauth_url, _ = get_region_hosts(reg)
        resp = await get_http_client().post(
            oauth_url,
            data={"grant_type": "client_credentials"},
            auth=(client_id, client_secret),
            timeout=15.0,
        )
        resp.raise_for_status()
        data = resp.json()

        token = str(data["access_token"])
        expires_in = float(data.get("expires_in", 86400))
        _token_cache[reg] = (token, now + expires_in)
        return token
