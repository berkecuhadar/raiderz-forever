"""Learn score targets from the characters we have stored.

Why: the table ships estimated targets. Once real characters are in the database the
targets should come from them, otherwise "1000" means whatever the estimates implied.

Three steps, each shrunk towards the prior so a small or odd population (say, one
guild) cannot swing the scale:

1. Stat targets      p90 of each stat among level >= 60 characters for whom that stat
                     is in the spec priority, blended with the table value.
2. Item level target p90 of the average item level, blended the same way.
3. Role scales       with 1 and 2 applied, the p90 raw score of each role (Tank, Healer,
                     Melee DPS, Ranged DPS) is mapped to the reference score, so that
                     roles are comparable on one leaderboard.

blend(observed, prior) = (n * observed + K * prior) / (n + K)
"""

import json
import math
import time
from collections import defaultdict
from typing import Any

from app import score_service as ss
from app.db import kv_get, kv_set

KV_KEY = "calibration"
PERCENTILE = 90.0
PRIOR_STRENGTH = 30  # K: how many characters it takes to trust data as much as the prior
MIN_SAMPLES = 10


def percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    rank = (len(ordered) - 1) * pct / 100.0
    lo, hi = math.floor(rank), math.ceil(rank)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (rank - lo)


def blend(observed: float, n: int, prior: float, k: int = PRIOR_STRENGTH) -> float:
    return (n * observed + k * prior) / (n + k)


def _parse(row: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    return json.loads(row["statistics_json"] or "{}"), json.loads(row["equipment_json"] or "[]")


def compute_calibration(
    rows: list[dict[str, Any]],
    min_level: int = 60,
    pct: float = PERCENTILE,
    k: int = PRIOR_STRENGTH,
    min_samples: int = MIN_SAMPLES,
) -> dict[str, Any]:
    """Pure function of the stored rows; does not touch the active calibration."""
    table = ss.load_forever_table()
    prior_targets: dict[str, float] = table.get("targets") or {}
    prior_ilvl = float((table.get("gear") or {}).get("target_ilvl", 70))

    previous = ss.get_calibration()
    ss.set_calibration({})  # measure against the raw table, not against an older calibration
    try:
        eligible = [r for r in rows if int(r["level"] or 0) >= min_level]

        samples: dict[str, list[float]] = defaultdict(list)
        ilvls: list[float] = []
        for row in eligible:
            stats, equipment = _parse(row)
            res = ss.compute_breakdown(row["class_name"], row["spec_name"], int(row["level"]), stats, equipment)
            for stat in res["stats"]:
                if stat["value"] is not None and stat["value"] > 0:
                    samples[stat.get("targetKey", stat["id"])].append(stat["value"])
            if res["gear"]["avgIlvl"] and not res["gear"]["estimated"]:
                ilvls.append(res["gear"]["avgIlvl"])

        targets: dict[str, float] = {}
        report: dict[str, Any] = {}
        for stat_id, values in sorted(samples.items()):
            # "weapon_dps.two_hand" falls back to the plain "weapon_dps" prior.
            prior = float(prior_targets.get(stat_id, prior_targets.get(stat_id.split(".")[0], 0.0)))
            if len(values) < min_samples or prior <= 0:
                report[stat_id] = {"n": len(values), "prior": prior, "target": prior, "used": "prior"}
                continue
            observed = percentile(values, pct)
            targets[stat_id] = round(blend(observed, len(values), prior, k), 1)
            report[stat_id] = {"n": len(values), "observed": round(observed, 1), "prior": prior,
                               "target": targets[stat_id], "used": "blend"}

        target_ilvl = prior_ilvl
        if len(ilvls) >= min_samples:
            target_ilvl = round(blend(percentile(ilvls, pct), len(ilvls), prior_ilvl, k), 1)

        # Step 3: with the new targets in place, align the roles.
        candidate = {"targets": targets, "target_ilvl": target_ilvl}
        ss.set_calibration(candidate)
        by_role: dict[str, list[float]] = defaultdict(list)
        reference = float((table.get("model") or {}).get("reference_score", 1000.0))
        for row in eligible:
            stats, equipment = _parse(row)
            res = ss.compute_breakdown(row["class_name"], row["spec_name"], int(row["level"]), stats, equipment)
            if res["score"] > 0:
                by_role[res["role"]].append(res["score"])

        role_scales: dict[str, float] = {}
        roles: dict[str, Any] = {}
        for role, scores in sorted(by_role.items()):
            if len(scores) < min_samples:
                roles[role] = {"n": len(scores), "scale": 1.0, "used": "prior"}
                continue
            p = percentile(scores, pct)
            role_scales[role] = round(blend(reference / p, len(scores), 1.0, k), 4)
            roles[role] = {"n": len(scores), "p": round(p, 1), "scale": role_scales[role], "used": "blend"}
    finally:
        ss.set_calibration(previous)

    return {
        "targets": targets,
        "target_ilvl": target_ilvl,
        "role_scales": role_scales,
        "meta": {
            "characters": len(eligible),
            "percentile": pct,
            "priorStrength": k,
            "createdAt": int(time.time()),
            "stats": report,
            "roles": roles,
        },
    }


async def load_rows(db, min_level: int = 60) -> list[dict[str, Any]]:
    res = await db.execute(
        """
        SELECT class_name, spec_name, level, equipment_json, statistics_json
        FROM characters WHERE level >= ?
        """,
        [min_level],
    )
    return res.dicts()


async def save_calibration(db, calibration: dict[str, Any]) -> None:
    await kv_set(db, KV_KEY, json.dumps(calibration, ensure_ascii=False), int(time.time()))


async def load_calibration(db) -> dict[str, Any]:
    raw = await kv_get(db, KV_KEY)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}
