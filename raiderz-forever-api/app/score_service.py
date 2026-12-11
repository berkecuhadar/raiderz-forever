"""Raiderz Score for WoW: Forever.

    score = reference * (stat_share * S + gear_share * G) * E * L * scale

S  Stat power. Weighted mean of min-saturating ratios stat/target, weights follow the
   spec's priority list (geometric decay by rank, ties share a rank).
G  Gear power. Item-level based, slot weighted, plus a small enchant coverage term.
E  Cap efficiency. Product of the real damage / survival lost to missing hit,
   expertise and defense. Going over a cap earns nothing.
L  Level factor, (level / 60) ** level_exponent.

A level-60 character at every target with every cap met scores exactly `reference`
(1000). Overflow past a target is allowed but saturates (see _soft).

compute_breakdown() returns every term so the UI can show where points come from;
the points of all stats plus gear add up to the score.
"""

import hashlib
import json
import logging
import math
import os
import re
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

MODEL_VERSION = 2
_API_ROOT = Path(__file__).resolve().parent
_DEFAULT_TABLE = _API_ROOT / "config" / "forever_table.json"

_MODEL_DEFAULTS: dict[str, float] = {
    "stat_share": 0.6,
    "gear_share": 0.4,
    "rank_decay": 0.82,
    "overflow_softness": 0.35,
    "level_exponent": 1.2,
    "defense_floor": 0.6,
    "enchant_share": 0.08,
    "reference_score": 1000.0,
}

_FALLBACK_TABLE: dict[str, Any] = {
    "active_patch": "0",
    "patches": {},
    "model": {},
    "targets": {},
    "gear": {},
    "role_profiles": {},
    "class_defaults": {},
    "classes": {},
}

_HIT_CAPS = {"melee_hit", "ranged_hit", "spell_hit"}
_table_cache: tuple[str, float, dict[str, Any]] | None = None

# Learned from the stored population (see app/calibration.py). Layered over the table:
#   targets      stat id -> target, replaces table["targets"] per stat
#   target_ilvl  replaces table["gear"]["target_ilvl"]
#   role_scales  role -> multiplier that lines every role up on the same scale
_calibration: dict[str, Any] = {}


def set_calibration(data: dict[str, Any] | None) -> None:
    global _calibration
    _calibration = dict(data or {})


def get_calibration() -> dict[str, Any]:
    return _calibration


# --------------------------------------------------------------------------- table


def _resolve_table_path() -> Path:
    env_path = (os.getenv("RAIDERZ_TABLE_FILE") or "").strip()
    if env_path:
        p = Path(env_path)
        candidates = [p] if p.is_absolute() else [_API_ROOT / p, _API_ROOT.parent / p]
        for candidate in candidates:
            if candidate.exists():
                return candidate
        log.warning("RAIDERZ_TABLE_FILE=%s not found, using the bundled table", env_path)
    return _DEFAULT_TABLE


def load_forever_table() -> dict[str, Any]:
    """Load the score table, re-reading the file only when it changes on disk."""
    global _table_cache
    path = _resolve_table_path()
    if not path.exists():
        log.error("Score table not found at %s; scoring with empty defaults", path)
        return _FALLBACK_TABLE

    mtime = path.stat().st_mtime
    if _table_cache and _table_cache[0] == str(path) and _table_cache[1] == mtime:
        return _table_cache[2]

    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Forever table must be a JSON object.")
    _table_cache = (str(path), mtime, data)
    return data


def get_active_patch(table: dict[str, Any] | None = None) -> str:
    env_patch = (os.getenv("RAIDERZ_PATCH") or "").strip()
    if env_patch:
        return env_patch
    tbl = table if table is not None else load_forever_table()
    return str(tbl.get("active_patch") or "0").strip()


def model_fingerprint() -> str:
    """Changes whenever anything that influences a stored score changes."""
    table = load_forever_table()
    blob = json.dumps(
        [MODEL_VERSION, get_active_patch(table), table, _calibration],
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:16]


# --------------------------------------------------------------------------- helpers


def _norm(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (text or "").strip().lower()).strip("_")


