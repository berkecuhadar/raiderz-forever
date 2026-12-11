import asyncio
import json
import logging
import math
import os
import time
import httpx
from app.asset_service import enrich_equipment_with_icons, resolve_media_icon
from app.bnet_service import get_access_token, get_http_client, get_region_hosts, path_segment
from app.db import ensure_schema, get_db_client, kv_get, kv_set
from app.calibration import load_calibration
from app.score_service import compute_raiderz_score, model_fingerprint, set_calibration

log = logging.getLogger(__name__)

# How long after a guild sync started (or last made progress) before another one may run.
GUILD_SYNC_COOLDOWN_SEC = int(os.getenv("GUILD_SYNC_COOLDOWN_SEC", "3600"))

_active_api_requests = 0
_last_api_activity_ts = time.monotonic()

_KV_UPSERT_SQL = """
    INSERT INTO kv_store (key, value, updated_at) VALUES (?, ?, 0)
    ON CONFLICT(key) DO UPDATE SET value = excluded.value
"""

# Appends a history point only when the score moved since the last one.
_HISTORY_SQL = """
    INSERT INTO score_history (region, slug, ts, score, level)
    SELECT ?, ?, ?, ?, ?
    WHERE COALESCE(
        (SELECT score FROM score_history WHERE region = ? AND slug = ? ORDER BY ts DESC LIMIT 1),
        -1
    ) <> ?
"""


def mark_api_request_start() -> None:
    global _active_api_requests, _last_api_activity_ts
    _active_api_requests += 1
    _last_api_activity_ts = time.monotonic()


def mark_api_request_end() -> None:
    global _active_api_requests, _last_api_activity_ts
    _active_api_requests = max(0, _active_api_requests - 1)
    _last_api_activity_ts = time.monotonic()


async def _safe_get(
    client: httpx.AsyncClient,
    url: str,
    headers: dict[str, str],
    params: dict[str, str],
    max_retries: int = 2,
) -> dict | None:
    for attempt in range(max_retries + 1):
        resp = await client.get(url, headers=headers, params=params)
        if resp.status_code == 404:
            return None
        if resp.status_code == 429 and attempt < max_retries:
            retry_after = resp.headers.get("Retry-After")
            try:
                wait_sec = (
                    max(1.0, min(10.0, float(retry_after)))
                    if retry_after
                    else 1.5 * (attempt + 1)
                )
            except ValueError:
                wait_sec = 1.5 * (attempt + 1)
            await asyncio.sleep(wait_sec)
            continue
        resp.raise_for_status()
        return resp.json()
    return None


async def get_character_row(db_client, region: str, slug: str) -> dict | None:
    res = await db_client.execute(
        "SELECT * FROM characters WHERE region = ? AND slug = ? LIMIT 1",
        [region.lower().strip(), slug.lower().strip()],
    )
    rows = res.dicts()
    return rows[0] if rows else None


def _pick_spec_name(specs_data: dict | None) -> str | None:
    talent_groups = (specs_data or {}).get("specialization_groups") or []
    active_group = next((g for g in talent_groups if g.get("is_active")), None) or (
        talent_groups[0] if talent_groups else None
    )
    if not active_group or not isinstance(active_group.get("specializations"), list):
        return None
    sorted_specs = sorted(
        active_group["specializations"],
        key=lambda s: s.get("spent_points") or 0,
        reverse=True,
    )
    if sorted_specs and (sorted_specs[0].get("spent_points") or 0) > 0:
        return sorted_specs[0].get("specialization_name")
    return None


