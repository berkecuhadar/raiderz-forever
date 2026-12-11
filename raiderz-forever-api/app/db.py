import asyncio
import os
from dataclasses import dataclass, field
from typing import Any
from dotenv import load_dotenv
import httpx

load_dotenv()

_schema_ready = False
_schema_lock = asyncio.Lock()
_shared_client: "TursoHttpClient | None" = None


@dataclass
class QueryResult:
    columns: list[str] = field(default_factory=list)
    rows: list[list[Any]] = field(default_factory=list)
    affected_row_count: int = 0

    def dicts(self) -> list[dict[str, Any]]:
        return [dict(zip(self.columns, row)) for row in self.rows]

    def scalar(self, default: Any = None) -> Any:
        return self.rows[0][0] if self.rows and self.rows[0] else default


class TursoHttpClient:
    def __init__(self, base_url: str, auth_token: str) -> None:
        clean_url = base_url.strip().rstrip("/")
        if clean_url.startswith("libsql://"):
            clean_url = "https://" + clean_url[len("libsql://") :]
        elif clean_url.startswith("wss://"):
            clean_url = "https://" + clean_url[len("wss://") :]
        elif clean_url.startswith("ws://"):
            clean_url = "http://" + clean_url[len("ws://") :]

        self.pipeline_url = f"{clean_url}/v2/pipeline"
        self.headers = {
            "Authorization": f"Bearer {auth_token.strip()}",
            "Content-Type": "application/json",
        }
        self._http = httpx.AsyncClient(
            timeout=15.0,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )

    @staticmethod
    def _encode_arg(val: Any) -> dict[str, Any]:
        if val is None:
            return {"type": "null"}
        if isinstance(val, bool):
            return {"type": "integer", "value": "1" if val else "0"}
        if isinstance(val, int):
            return {"type": "integer", "value": str(val)}
        if isinstance(val, float):
            return {"type": "float", "value": val}
        return {"type": "text", "value": str(val)}

    @staticmethod
    def _decode_val(cell: dict[str, Any]) -> Any:
        cell_type = cell.get("type")
        if cell_type == "null" or cell_type is None:
            return None
        if cell_type == "integer":
            return int(cell["value"])
        if cell_type == "float":
            return float(cell["value"])
        return cell.get("value")

    def _to_result(self, raw: dict[str, Any]) -> QueryResult:
        return QueryResult(
            columns=[c.get("name", "") for c in (raw.get("cols") or [])],
            rows=[[self._decode_val(cell) for cell in row] for row in (raw.get("rows") or [])],
            affected_row_count=int(raw.get("affected_row_count") or 0),
        )

    async def _run_requests(self, requests: list[dict[str, Any]]) -> list[dict[str, Any]]:
        resp = await self._http.post(
            self.pipeline_url,
            headers=self.headers,
            json={"requests": requests},
        )
        resp.raise_for_status()
        payload = resp.json()
        results = payload.get("results") or []

        parsed_results: list[dict[str, Any]] = []
        for item in results:
            if item.get("type") == "error":
                err_msg = (item.get("error") or {}).get("message", "Turso sorgu hatası")
                raise RuntimeError(f"Turso hatası: {err_msg}")
            if item.get("type") == "ok":
                response = item.get("response") or {}
                if response.get("type") == "execute":
                    parsed_results.append(response.get("result") or {})
        return parsed_results

    async def execute_many(
        self, statements: list[tuple[str, list[Any] | None]]
    ) -> list[QueryResult]:
        """Run several statements in a single HTTP round trip."""
        reqs: list[dict[str, Any]] = [
            {
                "type": "execute",
                "stmt": {"sql": sql, "args": [self._encode_arg(a) for a in (args or [])]},
            }
            for sql, args in statements
        ]
        reqs.append({"type": "close"})
        return [self._to_result(raw) for raw in await self._run_requests(reqs)]

    async def batch(self, statements: list[str]) -> None:
        await self.execute_many([(sql, None) for sql in statements])

    async def execute(self, sql: str, args: list[Any] | None = None) -> QueryResult:
        results = await self.execute_many([(sql, args)])
        return results[0] if results else QueryResult()

    async def close(self) -> None:
        await self._http.aclose()


def create_db_client() -> TursoHttpClient:
    url = os.getenv("TURSO_DATABASE_URL", "").strip()
    token = os.getenv("TURSO_AUTH_TOKEN", "").strip()
    if not url:
        raise RuntimeError("TURSO_DATABASE_URL ortam değişkeni tanımlanmalı.")
    if not token:
        raise RuntimeError("TURSO_AUTH_TOKEN ortam değişkeni tanımlanmalı.")
    return TursoHttpClient(url, token)