def _num(raw: Any) -> float | None:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    if isinstance(raw, dict):
        for key in ("effective", "value"):
            v = raw.get(key)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return float(v)
    return None


def _first(stats: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        v = _num(stats.get(key))
        if v is not None:
            return v
    return None


def _soft(ratio: float, softness: float) -> float:
    """Linear up to the target, then saturating towards 1 + softness. C1-continuous."""
    if ratio <= 0:
        return 0.0
    if ratio <= 1:
        return ratio
    return 1.0 + softness * (1.0 - math.exp(-(ratio - 1.0) / softness))


def _family(class_name: str, role: str) -> str:
    """Which family of crit / haste / attack-power statistics applies."""
    if role in ("Melee DPS", "Tank"):
        return "melee"
    if role == "Healer":
        return "spell"
    return "ranged" if (class_name or "").strip().lower() == "hunter" else "spell"


def _weapon_setup(
    equipment: list[dict[str, Any]], family: str, offhand_factor: float
) -> tuple[str | None, float | None]:
    """How the character fights and the weapon DPS that results from it.

    two_hand    a two-handed weapon in the main hand
    dual_wield  weapons in both hands; off-hand swings deal `offhand_factor` (0.5) damage
    one_hand    one one-handed weapon (shield, held item or nothing in the off hand)
    ranged      builds that shoot: the ranged weapon

    Returns (setup, effective weapon DPS). DPS is None when the weapon reports none.
    """
    items = {str(it["slot"]): it for it in equipment if it.get("slot")}

    def dps(slot: str) -> float | None:
        v = (items.get(slot) or {}).get("weaponDps")
        return float(v) if isinstance(v, (int, float)) and v > 0 else None

    if family == "ranged" and dps("RANGED"):
        return "ranged", dps("RANGED")

    main = items.get("MAIN_HAND")
    if main is None:
        return None, None
    if main.get("inventoryType") == "TWOHWEAPON":
        return "two_hand", dps("MAIN_HAND")
    if dps("OFF_HAND"):
        main_dps = dps("MAIN_HAND")
        return "dual_wield", None if main_dps is None else main_dps + offhand_factor * dps("OFF_HAND")
    if main.get("inventoryType") is None:
        return None, dps("MAIN_HAND")  # stored before hand types were captured
    return "one_hand", dps("MAIN_HAND")


def _stat_value(
    stat_id: str, stats: dict[str, Any], family: str, equipment: list[dict[str, Any]]
) -> float | None:
    """Value of one scored stat, or None when the API did not report it."""
    if stat_id == "weapon_dps":
        return None  # computed from the weapon setup in _evaluate
    if stat_id == "crit":
        return _first(stats, f"{family}_crit")
    if stat_id == "haste":
        return _first(stats, f"{family}_haste")
    if stat_id == "attack_power":
        if family == "ranged":
            return _first(stats, "ranged_attack_power", "attack_power")
        return _first(stats, "attack_power", "melee_attack_power")
    if stat_id == "healing_power":
        # `spell_healing` is the healing-power stat of the Forever statistics endpoint.
        return _first(stats, "spell_healing", "healing_power", "healing", "spell_power")
    if stat_id == "spell_pen":
        return _first(stats, "spell_penetration")
    if stat_id == "mp5":
        # `mana_regen_combat` is already expressed per 5 seconds (83 on a level-60 healer).
        return _first(stats, "mana_regen_combat", "mana_regen_per_5", "mp5")
    return _first(stats, stat_id)


def _ranked_weights(priority: list[Any], decay: float) -> dict[str, float]:
    """Raw weight per stat id: decay**rank, ids inside a sub-list share one rank."""
    weights: dict[str, float] = {}
    for rank, entry in enumerate(priority):
        ids = entry if isinstance(entry, list) else [entry]
        for stat_id in ids:
            weights.setdefault(str(stat_id), decay**rank)
    return weights


def _normalize_cap(raw: Any) -> tuple[float, float] | None:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw), 1.0
    if isinstance(raw, dict) and isinstance(raw.get("cap"), (int, float)):
        return float(raw["cap"]), float(raw.get("weight", 1.0))
    return None


