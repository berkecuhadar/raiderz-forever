import asyncio
import logging
import httpx
from app.bnet_service import (
    get_access_token,
    get_http_client,
    get_region_hosts,
    is_trusted_api_url,
)

log = logging.getLogger(__name__)

_UPSERT_ICON_SQL = """
    INSERT INTO asset_icons (cache_key, url) VALUES (?, ?)
    ON CONFLICT(cache_key) DO UPDATE SET url = excluded.url
"""


async def get_cached_icons(db_client, cache_keys: list[str]) -> dict[str, str]:
    keys = sorted({k for k in cache_keys if k})
    if not keys:
        return {}
    placeholders = ",".join("?" for _ in keys)
    res = await db_client.execute(
        f"SELECT cache_key, url FROM asset_icons WHERE cache_key IN ({placeholders})",
        keys,
    )
    return {str(k): str(v) for k, v in res.rows if v}


# Cosmetic slots (and ammo) never enter the score, so their levels are not fetched.
UNSCORED_SLOTS = frozenset({"SHIRT", "TABARD", "AMMO"})

# Bump when the stored item shape changes; rows below it are re-synced when viewed.
ITEM_SCHEMA = 3
_ITEM_LEVEL_CONCURRENCY = 6


# Forever-only items live in the forever namespace; everything inherited from the
# classic game is only in the classic-era one. Verified against the live API.
_ITEM_NAMESPACES = ("static-forever-{region}", "static-classic1x-{region}")


async def get_item_levels(
    db_client,
    item_ids: list[int],
    region: str,
    http_client: httpx.AsyncClient | None = None,
) -> dict[int, int]:
    """Item level per item id.

    The character equipment endpoint does not report it, so it comes from the static
    item endpoint (`/data/wow/item/{id}`) and is cached in `item_levels` for good.
    An item that every namespace answers 404 for is cached as level 0 ("unknown") so
    it is not asked for again; transient errors are never cached.
    """
    ids = sorted({int(i) for i in item_ids if i})
    if not ids:
        return {}
    placeholders = ",".join("?" for _ in ids)
    cached_rows = await db_client.execute(
        f"SELECT item_id, level FROM item_levels WHERE item_id IN ({placeholders})", ids
    )
    cached = {int(i): int(lvl) for i, lvl in cached_rows.rows}
    levels = {i: lvl for i, lvl in cached.items() if lvl > 0}

    missing = [i for i in ids if i not in cached]
    if not missing:
        return levels

    reg = region.lower().strip()
    _, api_base = get_region_hosts(reg)
    client = http_client or get_http_client()
    semaphore = asyncio.Semaphore(_ITEM_LEVEL_CONCURRENCY)

    async def fetch(item_id: int) -> tuple[int, int, bool]:
        """(id, level, definitely_unknown). level 0 = not found."""
        async with semaphore:
            try:
                token = await get_access_token(reg)
                for template in _ITEM_NAMESPACES:
                    r = await client.get(
                        f"{api_base}/data/wow/item/{item_id}",
                        headers={"Authorization": f"Bearer {token}"},
                        params={"namespace": template.format(region=reg), "locale": "en_US"},
                        timeout=10.0,
                    )
                    if r.status_code == 404:
                        continue
                    r.raise_for_status()
                    level = r.json().get("level")
                    if isinstance(level, (int, float)) and level > 0:
                        return item_id, int(level), False
                return item_id, 0, True
            except Exception as exc:
                log.info("Item level lookup failed for %s: %s", item_id, type(exc).__name__)
                return item_id, 0, False

    results = await asyncio.gather(*(fetch(i) for i in missing))
    to_store = [(i, lvl) for i, lvl, final in results if lvl > 0 or final]
    if to_store:
        await db_client.execute_many(
            [("INSERT OR REPLACE INTO item_levels (item_id, level) VALUES (?, ?)", [i, lvl]) for i, lvl in to_store]
        )
    levels.update({i: lvl for i, lvl in to_store if lvl > 0})
    return levels


async def _fetch_icon_url(
    media_href: str,
    region: str,
    namespace: str,
    http_client: httpx.AsyncClient | None,
) -> str | None:
    if not is_trusted_api_url(media_href):
        log.warning("Skipping untrusted media href: %s", media_href)
        return None

    token = await get_access_token(region)
    client = http_client or get_http_client()
    r = await client.get(
        media_href,
        headers={"Authorization": f"Bearer {token}"},
        params={"namespace": namespace, "locale": "en_US"},
        timeout=10.0,
    )
    r.raise_for_status()
    assets = r.json().get("assets") or []
    icon_asset = next((a for a in assets if a.get("key") == "icon"), None) or (
        assets[0] if assets else None
    )
    return icon_asset.get("value") if isinstance(icon_asset, dict) else None


