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
    assert "itemLevel" not in char["equipment"][0]
    assert char["equipment"][3]["weaponDps"] == 48.5
    assert char["equipment"][0]["iconUrl"] == "http://icon"

    # "Feral Combat" is not a key in the table; it must resolve by stats, not fall to Balance.
    assert bd["specMatched"] and bd["specKey"] == "Feral_DPS" and char["role"] == "Melee DPS"
    assert bd["score"] == char["raiderz_score"] > 0
    assert sum(s["points"] for s in bd["stats"]) == pytest.approx(bd["score"], abs=1.0)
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


def test_weapon_fields_and_no_item_level_lookups(db, monkeypatch):
    import asyncio
    import time

    from app import asset_service

    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        return httpx.Response(404)

    monkeypatch.setattr(bnet_service, "_token_cache", {"eu": ("tok", time.time() + 9999)})
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    items = [{
        "item": {"id": 5}, "slot": {"type": "MAIN_HAND", "name": "Main Hand"}, "quality": {"type": "EPIC"},
        "name": "Blade", "weapon": {"dps": {"value": 53.0}, "attack_speed": {"value": 3300},
                                    "damage": {"display_string": "140 - 210 Damage"}},
    }]
    out = asyncio.run(asset_service.enrich_equipment_with_icons(db, items, "eu", http))
    assert not any("/data/wow/item/" in p for p in asked)
    assert "itemLevel" not in out[0]
    assert (out[0]["weaponDps"], out[0]["weaponSpeed"], out[0]["weaponDamage"]) == (53.0, 3.3, "140 - 210 Damage")


def test_health_accepts_head_for_uptime_monitors(client):
    assert client.get("/api/forever/health").status_code == 200
    assert client.head("/api/forever/health").status_code == 200