# --------------------------------------------------------------------------- profiles


def _find_class(table: dict[str, Any], class_name: str) -> tuple[str, dict[str, Any]] | None:
    wanted = _norm(class_name)
    for name, specs in (table.get("classes") or {}).items():
        if _norm(name) == wanted and isinstance(specs, dict):
            return name, specs
    return None


def _spec_candidates(
    table: dict[str, Any], class_name: str, spec_name: str | None
) -> list[tuple[str, dict[str, Any]]]:
    """Specs the reported spec name may refer to, best match first.

    Exact (case / punctuation insensitive) match wins. Otherwise every spec of the
    same family is a candidate, e.g. "Feral Combat" -> Feral_DPS and Feral_Tank.
    Returns [] when nothing fits; the caller then falls back to a role profile
    instead of silently using an unrelated spec.
    """
    found = _find_class(table, class_name)
    if not found or not spec_name:
        return []
    _, specs = found
    wanted = _norm(spec_name)
    exact = [(k, v) for k, v in specs.items() if isinstance(v, dict) and _norm(k) == wanted]
    if exact:
        return exact
    family = wanted.split("_")[0]
    return [
        (k, v)
        for k, v in specs.items()
        if isinstance(v, dict) and _norm(k).split("_")[0] == family
    ]


def _default_profile(table: dict[str, Any], class_name: str) -> tuple[str, dict[str, Any]]:
    profiles = table.get("role_profiles") or {}
    name = (table.get("class_defaults") or {}).get(
        (class_name or "").strip().title(), "Melee DPS"
    )
    profile = profiles.get(name) or {
        "role": "DPS",
        "priority": ["attack_power", "spell_power", "crit", "stamina"],
        "caps": {},
    }
    return name, profile


# --------------------------------------------------------------------------- scoring


def _gear_term(
    equipment: list[dict[str, Any]], table: dict[str, Any], level_ratio: float, softness: float,
    enchant_share: float, target_ilvl_override: float | None = None,
) -> dict[str, Any]:
    gear = table.get("gear") or {}
    slot_weights: dict[str, float] = gear.get("slot_weights") or {}
    optional = set(gear.get("optional_slots") or [])
    enchantable = set(gear.get("enchantable_slots") or [])
    by_quality: dict[str, float] = gear.get("ilvl_by_quality") or {}
    base_ilvl = float(target_ilvl_override or gear.get("target_ilvl", 70))
    target_ilvl = max(base_ilvl * max(level_ratio, 0.1), 5.0)

    equipped = {str(it.get("slot")): it for it in equipment if it.get("slot")}
    total_weight = 0.0
    weighted = 0.0
    ilvls: list[float] = []
    estimated_items = 0

    for slot, weight in slot_weights.items():
        item = equipped.get(slot)
        if item is None and slot in optional:
            continue  # two-handers / non-ranged classes are not penalised
        total_weight += weight
        if item is None:
            continue
        ilvl = item.get("itemLevel")
        if not isinstance(ilvl, (int, float)) or ilvl <= 0:
            ilvl = by_quality.get(str(item.get("quality") or "").upper(), 15)
            estimated_items += 1
        ilvls.append(float(ilvl))
        weighted += weight * _soft(float(ilvl) / target_ilvl, softness)

    ilvl_part = weighted / total_weight if total_weight else 0.0

    enchant_slots = [equipped[s] for s in enchantable if s in equipped]
    enchanted = sum(1 for it in enchant_slots if it.get("enchantments"))
    coverage = enchanted / len(enchant_slots) if enchant_slots else 0.0

    return {
        "ratio": (1 - enchant_share) * ilvl_part + enchant_share * coverage,
        "avgIlvl": round(sum(ilvls) / len(ilvls), 1) if ilvls else 0.0,
        "enchantCoverage": round(coverage, 3),
        "estimated": estimated_items > 0,
        "estimatedItems": estimated_items,
        "equippedSlots": len(ilvls),
    }