_UPSERT_CHARACTER_SQL = """
    INSERT INTO characters (
        region, ruleset_id, ruleset_name, slug, first_name, last_name,
        level, faction, race_name, class_id, class_name, class_icon_url,
        spec_name, spec_icon_url, role, avatar_url, render_url,
        guild_id, guild_name, guild_slug, raiderz_score,
        equipment_json, statistics_json, updated_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(region, slug) DO UPDATE SET
        ruleset_id = excluded.ruleset_id,
        ruleset_name = excluded.ruleset_name,
        first_name = excluded.first_name,
        last_name = excluded.last_name,
        level = excluded.level,
        faction = excluded.faction,
        race_name = excluded.race_name,
        class_id = excluded.class_id,
        class_name = excluded.class_name,
        class_icon_url = excluded.class_icon_url,
        spec_name = excluded.spec_name,
        role = excluded.role,
        avatar_url = excluded.avatar_url,
        render_url = excluded.render_url,
        guild_id = excluded.guild_id,
        guild_name = excluded.guild_name,
        guild_slug = excluded.guild_slug,
        raiderz_score = excluded.raiderz_score,
        equipment_json = excluded.equipment_json,
        statistics_json = excluded.statistics_json,
        updated_at = excluded.updated_at
"""


async def sync_single_character(db_client, region: str, slug: str) -> dict | None:
    """Fetch a character from Blizzard and upsert it. Returns None if it does not exist."""
    await ensure_schema(db_client)
    reg = region.lower().strip()
    clean_slug = slug.lower().strip()

    token = await get_access_token(reg)
    _, api_base = get_region_hosts(reg)

    headers = {"Authorization": f"Bearer {token}"}
    params = {"namespace": f"profile-forever-{reg}", "locale": "en_US"}
    base_url = f"{api_base}/profile/wow/character/{path_segment(clean_slug)}"
    client = get_http_client()

    profile = await _safe_get(client, base_url, headers, params)
    if profile is None:
        return None

    equipment_data, stats_data, media_data, specs_data = await asyncio.gather(
        _safe_get(client, f"{base_url}/equipment", headers, params),
        _safe_get(client, f"{base_url}/statistics", headers, params),
        _safe_get(client, f"{base_url}/character-media", headers, params),
        _safe_get(client, f"{base_url}/specializations", headers, params),
    )

    class_obj = profile.get("character_class") or {}
    class_id = int(class_obj.get("id") or 0)
    class_name = str(class_obj.get("name") or "Unknown")

    class_icon_coro = (
        resolve_media_icon(
            db_client,
            f"class:{class_id}",
            f"{api_base}/data/wow/media/playable-class/{class_id}",
            reg,
            f"static-forever-{reg}",
            http_client=client,
        )
        if class_id
        else asyncio.sleep(0, result=None)
    )
    class_icon_url, enriched_items = await asyncio.gather(
        class_icon_coro,
        enrich_equipment_with_icons(
            db_client,
            (equipment_data or {}).get("equipped_items") or [],
            reg,
            http_client=client,
        ),
    )

    spec_name = _pick_spec_name(specs_data)
    assets = (media_data or {}).get("assets") or []
    avatar_url = next((a.get("value") for a in assets if a.get("key") == "avatar"), None)
    render_url = next((a.get("value") for a in assets if a.get("key") == "main-raw"), None)

    level = int(profile.get("level") or 1)
    computed_role, final_score = compute_raiderz_score(
        class_name=class_name,
        spec_name=spec_name,
        level=level,
        statistics=stats_data or {},
        equipment=enriched_items,
    )

    ruleset_obj = profile.get("ruleset") or {}
    guild_obj = profile.get("guild") or {}
    guild_slug = guild_obj.get("slug")
    now_ms = int(time.time() * 1000)

    args = [
        reg,
        ruleset_obj.get("id"),
        ruleset_obj.get("name"),
        clean_slug,
        str(profile.get("name") or ""),
        str(profile.get("surname") or ""),
        level,
        str((profile.get("faction") or {}).get("name") or ""),
        str((profile.get("race") or {}).get("name") or ""),
        class_id,
        class_name,
        class_icon_url,
        spec_name,
        None,
        computed_role,
        avatar_url,
        render_url,
        guild_obj.get("id"),
        guild_obj.get("name"),
        str(guild_slug).lower() if guild_slug else None,
        final_score,
        json.dumps(enriched_items, ensure_ascii=False),
        json.dumps(stats_data or {}, ensure_ascii=False),
        now_ms,
    ]

    results = await db_client.execute_many(
        [
            (_UPSERT_CHARACTER_SQL, args),
            (_HISTORY_SQL, [reg, clean_slug, now_ms, final_score, level, reg, clean_slug, final_score]),
            ("SELECT * FROM characters WHERE region = ? AND slug = ? LIMIT 1", [reg, clean_slug]),
        ]
    )
    rows = results[-1].dicts()
    return rows[0] if rows else None