async def resolve_media_icon(
    db_client,
    cache_key: str,
    media_href: str,
    region: str,
    namespace: str,
    http_client: httpx.AsyncClient | None = None,
    cached: dict[str, str] | None = None,
) -> str | None:
    if cached is None:
        cached = await get_cached_icons(db_client, [cache_key])
    if cache_key in cached:
        return cached[cache_key]

    try:
        icon_url = await _fetch_icon_url(media_href, region, namespace, http_client)
        if icon_url:
            await db_client.execute(_UPSERT_ICON_SQL, [cache_key, icon_url])
        return icon_url
    except Exception as exc:
        log.info("Icon lookup failed for %s: %s", cache_key, type(exc).__name__)
        return None


_HAND_LABELS = {
    "TWOHWEAPON": "Two-Hand",
    "WEAPON": "One-Hand",
    "WEAPONMAINHAND": "Main Hand",
    "WEAPONOFFHAND": "Off Hand",
}


def item_type_label(item: dict) -> str | None:
    """Tooltip type line: "Two-Hand Polearm", "Shield", "Cloth"... None when uninformative."""
    inventory = (item.get("inventory_type") or {}).get("type")
    subclass = (item.get("item_subclass") or {}).get("name")
    if (item.get("item_class") or {}).get("name") == "Weapon":
        return " ".join(p for p in (_HAND_LABELS.get(inventory), subclass) if p) or None
    return subclass if subclass and subclass != "Miscellaneous" else None


async def enrich_equipment_with_icons(
    db_client,
    equipped_items: list[dict] | None,
    region: str,
    http_client: httpx.AsyncClient | None = None,
) -> list[dict]:
    if not isinstance(equipped_items, list):
        return []

    reg = region.lower().strip()
    namespace = f"static-forever-{reg}"

    # One round trip for every item already in the cache; only misses hit Blizzard.
    item_ids = [(it.get("item") or {}).get("id") for it in equipped_items]
    scored_ids = [
        (it.get("item") or {}).get("id")
        for it in equipped_items
        if (it.get("slot") or {}).get("type") not in UNSCORED_SLOTS
    ]
    cached, item_levels = await asyncio.gather(
        get_cached_icons(db_client, [f"item:{i}" for i in item_ids]),
        get_item_levels(db_client, [i for i in scored_ids if i], reg, http_client),
    )

    async def _process_item(item: dict) -> dict:
        item_obj = item.get("item") or {}
        media_obj = (item.get("media") or {}).get("key") or {}
        item_id = item_obj.get("id")
        media_href = media_obj.get("href")

        icon_url = None
        if item_id and media_href:
            icon_url = await resolve_media_icon(
                db_client,
                f"item:{item_id}",
                media_href,
                reg,
                namespace,
                http_client=http_client,
                cached=cached,
            )

        slot_obj = item.get("slot") or {}
        quality_obj = item.get("quality") or {}
        level_obj = item.get("level")  # not sent by the equipment endpoint, kept as a fallback
        inline_level = level_obj.get("value") if isinstance(level_obj, dict) else level_obj
        item_level = item_levels.get(int(item_id)) if item_id else None
        if item_level is None:
            item_level = inline_level
        weapon = item.get("weapon") or {}
        weapon_dps = (weapon.get("dps") or {}).get("value")
        weapon_speed_ms = (weapon.get("attack_speed") or {}).get("value")
        weapon_damage = (weapon.get("damage") or {}).get("display_string")

        return {
            "schema": ITEM_SCHEMA,
            "inventoryType": (item.get("inventory_type") or {}).get("type"),
            "itemType": item_type_label(item),
            "itemLevel": item_level if isinstance(item_level, (int, float)) else None,
            "weaponDps": weapon_dps if isinstance(weapon_dps, (int, float)) else None,
            "weaponSpeed": round(weapon_speed_ms / 1000, 2) if isinstance(weapon_speed_ms, (int, float)) else None,
            "weaponDamage": weapon_damage if isinstance(weapon_damage, str) else None,
            "slot": slot_obj.get("type"),
            "slotName": slot_obj.get("name"),
            "itemId": item_id,
            "name": item.get("name"),
            "quality": quality_obj.get("type"),
            "iconUrl": icon_url,
            "stats": item.get("stats") or [],
            "enchantments": item.get("enchantments") or [],
        }

    return list(await asyncio.gather(*[_process_item(it) for it in equipped_items]))
