import json
import logging
import os
import secrets
import time
from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Query
from app.db import ensure_schema, get_db_client
from app import score_service
from app.asset_service import ITEM_SCHEMA
from app.calibration import compute_calibration, load_rows, save_calibration
from app.score_service import compute_breakdown, get_active_patch
from app.sync_service import (
    get_character_row,
    rescore_all,
    sync_full_guild_auto,
    sync_guild_batch,
    sync_single_character,
)
from app.validation import (
    clean_name,
    clean_region,
    clean_slug,
    clean_text_filter,
    require_slug,
)

log = logging.getLogger(__name__)
router = APIRouter()

# A forced refresh costs ~5+ Blizzard calls; ignore it if the row is fresher than this.
FORCE_REFRESH_MIN_SEC = int(os.getenv("FORCE_REFRESH_MIN_SEC", "120"))

# Ranking order: score, then level, then most recently updated.
_RANK_AHEAD_SQL = """
    raiderz_score > me.s
    OR (raiderz_score = me.s AND level > me.l)
    OR (raiderz_score = me.s AND level = me.l AND updated_at > me.u)
"""
_ME_SQL = "SELECT raiderz_score AS s, level AS l, updated_at AS u FROM characters WHERE region = ? AND slug = ?"


def _rank_statement(where_sql: str, params: list, region: str, slug: str) -> tuple[str, list]:
    """Rank of one character within a filtered set; returns no row if it is not stored."""
    sql = f"""
        SELECT (
            SELECT COUNT(*) FROM characters
            WHERE {where_sql} AND ({_RANK_AHEAD_SQL})
        ) + 1
        FROM ({_ME_SQL}) AS me
    """
    return sql, [*params, region, slug]


def _int_or_zero(result) -> int:
    val = result.scalar(0)
    return int(val) if val is not None else 0


async def compute_rank_summary(
    db_client,
    region: str,
    slug: str,
    guild_slug: str | None = None,
    ruleset: str | None = None,
    class_id: int | None = None,
    spec_name: str | None = None,
    score: float | None = None,
) -> dict:
    """Global / guild rank, plus where the character stands among its own spec."""
    base_where = "region = ?"
    base_params: list = [region]
    if ruleset:
        base_where += " AND LOWER(ruleset_name) = ?"
        base_params.append(ruleset)

    statements: list[tuple[str, list]] = [
        (f"SELECT COUNT(*) FROM characters WHERE {base_where}", base_params),
        _rank_statement(base_where, base_params, region, slug),
    ]
    guild_where = f"{base_where} AND guild_slug = ?"
    guild_params = [*base_params, guild_slug]
    if guild_slug:
        statements.append((f"SELECT COUNT(*) FROM characters WHERE {guild_where}", guild_params))
        statements.append(_rank_statement(guild_where, guild_params, region, slug))

    spec_idx = None
    if class_id is not None and spec_name and score is not None:
        spec_idx = len(statements)
        statements.append(
            (
                f"""
                SELECT COUNT(*), COALESCE(SUM(CASE WHEN raiderz_score < ? THEN 1 ELSE 0 END), 0)
                FROM characters
                WHERE {base_where} AND class_id = ? AND LOWER(spec_name) = ?
                """,
                [score, *base_params, int(class_id), spec_name.strip().lower()],
            )
        )

    results = await db_client.execute_many(statements)
    summary: dict = {
        "global": {"rank": _int_or_zero(results[1]), "total": _int_or_zero(results[0])},
        "guild": None,
        "spec": None,
    }
    if guild_slug:
        summary["guild"] = {"rank": _int_or_zero(results[3]), "total": _int_or_zero(results[2])}
    if spec_idx is not None and results[spec_idx].rows:
        total, below = (int(x or 0) for x in results[spec_idx].rows[0])
        summary["spec"] = {
            "total": total,
            # Share of the *other* characters of this spec that score lower.
            "percentile": round(100 * below / (total - 1), 1) if total > 1 else None,
        }
    return summary