def _evaluate(
    spec_key: str | None,
    profile: dict[str, Any],
    matched: bool,
    class_name: str,
    level: int,
    stats: dict[str, Any],
    equipment: list[dict[str, Any]],
    table: dict[str, Any],
    patch: str,
) -> dict[str, Any]:
    model = {**_MODEL_DEFAULTS, **(table.get("model") or {})}
    patch_cfg = (table.get("patches") or {}).get(patch) or {}
    target_scale = float(patch_cfg.get("target_scale", 1.0))
    score_scale = float(patch_cfg.get("score_scale", 1.0))

    role = str(profile.get("role") or "DPS")
    family = _family(class_name, role)
    level_ratio = min(max(int(level or 1), 1), 60) / 60.0
    level_factor = level_ratio ** float(model["level_exponent"])
    softness = float(model["overflow_softness"])
    reference = float(model["reference_score"])

    # -- stats -------------------------------------------------------------
    raw_weights = _ranked_weights(profile.get("priority") or [], float(model["rank_decay"]))
    spec_targets = profile.get("targets") or {}
    base_targets = {**(table.get("targets") or {}), **(_calibration.get("targets") or {})}
    role_scale = float((_calibration.get("role_scales") or {}).get(role, 1.0))

    weapon_setup, weapon_dps = _weapon_setup(
        equipment, family, float((table.get("weapons") or {}).get("offhand_factor", 0.5))
    )

    entries: list[dict[str, Any]] = []
    for stat_id, weight in raw_weights.items():
        # Weapon DPS has a target per setup: two-handers hit far harder than one-handers.
        target_key = stat_id
        if stat_id == "weapon_dps" and weapon_setup and f"weapon_dps.{weapon_setup}" in base_targets:
            target_key = f"weapon_dps.{weapon_setup}"
        target = float(spec_targets.get(stat_id, base_targets.get(target_key, base_targets.get(stat_id, 0.0))))
        # Rate-type stats (crit %, haste %) do not scale with level; point stats do.
        if stat_id not in ("crit", "haste"):
            target *= level_ratio
        target *= target_scale
        value = weapon_dps if stat_id == "weapon_dps" else _stat_value(stat_id, stats, family, equipment)
        entries.append(
            {
                "id": stat_id,
                "targetKey": target_key,
                "value": value,
                "target": round(target, 2),
                "rawWeight": weight,
                "available": value is not None and target > 0,
            }
        )

    available = [e for e in entries if e["available"]]
    weight_sum = sum(e["rawWeight"] for e in available)
    for e in entries:
        if e["available"] and weight_sum:
            e["weight"] = e["rawWeight"] / weight_sum
            e["ratio"] = e["value"] / e["target"]
            e["effective"] = _soft(e["ratio"], softness)
        else:
            e["weight"] = 0.0
            e["ratio"] = None
            e["effective"] = 0.0
    stat_power = sum(e["weight"] * e["effective"] for e in entries)

    # -- gear --------------------------------------------------------------
    gear = _gear_term(
        equipment, table, level_ratio, softness, float(model["enchant_share"]),
        _calibration.get("target_ilvl"),
    )

    stat_share = float(model["stat_share"]) if available else 0.0
    gear_share = 1.0 - stat_share if not available else float(model["gear_share"])

    # -- caps --------------------------------------------------------------
    efficiency = 1.0
    caps_out: list[dict[str, Any]] = []
    for cap_id, raw_cap in (profile.get("caps") or {}).items():
        norm = _normalize_cap(raw_cap)
        if norm is None:
            continue
        cap, weight = norm
        value = _first(stats, cap_id)
        if value is None:
            caps_out.append({"id": cap_id, "value": None, "cap": cap, "factor": 1.0, "short": 0.0})
            continue
        if cap_id == "defense":
            floor = float(model["defense_floor"])
            base = floor + (1.0 - floor) * min(value / cap, 1.0)
            factor = 1.0 - weight * (1.0 - base)
            short = max(0.0, cap - value)
        else:
            # Each missing point of hit / expertise is one percent of attacks lost.
            short = max(0.0, cap - value)
            factor = 1.0 - weight * short / 100.0
        efficiency *= factor
        caps_out.append(
            {
                "id": cap_id,
                "value": round(value, 2),
                "cap": cap,
                "factor": round(factor, 4),
                "short": round(short, 2),
            }
        )

    # -- assemble ----------------------------------------------------------
    scale = reference * efficiency * level_factor * score_scale * role_scale
    for e in entries:
        e["points"] = round(scale * stat_share * e["weight"] * e["effective"], 1)
    gear_points = scale * gear_share * gear["ratio"]
    gear["points"] = round(gear_points, 1)

    raw_total = reference * level_factor * score_scale * role_scale * (
        stat_share * stat_power + gear_share * gear["ratio"]
    )
    score = round(raw_total * efficiency, 1)

    return {
        "modelVersion": MODEL_VERSION,
        "patch": patch,
        "role": role,
        "specKey": spec_key,
        "specMatched": matched,
        "family": family,
        "score": score,
        "levelFactor": round(level_factor, 4),
        "roleScale": round(role_scale, 4),
        "capEfficiency": round(efficiency, 4),
        "lostToCaps": round(raw_total - score, 1),
        "statsAvailable": bool(available),
        "stats": [
            {
                "id": e["id"],
                "targetKey": e["targetKey"],
                "value": None if e["value"] is None else round(e["value"], 2),
                "target": e["target"],
                "ratio": None if e["ratio"] is None else round(e["ratio"], 3),
                "weight": round(e["weight"], 4),
                "points": e["points"],
                "available": e["available"],
            }
            for e in entries
        ],
        "caps": caps_out,
        "weapon": {
            "setup": weapon_setup,
            "dps": None if weapon_dps is None else round(weapon_dps, 2),
        },
        "gear": gear,
    }