async def sync_guild_batch(
    region: str,
    guild_slug: str,
    offset: int | None = None,
    limit: int = 12,
    db_client=None,
) -> dict:
    client_db = db_client or get_db_client()
    await ensure_schema(client_db)
    reg = region.lower().strip()
    clean_guild = guild_slug.strip().lower()
    cursor_key = f"guild_cursor:{reg}:{clean_guild}"

    if offset is None:
        cur_val = (
            await client_db.execute("SELECT value FROM kv_store WHERE key = ?", [cursor_key])
        ).scalar()
        offset = int(cur_val) if cur_val is not None and str(cur_val).isdigit() else 0

    token = await get_access_token(reg)
    _, api_base = get_region_hosts(reg)

    roster = await _safe_get(
        get_http_client(),
        f"{api_base}/data/wow/guild/{path_segment(clean_guild)}/roster",
        {"Authorization": f"Bearer {token}"},
        {"namespace": f"profile-forever-{reg}", "locale": "en_US"},
    )

    members = (roster or {}).get("members") or []
    eligible = [m for m in members if ((m.get("character") or {}).get("level") or 0) >= 10]

    if not eligible:
        await client_db.execute(_KV_UPSERT_SQL, [cursor_key, "0"])
        return {"totalEligible": 0, "processedInBatch": 0, "synced": 0, "nextOffset": None}

    if offset >= len(eligible):
        offset = 0

    batch = eligible[offset : offset + limit]
    synced = 0
    for member in batch:
        member_slug = (member.get("character") or {}).get("slug")
        if not member_slug:
            continue
        try:
            if await sync_single_character(client_db, reg, member_slug):
                synced += 1
            await asyncio.sleep(0.2)
        except Exception as exc:
            log.warning(
                "guild-sync failed slug=%s offset=%s: %s: %s",
                member_slug, offset, type(exc).__name__, exc,
            )

    next_offset = (offset + limit) if (offset + limit) < len(eligible) else 0
    await client_db.execute(_KV_UPSERT_SQL, [cursor_key, str(next_offset)])

    return {
        "totalEligible": len(eligible),
        "processedInBatch": len(batch),
        "synced": synced,
        "nextOffset": next_offset,
    }


def compute_dynamic_batch_pause(
    roster_size: int,
    max_roster: int = 1000,
    idle_threshold_sec: float = 2.0,
) -> float:
    clamped = max(0, min(roster_size, max_roster))
    ratio = clamped / max_roster if max_roster > 0 else 0.0
    idle_elapsed = time.monotonic() - _last_api_activity_ts
    is_idle = _active_api_requests == 0 and idle_elapsed >= idle_threshold_sec

    if is_idle:
        return round(0.75 + 1.0 * ratio, 2)
    return round(2.2 + 1.8 * ratio, 2)


async def _try_acquire_guild_lock(client_db, lock_key: str, now_ts: int) -> bool:
    """Atomically take the guild lock if it is free or older than the cooldown."""
    res = await client_db.execute(
        """
        INSERT INTO kv_store (key, value, updated_at) VALUES (?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
        WHERE CAST(kv_store.value AS INTEGER) <= ?
        """,
        [lock_key, str(now_ts), now_ts, now_ts - GUILD_SYNC_COOLDOWN_SEC],
    )
    return res.affected_row_count > 0


