import json
import random

import pytest

from app import calibration as cal
from app import score_service as ss


def gear(ilvl):
    slots = ["HEAD", "NECK", "SHOULDER", "BACK", "CHEST", "WRIST", "HANDS", "WAIST", "LEGS",
             "FEET", "FINGER_1", "FINGER_2", "TRINKET_1", "TRINKET_2", "MAIN_HAND"]
    return [{"slot": s, "quality": "EPIC", "itemLevel": ilvl, "enchantments": [{"x": 1}],
             "weaponDps": 50.0 if s == "MAIN_HAND" else None} for s in slots]


def row(cls, spec, stats, ilvl):
    return {"class_name": cls, "spec_name": spec, "level": 60,
            "statistics_json": json.dumps(stats), "equipment_json": json.dumps(gear(ilvl))}


def population(seed=1):
    rnd = random.Random(seed)
    rows = []
    for _ in range(60):  # tanks: modest numbers
        rows.append(row("Warrior", "Protection", {
            "stamina": {"effective": rnd.uniform(250, 450)}, "armor": {"effective": rnd.uniform(5000, 9000)},
            "melee_crit": {"value": rnd.uniform(5, 15)}, "agility": {"effective": rnd.uniform(80, 150)},
            "strength": {"effective": rnd.uniform(100, 200)}, "defense": {"effective": 440},
            "melee_hit": {"value": 8}, "expertise": {"value": 6.5}}, rnd.uniform(55, 70)))
    for _ in range(60):  # casters: very different magnitudes
        rows.append(row("Mage", "Fire", {
            "spell_power": {"effective": rnd.uniform(300, 1100)}, "spell_crit": {"value": rnd.uniform(10, 30)},
            "spell_haste": {"value": rnd.uniform(0, 8)}, "intellect": {"effective": rnd.uniform(200, 400)},
            "spirit": {"effective": rnd.uniform(100, 200)}, "spell_hit": {"value": 17}}, rnd.uniform(50, 68)))
    return rows


def test_blend_is_a_weighted_average():
    assert cal.blend(100, 30, 50, k=30) == 75
    assert cal.blend(100, 0, 50, k=30) == 50           # no data: the prior
    assert cal.blend(100, 10_000, 50, k=30) == pytest.approx(100, abs=0.5)


def test_percentile_interpolates():
    assert cal.percentile([1, 2, 3, 4, 5], 50) == 3
    assert cal.percentile([0, 10], 90) == 9
    assert cal.percentile([], 90) == 0


def test_calibration_does_not_leak_into_global_state():
    before = ss.model_fingerprint()
    cal.compute_calibration(population())
    assert ss.get_calibration() == {} and ss.model_fingerprint() == before


def test_roles_line_up_after_calibration():
    rows = population()
    result = cal.compute_calibration(rows, k=0)
    assert set(result["role_scales"]) == {"Tank", "Ranged DPS"}

    def p90(role):
        scores = [ss.compute_breakdown(r["class_name"], r["spec_name"], 60,
                                       json.loads(r["statistics_json"]), json.loads(r["equipment_json"]))
                  for r in rows]
        return cal.percentile([s["score"] for s in scores if s["role"] == role], 90)

    raw_gap = abs(p90("Tank") - p90("Ranged DPS"))
    ss.set_calibration(result)
    assert p90("Tank") == pytest.approx(1000, rel=0.02)
    assert p90("Ranged DPS") == pytest.approx(1000, rel=0.02)
    assert raw_gap > 50  # the roles really were apart before


def test_small_populations_stay_near_the_prior():
    few = population()[:5]
    result = cal.compute_calibration(few)  # below min_samples
    assert result["targets"] == {} and result["role_scales"] == {}
    assert result["target_ilvl"] == ss.load_forever_table()["gear"]["target_ilvl"]


def test_calibration_changes_the_fingerprint_and_scores():
    rows = population()
    r = rows[0]
    args = (r["class_name"], r["spec_name"], 60, json.loads(r["statistics_json"]), json.loads(r["equipment_json"]))
    base_print, base = ss.model_fingerprint(), ss.compute_breakdown(*args)["score"]
    ss.set_calibration(cal.compute_calibration(rows, k=0))
    assert ss.model_fingerprint() != base_print
    assert ss.compute_breakdown(*args)["score"] != base
    assert ss.compute_breakdown(*args)["roleScale"] != 1.0


def test_calibration_roundtrips_through_kv(db):
    import asyncio

    result = cal.compute_calibration(population())
    asyncio.run(cal.save_calibration(db, result))
    assert asyncio.run(cal.load_calibration(db)) == json.loads(json.dumps(result))