async def get_leaderboard_data(
    db_client,
    region: str,
    guild_slug: str | None = None,
    role: str | None = None,
    class_id: int | None = None,
    spec_name: str | None = None,
    character_slug: str | None = None,
    ruleset: str | None = None,
) -> dict:
    await ensure_schema(db_client)
    where_clauses = ["region = ?"]
    params: list = [region]

    if guild_slug:
        where_clauses.append("guild_slug = ?")
        params.append(guild_slug)
    if role:
        where_clauses.append("LOWER(role) = ?")
        params.append(role)
    if class_id is not None:
        where_clauses.append("class_id = ?")
        params.append(int(class_id))
    if spec_name:
        where_clauses.append("LOWER(spec_name) = ?")
        params.append(spec_name)
    if ruleset:
        where_clauses.append("LOWER(ruleset_name) = ?")
        params.append(ruleset)

    where_sql = " AND ".join(where_clauses)
    display_limit = 20 if guild_slug else 100

    statements: list[tuple[str, list]] = [
        (
            f"""
            SELECT
                id, slug, first_name, last_name, level, faction, race_name,
                class_id, class_name, class_icon_url, spec_name, role,
                avatar_url, guild_name, guild_slug, raiderz_score
            FROM characters
            WHERE {where_sql}
            ORDER BY raiderz_score DESC, level DESC, updated_at DESC
            LIMIT ?
            """,
            [*params, display_limit],
        ),
        (f"SELECT COUNT(*) FROM characters WHERE {where_sql}", params),
    ]
    if character_slug:
        statements.append(_rank_statement(where_sql, params, region, character_slug))

    results = await db_client.execute_many(statements)
    return {
        "players": results[0].dicts(),
        "rank": _int_or_zero(results[2]) if character_slug else 0,
        "total": _int_or_zero(results[1]),
    }


def _require_admin(token: str | None) -> None:
    expected = os.getenv("ADMIN_TOKEN", "").strip()
    if not expected:
        raise HTTPException(status_code=403, detail="Admin endpoints are disabled")
    if not token or not secrets.compare_digest(token, expected):
        raise HTTPException(status_code=401, detail="Invalid admin token")


def _lacks_item_levels(row: dict) -> bool:
    """True for rows stored before item levels were fetched (older item schema)."""
    try:
        items = json.loads(row.get("equipment_json") or "[]")
    except ValueError:
        return False
    return any(isinstance(it, dict) and int(it.get("schema") or 1) < ITEM_SCHEMA for it in items)


@router.get("/api/forever/health")
async def health_check():
    return {"status": "ok"}


@router.get("/api/forever/meta")
async def meta_endpoint():
    return {"patch": get_active_patch()}


@router.get("/api/forever/character")
async def get_character_endpoint(
    background_tasks: BackgroundTasks,
    region: str = Query(..., max_length=4),
    first_name: str = Query(..., alias="firstName", max_length=24),
    last_name: str = Query(..., alias="lastName", max_length=24),
    ruleset: str = Query(default="normal", max_length=16),
    force_refresh: bool = Query(default=False, alias="forceRefresh"),
):
    reg = clean_region(region)
    slug = f"{clean_name(first_name, 'firstName')}-{clean_name(last_name, 'lastName')}"

    try:
        db_client = get_db_client()
        await ensure_schema(db_client)
        row = await get_character_row(db_client, reg, slug)

        is_fresh = bool(
            row and (time.time() * 1000 - int(row.get("updated_at") or 0)) < FORCE_REFRESH_MIN_SEC * 1000
        )
        # Rows stored before item levels were captured are upgraded the next time
        # someone looks at them, so nobody has to press Refresh to get exact gear.
        needs_upgrade = bool(row and not is_fresh and _lacks_item_levels(row))
        if not row or ((force_refresh or needs_upgrade) and not is_fresh):
            try:
                # If Blizzard no longer has it, keep serving the stored copy.
                row = await sync_single_character(db_client, reg, slug) or row
            except Exception:
                if row is None:
                    raise
                log.warning("refresh failed for %s/%s, serving stored copy", reg, slug, exc_info=True)

        if not row:
            raise HTTPException(status_code=404, detail="Character not found")

        guild_slug = (str(row.get("guild_slug") or "").strip().lower()) or None
        if guild_slug:
            background_tasks.add_task(sync_full_guild_auto, region=reg, guild_slug=guild_slug)

        character_payload = {
            **row,
            "equipment": json.loads(row.get("equipment_json") or "[]"),
            "statistics": json.loads(row.get("statistics_json") or "{}"),
        }
        character_payload.pop("equipment_json", None)
        character_payload.pop("statistics_json", None)

        ruleset_name = str(row.get("ruleset_name") or "").strip().lower() or None
        rankings = await compute_rank_summary(
            db_client,
            reg,
            slug,
            guild_slug,
            ruleset=ruleset_name,
            class_id=row.get("class_id"),
            spec_name=row.get("spec_name"),
            score=row.get("raiderz_score"),
        )
        breakdown = compute_breakdown(
            class_name=row["class_name"],
            spec_name=row.get("spec_name"),
            level=int(row.get("level") or 1),
            statistics=character_payload["statistics"],
            equipment=character_payload["equipment"],
        )
        return {"character": character_payload, "rankings": rankings, "breakdown": breakdown}
    except HTTPException:
        raise
    except Exception as exc:
        # Log the details; never echo internal errors (hosts, DB messages) to clients.
        log.exception("character lookup failed region=%s slug=%s", reg, slug)
        raise HTTPException(status_code=502, detail="Upstream service error, try again later") from exc