def get_db_client() -> TursoHttpClient:
    """Process-wide client so TLS connections to Turso are reused across requests."""
    global _shared_client
    if _shared_client is None:
        _shared_client = create_db_client()
    return _shared_client


async def close_db_client() -> None:
    global _shared_client
    if _shared_client is not None:
        await _shared_client.close()
        _shared_client = None


async def ensure_schema(client: TursoHttpClient) -> None:
    global _schema_ready
    if _schema_ready:
        return

    async with _schema_lock:
        if _schema_ready:
            return
        await client.batch(
            [
                """
                CREATE TABLE IF NOT EXISTS characters (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    region TEXT NOT NULL,
                    ruleset_id INTEGER,
                    ruleset_name TEXT,
                    slug TEXT NOT NULL,
                    first_name TEXT NOT NULL,
                    last_name TEXT NOT NULL,
                    level INTEGER NOT NULL DEFAULT 1,
                    faction TEXT NOT NULL,
                    race_name TEXT NOT NULL,
                    class_id INTEGER NOT NULL,
                    class_name TEXT NOT NULL,
                    class_icon_url TEXT,
                    spec_name TEXT,
                    spec_icon_url TEXT,
                    role TEXT NOT NULL DEFAULT 'DPS',
                    avatar_url TEXT,
                    render_url TEXT,
                    guild_id INTEGER,
                    guild_name TEXT,
                    guild_slug TEXT,
                    raiderz_score REAL NOT NULL DEFAULT 0,
                    equipment_json TEXT NOT NULL,
                    statistics_json TEXT NOT NULL,
                    updated_at INTEGER NOT NULL,
                    UNIQUE(region, slug)
                )
                """,
                # Region and guild slug are stored lowercase so queries can compare
                # them directly and use the indexes below.
                "UPDATE characters SET region = LOWER(region) WHERE region <> LOWER(region)",
                "UPDATE characters SET guild_slug = LOWER(guild_slug) "
                "WHERE guild_slug IS NOT NULL AND guild_slug <> LOWER(guild_slug)",
                "CREATE INDEX IF NOT EXISTS idx_characters_guild ON characters(region, guild_slug)",
                "CREATE INDEX IF NOT EXISTS idx_characters_ruleset ON characters(region, ruleset_name)",
                "CREATE INDEX IF NOT EXISTS idx_characters_rank "
                "ON characters(region, raiderz_score DESC, level DESC, updated_at DESC)",
                "CREATE INDEX IF NOT EXISTS idx_characters_guild_rank "
                "ON characters(region, guild_slug, raiderz_score DESC, level DESC, updated_at DESC)",
                """
                CREATE TABLE IF NOT EXISTS asset_icons (
                    cache_key TEXT PRIMARY KEY,
                    url TEXT NOT NULL
                )
                """,
                # Item levels never change for an item id, so they are fetched once.
                """
                CREATE TABLE IF NOT EXISTS item_levels (
                    item_id INTEGER PRIMARY KEY,
                    level INTEGER NOT NULL
                )
                """,
                # Locks, sync cursors and model markers used to live in asset_icons.
                """
                CREATE TABLE IF NOT EXISTS kv_store (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at INTEGER NOT NULL DEFAULT 0
                )
                """,
                "DELETE FROM asset_icons WHERE cache_key LIKE 'guild\\_cursor:%' ESCAPE '\\' "
                "OR cache_key LIKE 'guild\\_sync\\_lock:%' ESCAPE '\\'",
                """
                CREATE TABLE IF NOT EXISTS score_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    region TEXT NOT NULL,
                    slug TEXT NOT NULL,
                    ts INTEGER NOT NULL,
                    score REAL NOT NULL,
                    level INTEGER NOT NULL
                )
                """,
                "CREATE INDEX IF NOT EXISTS idx_score_history_char "
                "ON score_history(region, slug, ts)",
            ]
        )
        _schema_ready = True


async def kv_get(client: TursoHttpClient, key: str) -> str | None:
    val = (await client.execute("SELECT value FROM kv_store WHERE key = ?", [key])).scalar()
    return None if val is None else str(val)


async def kv_set(client: TursoHttpClient, key: str, value: str, now: int = 0) -> None:
    await client.execute(
        """
        INSERT INTO kv_store (key, value, updated_at) VALUES (?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
        """,
        [key, value, now],
    )
