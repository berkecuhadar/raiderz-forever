import asyncio
import json
import time

import pytest
from fastapi import HTTPException

from app import bnet_service, ratelimit, routes, sync_service, validation


def run(coro):
    return asyncio.run(coro)


# ---- ranking ---------------------------------------------------------------


@pytest.fixture
def board(db):
    db.add_character("a-x", 900, 60, 1, "g1", spec="Arms", ruleset="Normal")
    db.add_character("b-x", 800, 60, 2, "g1", role="Tank", spec="Arms", ruleset="Normal")
    db.add_character("c-x", 800, 60, 3, "g2", spec="Fury", ruleset="Normal")
    db.add_character("d-x", 100, 20, 4, ruleset="Hardcore")
    return db


def test_rank_summary_global_and_guild(board):
    s = run(routes.compute_rank_summary(board, "eu", "b-x", "g1"))
    assert s["global"] == {"rank": 3, "total": 4}
    assert s["guild"] == {"rank": 2, "total": 2}


def test_rank_summary_unknown_character(board):
    s = run(routes.compute_rank_summary(board, "eu", "zzz-x"))
    assert s["global"] == {"rank": 0, "total": 4}


def test_rank_summary_is_ruleset_scoped(board):
    s = run(routes.compute_rank_summary(board, "eu", "b-x", ruleset="normal"))
    assert s["global"] == {"rank": 3, "total": 3}  # ties: newer update ranks first
    hc = run(routes.compute_rank_summary(board, "eu", "d-x", ruleset="hardcore"))
    assert hc["global"] == {"rank": 1, "total": 1}


def test_spec_percentile(board):
    s = run(routes.compute_rank_summary(board, "eu", "b-x", class_id=1, spec_name="Arms", score=800))
    assert s["spec"] == {"total": 2, "percentile": 0.0}
    top = run(routes.compute_rank_summary(board, "eu", "a-x", class_id=1, spec_name="Arms", score=900))
    assert top["spec"]["percentile"] == 100.0


def test_leaderboard_order_rank_and_filters(board):
    lb = run(routes.get_leaderboard_data(board, "eu", character_slug="c-x"))
    assert [p["slug"] for p in lb["players"]] == ["a-x", "c-x", "b-x", "d-x"]
    assert (lb["rank"], lb["total"]) == (2, 4)

    lb = run(routes.get_leaderboard_data(board, "eu", role="tank", character_slug="b-x"))
    assert (lb["rank"], lb["total"]) == (1, 1)

    lb = run(routes.get_leaderboard_data(board, "eu", ruleset="hardcore"))
    assert [p["slug"] for p in lb["players"]] == ["d-x"]

    lb = run(routes.get_leaderboard_data(board, "eu", ruleset="normal", character_slug="b-x"))
    assert (lb["rank"], lb["total"]) == (3, 3)

    # Outside the filtered set: reports where it would rank.
    lb = run(routes.get_leaderboard_data(board, "eu", guild_slug="g1", character_slug="d-x"))
    assert (lb["rank"], lb["total"]) == (3, 2)


# ---- guild lock / kv / history / rescore -------------------------------------


def test_guild_lock_cooldown(db):
    now = int(time.time())
    assert run(sync_service._try_acquire_guild_lock(db, "L", now))
    assert not run(sync_service._try_acquire_guild_lock(db, "L", now + 10))
    after = now + sync_service.GUILD_SYNC_COOLDOWN_SEC + 1
    assert run(sync_service._try_acquire_guild_lock(db, "L", after))


def test_legacy_lock_rows_are_removed_from_asset_icons(db):
    from app import db as dbmod

    db.conn.execute("INSERT INTO asset_icons VALUES ('guild_sync_lock:eu:x', '1')")
    db.conn.execute("INSERT INTO asset_icons VALUES ('item:5', 'http://i')")
    dbmod._schema_ready = False
    run(dbmod.ensure_schema(db))
    keys = {r[0] for r in db.conn.execute("SELECT cache_key FROM asset_icons")}
    assert keys == {"item:5"}


def test_history_only_records_score_changes(db):
    def record(ts, score):
        run(db.execute(sync_service._HISTORY_SQL, ["eu", "a-x", ts, score, 60, "eu", "a-x", score]))

    record(1, 500.0)
    record(2, 500.0)
    record(3, 520.5)
    rows = db.conn.execute("SELECT ts, score FROM score_history ORDER BY ts").fetchall()
    assert rows == [(1, 500.0), (3, 520.5)]