def compute_breakdown(
    class_name: str,
    spec_name: str | None,
    level: int,
    statistics: dict[str, Any] | None,
    equipment: list[dict[str, Any]] | None,
    patch: str | None = None,
) -> dict[str, Any]:
    table = load_forever_table()
    active_patch = (patch or get_active_patch(table)).strip()
    stats = statistics or {}
    items = equipment or []

    candidates = _spec_candidates(table, class_name, spec_name)
    if not candidates:
        if spec_name:
            log.warning("Unrecognised spec %r for class %r; using a role profile", spec_name, class_name)
        _, profile = _default_profile(table, class_name)
        return _evaluate(None, profile, False, class_name, level, stats, items, table, active_patch)

    # Several specs share the reported name (e.g. Feral). Tank profiles only qualify
    # when the stats really look like a tank's; among the rest the best fit is scored.
    plausible = [(k, c) for k, c in candidates if _plausible(c, stats, table)] or candidates
    results = [
        _evaluate(key, cfg, True, class_name, level, stats, items, table, active_patch)
        for key, cfg in plausible
    ]
    return max(results, key=lambda r: r["score"])


def _plausible(profile: dict[str, Any], stats: dict[str, Any], table: dict[str, Any]) -> bool:
    """A tank profile needs defense (or, failing that, armor) near its tank level.

    Without this check a DPS would be scored as a tank whenever stats are missing,
    because unreported stats are skipped rather than counted as zero.
    """
    if profile.get("role") != "Tank":
        return True
    cap = _normalize_cap((profile.get("caps") or {}).get("defense"))
    defense = _first(stats, "defense")
    if cap and defense is not None:
        return defense >= 0.6 * cap[0]
    armor = _first(stats, "armor")
    armor_target = float((table.get("targets") or {}).get("armor", 0))
    return armor is not None and armor_target > 0 and armor >= 0.6 * armor_target


def compute_raiderz_score(
    class_name: str,
    spec_name: str | None,
    level: int,
    statistics: dict[str, Any] | None,
    equipment: list[dict[str, Any]] | None,
    patch: str | None = None,
) -> tuple[str, float]:
    result = compute_breakdown(class_name, spec_name, level, statistics, equipment, patch)
    return result["role"], result["score"]