async def sync_full_guild_auto(
    region: str,
    guild_slug: str,
    batch_limit: int = 12,
    max_roster: int = 1000,
) -> dict:
    reg = region.lower().strip()
    clean_guild = guild_slug.strip().lower()
    lock_key = f"guild_sync_lock:{reg}:{clean_guild}"

    try:
        client_db = get_db_client()
        await ensure_schema(client_db)

        # The lock row is kept after the run: its timestamp doubles as the
        # "last synced" marker, so the guild is not re-synced on every profile view.
        if not await _try_acquire_guild_lock(client_db, lock_key, int(time.time())):
            return {"status": "skipped_recently_synced", "guild": clean_guild}

        total_synced = 0
        batches_run = 0
        known_roster_size = 0
        max_batches = max(1, math.ceil(max_roster / max(1, batch_limit))) + 2

        while batches_run < max_batches:
            await client_db.execute(_KV_UPSERT_SQL, [lock_key, str(int(time.time()))])

            res = await sync_guild_batch(
                region=reg,
                guild_slug=clean_guild,
                offset=None,
                limit=batch_limit,
                db_client=client_db,
            )
            batches_run += 1
            total_synced += res.get("synced", 0)

            total_eligible = res.get("totalEligible", 0)
            if isinstance(total_eligible, int) and total_eligible > 0:
                known_roster_size = total_eligible

            next_offset = res.get("nextOffset")
            if total_eligible == 0 or not next_offset:
                break

            await asyncio.sleep(
                compute_dynamic_batch_pause(roster_size=known_roster_size, max_roster=max_roster)
            )

        log.info(
            "guild-sync done guild=%s/%s roster=%s synced=%s",
            reg, clean_guild, known_roster_size, total_synced,
        )
        return {
            "status": "completed",
            "guild": clean_guild,
            "rosterSize": known_roster_size,
            "batchesRun": batches_run,
            "totalSynced": total_synced,
        }
    except Exception:
        # Runs as a background task: log instead of failing silently.
        log.exception("guild-sync crashed guild=%s/%s", reg, clean_guild)
        return {"status": "failed", "guild": clean_guild}


async def rescore_all(db_client=None, page_size: int = 100) -> int:
    """Recompute every stored score from the stored gear and stats (no Blizzard calls)."""
    client_db = db_client or get_db_client()
    await ensure_schema(client_db)
    changed = 0
    last_id = 0
    while True:
        page = await client_db.execute(
            """
            SELECT id, region, slug, class_name, spec_name, level, raiderz_score,
                   equipment_json, statistics_json
            FROM characters WHERE id > ? ORDER BY id LIMIT ?
            """,
            [last_id, page_size],
        )
        rows = page.dicts()
        if not rows:
            break
        last_id = rows[-1]["id"]

        updates: list[tuple[str, list]] = []
        for row in rows:
            try:
                role, score = compute_raiderz_score(
                    class_name=row["class_name"],
                    spec_name=row["spec_name"],
                    level=int(row["level"] or 1),
                    statistics=json.loads(row["statistics_json"] or "{}"),
                    equipment=json.loads(row["equipment_json"] or "[]"),
                )
            except Exception:
                log.exception("rescore failed for %s/%s", row["region"], row["slug"])
                continue
            if score != row["raiderz_score"]:
                changed += 1
            updates.append(
                ("UPDATE characters SET raiderz_score = ?, role = ? WHERE id = ?", [score, role, row["id"]])
            )
        if updates:
            await client_db.execute_many(updates)
        await asyncio.sleep(0)
    log.info("rescore finished, %s scores changed", changed)
    return changed


async def load_active_calibration() -> None:
    """Install the stored calibration (if any) before scores are computed."""
    try:
        client_db = get_db_client()
        await ensure_schema(client_db)
        set_calibration(await load_calibration(client_db))
    except Exception:
        log.exception("could not load calibration; using table targets")


async def rescore_if_model_changed() -> None:
    """Run once at startup: re-score all rows when the score table or model changed."""
    try:
        client_db = get_db_client()
        await ensure_schema(client_db)
        fingerprint = model_fingerprint()
        if await kv_get(client_db, "score_model") == fingerprint:
            return
        log.info("score model changed, re-scoring stored characters")
        await rescore_all(client_db)
        await kv_set(client_db, "score_model", fingerprint)
    except Exception:
        log.exception("startup rescore failed")