@router.get("/api/forever/leaderboard")
async def get_leaderboard_endpoint(
    region: str = Query(..., max_length=4),
    guild_slug: str | None = Query(default=None, alias="guildSlug", max_length=64),
    role: str | None = Query(default=None, max_length=48),
    class_id: int | None = Query(default=None, alias="classId", ge=0, le=100),
    spec_name: str | None = Query(default=None, alias="specName", max_length=48),
    character_slug: str | None = Query(default=None, alias="characterSlug", max_length=64),
    ruleset: str | None = Query(default=None, max_length=32),
):
    try:
        return await get_leaderboard_data(
            db_client=get_db_client(),
            region=clean_region(region),
            guild_slug=clean_slug(guild_slug, "guildSlug"),
            role=clean_text_filter(role),
            class_id=class_id,
            spec_name=clean_text_filter(spec_name),
            character_slug=clean_slug(character_slug, "characterSlug"),
            ruleset=clean_text_filter(ruleset),
        )
    except HTTPException:
        raise
    except Exception as exc:
        log.exception("leaderboard query failed")
        raise HTTPException(status_code=502, detail="Leaderboard unavailable") from exc


@router.post("/api/forever/guild/sync-batch")
async def sync_guild_batch_endpoint(
    region: str = Query(...),
    guild_slug: str = Query(..., alias="guildSlug"),
    offset: int | None = Query(default=None, ge=0),
    limit: int = Query(default=12, ge=1, le=25),
    x_admin_token: str | None = Header(default=None),
):
    _require_admin(x_admin_token)
    return await sync_guild_batch(
        region=clean_region(region),
        guild_slug=require_slug(guild_slug, "guildSlug"),
        offset=offset,
        limit=limit,
    )


@router.post("/api/forever/guild/sync-auto")
async def sync_full_guild_auto_endpoint(
    background_tasks: BackgroundTasks,
    region: str = Query(...),
    guild_slug: str = Query(..., alias="guildSlug"),
    batch_limit: int = Query(default=12, alias="batchLimit", ge=1, le=25),
    max_roster: int = Query(default=1000, alias="maxRoster", ge=1, le=1000),
    x_admin_token: str | None = Header(default=None),
):
    _require_admin(x_admin_token)
    background_tasks.add_task(
        sync_full_guild_auto,
        region=clean_region(region),
        guild_slug=require_slug(guild_slug, "guildSlug"),
        batch_limit=batch_limit,
        max_roster=max_roster,
    )
    return {"status": "scheduled"}


@router.get("/api/forever/history")
async def get_history_endpoint(
    region: str = Query(..., max_length=4),
    slug: str = Query(..., max_length=64),
    limit: int = Query(default=90, ge=1, le=365),
):
    reg = clean_region(region)
    char_slug = require_slug(slug, "slug")
    try:
        res = await get_db_client().execute(
            """
            SELECT ts, score, level FROM (
                SELECT ts, score, level FROM score_history
                WHERE region = ? AND slug = ? ORDER BY ts DESC LIMIT ?
            ) ORDER BY ts ASC
            """,
            [reg, char_slug, limit],
        )
    except Exception as exc:
        log.exception("history query failed")
        raise HTTPException(status_code=502, detail="History unavailable") from exc
    return {"points": res.dicts()}


@router.post("/api/forever/admin/rescore")
async def rescore_endpoint(
    background_tasks: BackgroundTasks,
    x_admin_token: str | None = Header(default=None),
):
    _require_admin(x_admin_token)
    background_tasks.add_task(rescore_all)
    return {"status": "scheduled"}

@router.post("/api/forever/admin/calibrate")
async def calibrate_endpoint(
    background_tasks: BackgroundTasks,
    apply: bool = Query(default=False),
    x_admin_token: str | None = Header(default=None),
):
    """Dry run by default; `apply=true` stores the calibration and re-scores everyone."""
    _require_admin(x_admin_token)
    db_client = get_db_client()
    await ensure_schema(db_client)
    calibration = compute_calibration(await load_rows(db_client))
    if apply:
        await save_calibration(db_client, calibration)
        score_service.set_calibration(calibration)
        background_tasks.add_task(rescore_all)
    return {"applied": apply, **calibration}