def test_rescore_all_updates_scores_from_stored_data(db):
    stats = {"melee_crit": {"value": 25.0}, "strength": {"effective": 280}, "melee_hit": {"value": 8},
             "expertise": {"value": 6.5}, "agility": {"effective": 300}, "melee_haste": {"value": 8}}
    db.add_character("w-x", 1.0, 60, spec="Arms", class_name="Warrior", role="DPS",
                     equipment=json.dumps([{"slot": "HEAD", "quality": "EPIC", "itemLevel": 70}]),
                     statistics=json.dumps(stats))
    db.add_character("broken-x", 1.0, 60, class_name="Warrior", equipment="not json")
    changed = run(sync_service.rescore_all(db, page_size=1))
    row = db.conn.execute("SELECT raiderz_score, role FROM characters WHERE slug='w-x'").fetchone()
    assert row[0] > 1.0 and row[1] == "Melee DPS"
    assert changed >= 1  # the broken row is skipped, not fatal


def test_kv_roundtrip(db):
    from app.db import kv_get, kv_set

    assert run(kv_get(db, "k")) is None
    run(kv_set(db, "k", "1"))
    run(kv_set(db, "k", "2"))
    assert run(kv_get(db, "k")) == "2"


# ---- validation / security ---------------------------------------------------


@pytest.mark.parametrize("bad", ["evil.com#", "xx", "", "EU/..", "eu "[:0]])
def test_bad_regions_rejected(bad):
    with pytest.raises(HTTPException):
        validation.clean_region(bad)


@pytest.mark.parametrize("bad", ["../x", "a/b", "a b", "a1", "", "a" * 30, "a%2f", "a\nb"])
def test_bad_names_rejected(bad):
    with pytest.raises(HTTPException):
        validation.clean_name(bad, "n")


def test_good_names_accepted():
    assert validation.clean_name("Ölüm", "n") == "ölüm"
    assert validation.clean_name("O'Neil", "n") == "o'neil"
    assert validation.clean_slug("my-guild-2", "g") == "my-guild-2"
    assert validation.clean_region(" EU ") == "eu"


def test_region_cannot_redirect_token():
    with pytest.raises(ValueError):
        bnet_service.get_region_hosts("evil.com#")
    assert bnet_service.path_segment("../a/b") == "..%2Fa%2Fb"


def test_token_only_goes_to_blizzard_hosts():
    ok = bnet_service.is_trusted_api_url
    assert ok("https://eu.api.blizzard.com/data/wow/media/item/1")
    assert not ok("https://eu.api.blizzard.com.evil.com/x")
    assert not ok("http://eu.api.blizzard.com/x")
    assert not ok("https://evil.com/eu.api.blizzard.com")


# ---- rate limiter --------------------------------------------------------------


def test_rate_limiter_window():
    lim = ratelimit.SlidingWindowLimiter()
    limit, window = ratelimit.LIMITS["heavy"]
    for i in range(limit):
        assert lim.check("1.1.1.1", "heavy", now=100.0 + i * 0.01) == 0
    wait = lim.check("1.1.1.1", "heavy", now=101.0)
    assert 0 < wait <= window
    assert lim.check("2.2.2.2", "heavy", now=101.0) == 0  # other clients unaffected
    assert lim.check("1.1.1.1", "heavy", now=100.0 + window + 1) == 0  # window slid


def test_rate_limit_buckets():
    assert ratelimit.bucket_for("/api/forever/character") == "heavy"
    assert ratelimit.bucket_for("/api/forever/leaderboard") == "light"
    assert ratelimit.bucket_for("/api/forever/guild/sync-auto") == "admin"
    assert ratelimit.bucket_for("/health") is None


def test_http_layer(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.setitem(ratelimit.LIMITS, "light", (3, 60.0))
    ratelimit.limiter._hits.clear()
    c = TestClient(app)
    codes = [c.get("/api/forever/meta").status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]
    r = c.get("/api/forever/meta", headers={"Origin": "http://localhost:5173"})
    assert r.status_code == 429 and r.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "retry-after" in r.headers

    ratelimit.limiter._hits.clear()
    assert c.get("/api/forever/character", params={"region": "evil.com#", "firstName": "a", "lastName": "b"}).status_code == 422
    assert c.get("/api/forever/character", params={"region": "eu", "firstName": "../x", "lastName": "b"}).status_code == 400
    assert c.post("/api/forever/guild/sync-auto", params={"region": "eu", "guildSlug": "g"}).status_code == 403
    assert c.options("/api/forever/leaderboard", headers={"Origin": "https://evil.com", "Access-Control-Request-Method": "GET"}).headers.get("access-control-allow-origin") is None
    ratelimit.limiter._hits.clear()


def test_health_accepts_head_for_uptime_monitors(client):
    assert client.get("/api/forever/health").status_code == 200
    assert client.head("/api/forever/health").status_code == 200
