import sqlite3

import pytest

from app import db as dbmod
from app.db import QueryResult


class FakeDb:
    """Runs the exact SQL the app sends to Turso, against in-memory SQLite."""

    def __init__(self) -> None:
        self.conn = sqlite3.connect(":memory:", check_same_thread=False)

    async def execute_many(self, stmts):
        out = []
        for sql, args in stmts:
            cur = self.conn.execute(sql, args or [])
            cols = [d[0] for d in cur.description] if cur.description else []
            rows = [list(r) for r in cur.fetchall()] if cur.description else []
            out.append(QueryResult(cols, rows, cur.rowcount if cur.rowcount > 0 else 0))
        self.conn.commit()
        return out

    async def batch(self, stmts):
        await self.execute_many([(s, None) for s in stmts])

    async def execute(self, sql, args=None):
        return (await self.execute_many([(sql, args)]))[0]

    def add_character(self, slug, score, level=60, updated=1, guild=None, role="DPS",
                      cls=1, spec=None, ruleset="Normal", region="eu",
                      equipment="[]", statistics="{}", class_name="Warrior"):
        self.conn.execute(
            """
            INSERT INTO characters (region, ruleset_name, slug, first_name, last_name, level,
                faction, race_name, class_id, class_name, spec_name, role, guild_slug,
                raiderz_score, equipment_json, statistics_json, updated_at)
            VALUES (?,?,?,?,?,?,'A','H',?,?,?,?,?,?,?,?,?)
            """,
            [region, ruleset, slug, slug, "x", level, cls, class_name, spec, role, guild,
             score, equipment, statistics, updated],
        )
        self.conn.commit()


@pytest.fixture(autouse=True)
def _hermetic_env(monkeypatch):
    # A developer's .env must not change what the tests score against.
    monkeypatch.delenv("RAIDERZ_TABLE_FILE", raising=False)
    monkeypatch.delenv("RAIDERZ_PATCH", raising=False)
    from app import score_service

    score_service.set_calibration({})
    yield
    score_service.set_calibration({})


@pytest.fixture
def db():
    import asyncio

    fake = FakeDb()
    dbmod._schema_ready = False
    asyncio.run(dbmod.ensure_schema(fake))
    return fake
