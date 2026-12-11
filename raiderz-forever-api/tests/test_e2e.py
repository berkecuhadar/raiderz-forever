"""Whole request path with Blizzard mocked at the HTTP layer and SQLite standing in for Turso."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app import bnet_service, db as dbmod, ratelimit, routes, sync_service
from app.main import app

PROFILE = {
    "name": "Ayla", "surname": "Stone", "level": 60,
    "character_class": {"id": 11, "name": "Druid"},
    "race": {"name": "Night Elf"}, "faction": {"name": "Alliance"},
    "ruleset": {"id": 1, "name": "Hardcore"},
    "guild": {"id": 5, "name": "The Pack", "slug": "The-Pack"},
}
EQUIPMENT = {
    "equipped_items": [
        {
            "item": {"id": 100 + i}, "slot": {"type": slot, "name": slot.title()},
            "quality": {"type": "EPIC"}, "name": f"Item {slot}",
            "media": {"key": {"href": f"https://eu.api.blizzard.com/data/wow/media/item/{100 + i}"}},
            "enchantments": [{"display_string": "Enchant"}],
            **({"weapon": {"dps": {"value": 48.5}}} if slot == "MAIN_HAND" else {}),
        }
        for i, slot in enumerate(["HEAD", "CHEST", "LEGS", "MAIN_HAND"])
    ]
}
STATS = {
    "melee_crit": {"value": 22.0}, "agility": {"effective": 260}, "strength": {"effective": 240},
    "melee_hit": {"value": 6.0}, "expertise": {"value": 6.5}, "attack_power": {"effective": 1400},
}
SPECS = {"specialization_groups": [{"is_active": True, "specializations": [
    {"specialization_name": "Feral Combat", "spent_points": 31},
    {"specialization_name": "Restoration", "spent_points": 20},
]}]}


@pytest.fixture
def client(db, monkeypatch):
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        calls.append(path)
        if request.url.host.startswith("oauth"):
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        assert request.headers["authorization"] == "Bearer tok"
        if path.endswith("/roster"):
            return httpx.Response(200, json={"members": []})
        if "ghost-nobody" in path:
            return httpx.Response(404)
        if path.endswith("/equipment"):
            return httpx.Response(200, json=EQUIPMENT)
        if path.endswith("/statistics"):
            return httpx.Response(200, json=STATS)
        if path.endswith("/specializations"):
            return httpx.Response(200, json=SPECS)
        if path.endswith("/character-media"):
            return httpx.Response(200, json={"assets": [{"key": "avatar", "value": "http://a"}]})
        if "/data/wow/item/" in path:
            return httpx.Response(200, json={"level": 66})
        if "/data/wow/media/" in path:
            return httpx.Response(200, json={"assets": [{"key": "icon", "value": "http://icon"}]})
        if "/profile/wow/character/" in path:
            return httpx.Response(200, json=PROFILE)
        return httpx.Response(500)

    monkeypatch.setenv("BNET_CLIENT_ID", "id")
    monkeypatch.setenv("BNET_CLIENT_SECRET", "secret")
    monkeypatch.setattr(bnet_service, "_shared_http", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    bnet_service._token_cache.clear()
    for module in (routes, sync_service):
        monkeypatch.setattr(module, "get_db_client", lambda: db)
    monkeypatch.setattr(dbmod, "_schema_ready", True)
    ratelimit.limiter._hits.clear()
    test_client = TestClient(app)
    test_client.calls = calls
    yield test_client
    ratelimit.limiter._hits.clear()


def fetch(client, **extra):
    return client.get("/api/forever/character", params={"region": "eu", "firstName": "Ayla", "lastName": "Stone", **extra})


def test_character_flow(client, db):
    r = fetch(client)
    assert r.status_code == 200, r.text
    body = r.json()
    char, bd = body["character"], body["breakdown"]

    assert char["slug"] == "ayla-stone" and char["guild_slug"] == "the-pack"
    assert "equipment_json" not in char
    assert char["equipment"][0]["itemLevel"] == 66
    assert char["equipment"][3]["weaponDps"] == 48.5
    assert char["equipment"][0]["iconUrl"] == "http://icon"

    # "Feral Combat" is not a key in the table; it must resolve by stats, not fall to Balance.
    assert bd["specMatched"] and bd["specKey"] == "Feral_DPS" and char["role"] == "Melee DPS"
    assert bd["score"] == char["raiderz_score"] > 0
    assert sum(s["points"] for s in bd["stats"]) + bd["gear"]["points"] == pytest.approx(bd["score"], abs=1.0)
    hit = next(c for c in bd["caps"] if c["id"] == "melee_hit")
    assert hit["short"] == 2.0 and hit["factor"] == pytest.approx(0.98)

    assert body["rankings"]["global"] == {"rank": 1, "total": 1}
    assert body["rankings"]["spec"]["total"] == 1

    hist = client.get("/api/forever/history", params={"region": "eu", "slug": "ayla-stone"}).json()["points"]
    assert len(hist) == 1 and hist[0]["score"] == char["raiderz_score"]


def test_repeat_and_forced_refresh_are_throttled(client):
    fetch(client)
    blizzard_calls = len(client.calls)
    fetch(client)
    fetch(client, forceRefresh="true")  # row is fresh: served from the database
    assert len(client.calls) == blizzard_calls


def test_forced_refresh_hits_blizzard_when_stale(client, db, monkeypatch):
    fetch(client)
    db.conn.execute("UPDATE characters SET updated_at = 1")
    db.conn.commit()
    before = len(client.calls)
    assert fetch(client, forceRefresh="true").status_code == 200
    assert len(client.calls) > before
    # unchanged score is not appended to history again
    assert len(client.get("/api/forever/history", params={"region": "eu", "slug": "ayla-stone"}).json()["points"]) == 1


def test_unknown_character_is_404(client):
    r = client.get("/api/forever/character", params={"region": "eu", "firstName": "Ghost", "lastName": "Nobody"})
    assert r.status_code == 404


def test_leaderboard_ruleset_filter_through_http(client):
    fetch(client)
    base = {"region": "eu", "characterSlug": "ayla-stone"}
    assert client.get("/api/forever/leaderboard", params={**base, "ruleset": "hardcore"}).json()["total"] == 1
    assert client.get("/api/forever/leaderboard", params={**base, "ruleset": "normal"}).json()["total"] == 0
    assert client.get("/api/forever/leaderboard", params=base).json()["total"] == 1


def test_sync_endpoints_need_admin_token(client, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "s3cret")
    p = {"region": "eu", "guildSlug": "the-pack"}
    assert client.post("/api/forever/guild/sync-batch", params=p).status_code == 401
    assert client.post("/api/forever/guild/sync-batch", params=p, headers={"X-Admin-Token": "nope"}).status_code == 401
    assert client.post("/api/forever/admin/rescore", headers={"X-Admin-Token": "s3cret"}).status_code == 200


def test_rows_without_item_levels_are_upgraded_on_view(client, db):
    import json as _json

    fetch(client)
    stored = _json.loads(db.conn.execute("SELECT equipment_json FROM characters").fetchone()[0])
    for item in stored:
        item.pop("itemLevel")  # what rows synced before item levels existed look like
        item.pop("schema")
    db.conn.execute("UPDATE characters SET equipment_json = ?, updated_at = 1", [_json.dumps(stored)])
    db.conn.commit()

    before = len(client.calls)
    body = fetch(client).json()  # a plain view, no forceRefresh
    assert len(client.calls) > before
    assert body["character"]["equipment"][0]["itemLevel"] == 66
    assert body["breakdown"]["gear"]["estimated"] is False
    # nothing left to upgrade, so the next view is served from the database
    after = len(client.calls)
    fetch(client)
    assert len(client.calls) == after


def test_upgrade_failure_serves_stored_copy(client, db):
    import json as _json

    fetch(client)
    stored = [{k: v for k, v in it.items() if k not in ("itemLevel", "schema")}
              for it in _json.loads(db.conn.execute("SELECT equipment_json FROM characters").fetchone()[0])]
    db.conn.execute("UPDATE characters SET equipment_json = ?, updated_at = 1", [_json.dumps(stored)])
    db.conn.commit()
    import app.routes as r

    async def boom(*a, **k):
        raise RuntimeError("blizzard down")

    original = r.sync_single_character
    r.sync_single_character = boom
    try:
        resp = fetch(client)
    finally:
        r.sync_single_character = original
    assert resp.status_code == 200 and resp.json()["breakdown"]["gear"]["estimated"] is True


def test_item_levels_are_cached_after_first_lookup(client, db):
    fetch(client)
    assert db.conn.execute("SELECT COUNT(*) FROM item_levels").fetchone()[0] == 4
    item_calls = lambda: sum("/data/wow/item/" in c for c in client.calls)  # noqa: E731
    first = item_calls()
    assert first == 4
    db.conn.execute("UPDATE characters SET updated_at = 1")
    db.conn.commit()
    fetch(client, forceRefresh="true")  # stale: re-syncs, but item levels come from the cache
    assert item_calls() == first


def test_item_level_namespace_fallback_and_negative_cache(db, monkeypatch):
    import asyncio
    import time

    from app import asset_service

    hits: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        ns, item = request.url.params["namespace"], request.url.path.rsplit("/", 1)[1]
        hits.append((ns, item))
        if item == "1" and ns.startswith("static-forever"):
            return httpx.Response(200, json={"level": 61})        # forever-only item
        if item == "2" and ns.startswith("static-classic1x"):
            return httpx.Response(200, json={"level": 44})        # inherited classic item
        if item == "4":
            return httpx.Response(503)                            # transient: must not be cached
        return httpx.Response(404)                                # item 3: nowhere

    monkeypatch.setattr(bnet_service, "_token_cache", {"eu": ("tok", time.time() + 9999)})
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    run = asyncio.run

    levels = run(asset_service.get_item_levels(db, [1, 2, 3, 4], "eu", http))
    assert levels == {1: 61, 2: 44}
    stored = dict(db.conn.execute("SELECT item_id, level FROM item_levels").fetchall())
    assert stored == {1: 61, 2: 44, 3: 0}          # 3 cached as unknown, 4 (503) not cached

    hits.clear()
    assert run(asset_service.get_item_levels(db, [1, 2, 3, 4], "eu", http)) == {1: 61, 2: 44}
    assert {item for _, item in hits} == {"4"}     # only the transient failure is retried


def test_cosmetic_slots_do_not_cost_item_level_lookups(db, monkeypatch):
    import asyncio
    import time

    from app import asset_service

    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path.rsplit("/", 1)[1])
        return httpx.Response(200, json={"level": 60})

    monkeypatch.setattr(bnet_service, "_token_cache", {"eu": ("tok", time.time() + 9999)})
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    items = [
        {"item": {"id": n}, "slot": {"type": slot, "name": slot}, "quality": {"type": "EPIC"}, "name": slot,
         **({"weapon": {"dps": {"value": 53.0}, "attack_speed": {"value": 3300},
                         "damage": {"display_string": "140 - 210 Damage"}}} if slot == "MAIN_HAND" else {})}
        for n, slot in [(1, "HEAD"), (2, "SHIRT"), (3, "TABARD"), (4, "AMMO"), (5, "MAIN_HAND")]
    ]
    out = asyncio.run(asset_service.enrich_equipment_with_icons(db, items, "eu", http))
    assert sorted(asked) == ["1", "5"]
    assert {i["slot"]: i["itemLevel"] for i in out} == {"HEAD": 60, "SHIRT": None, "TABARD": None, "AMMO": None, "MAIN_HAND": 60}
    weapon = next(i for i in out if i["slot"] == "MAIN_HAND")
    assert (weapon["weaponDps"], weapon["weaponSpeed"], weapon["weaponDamage"]) == (53.0, 3.3, "140 - 210 Damage")


def test_item_type_labels():
    from app.asset_service import item_type_label as label

    def mk(cls, inv, sub):
        return {"item_class": {"name": cls}, "inventory_type": {"type": inv}, "item_subclass": {"name": sub}}

    assert label(mk("Weapon", "TWOHWEAPON", "Polearm")) == "Two-Hand Polearm"
    assert label(mk("Weapon", "WEAPON", "Dagger")) == "One-Hand Dagger"
    assert label(mk("Weapon", "WEAPONMAINHAND", "Mace")) == "Main Hand Mace"
    assert label(mk("Weapon", "RANGEDRIGHT", "Gun")) == "Gun"
    assert label(mk("Armor", "SHIELD", "Shield")) == "Shield"
    assert label(mk("Armor", "CHEST", "Cloth")) == "Cloth"
    assert label(mk("Armor", "HOLDABLE", "Miscellaneous")) is None
    assert label({}) is None
