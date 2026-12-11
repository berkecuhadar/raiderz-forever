import math

import pytest

from app import score_service as ss

SLOTS = [
    "HEAD", "NECK", "SHOULDER", "BACK", "CHEST", "WRIST", "HANDS", "WAIST", "LEGS",
    "FEET", "FINGER_1", "FINGER_2", "TRINKET_1", "TRINKET_2", "MAIN_HAND",
]


def gear(ilvl=70, enchanted=True, weapon_dps=55.0):
    items = []
    for slot in SLOTS:
        items.append(
            {
                "slot": slot,
                "quality": "EPIC",
                "itemLevel": ilvl,
                "weaponDps": weapon_dps if slot == "MAIN_HAND" else None,
                "enchantments": [{"display_string": "x"}] if enchanted else [],
            }
        )
    return items


def warrior_stats(**over):
    stats = {
        "melee_crit": {"value": 25.0},
        "melee_haste": {"value": 8.0},
        "strength": {"base": 200, "effective": 280},
        "agility": {"base": 200, "effective": 300},
        "melee_hit": {"value": 8.0},
        "expertise": {"value": 6.5},
    }
    stats.update(over)
    return stats


def score(cls="Warrior", spec="Arms", level=60, stats=None, equipment=None):
    return ss.compute_breakdown(cls, spec, level, stats if stats is not None else warrior_stats(),
                                equipment if equipment is not None else gear())


def test_table_is_actually_loaded():
    # Regression: the table path used to point at a missing directory.
    table = ss.load_forever_table()
    assert table["classes"] and "Warrior" in table["classes"]


def test_reference_character_scores_exactly_1000():
    r = score()
    assert r["score"] == 1000.0
    assert r["capEfficiency"] == 1.0 and r["lostToCaps"] == 0.0
    assert r["specMatched"] and r["specKey"] == "Arms" and r["role"] == "Melee DPS"


def test_missing_hit_costs_that_percentage_of_damage():
    r = score(stats=warrior_stats(melee_hit={"value": 4.0}))
    assert r["capEfficiency"] == pytest.approx(0.96)
    assert r["score"] == pytest.approx(960.0, abs=0.1)
    assert r["lostToCaps"] == pytest.approx(40.0, abs=0.1)


def test_hit_and_expertise_multiply():
    r = score(stats=warrior_stats(melee_hit={"value": 4.0}, expertise={"value": 2.5}))
    assert r["capEfficiency"] == pytest.approx(0.96 * 0.96)


def test_over_cap_earns_nothing():
    assert score(stats=warrior_stats(melee_hit={"value": 15.0}))["score"] == 1000.0


def test_points_add_up_to_score():
    r = score(stats=warrior_stats(melee_hit={"value": 5.0}, strength={"effective": 150}))
    total = sum(s["points"] for s in r["stats"]) + r["gear"]["points"]
    assert total == pytest.approx(r["score"], abs=1.0)


def test_level_factor():
    r = score(level=30, stats=warrior_stats(strength={"effective": 140}, agility={"effective": 150}),
              equipment=gear(ilvl=35, weapon_dps=27.5))
    assert r["score"] == pytest.approx(1000 * 0.5**1.2, rel=0.01)


def test_overflow_saturates_but_is_monotonic():
    base = score()["score"]
    higher = score(stats=warrior_stats(strength={"effective": 560}))["score"]
    absurd = score(stats=warrior_stats(strength={"effective": 56000}))["score"]
    assert base < higher < absurd < base * 1.4


def test_soft_is_continuous_at_target():
    assert ss._soft(1.0, 0.35) == 1.0
    assert ss._soft(1.0 + 1e-6, 0.35) == pytest.approx(1.0, abs=1e-5)
    assert ss._soft(-3, 0.35) == 0.0


def test_unreported_stats_are_not_penalised():
    full = score()
    partial = score(stats={k: v for k, v in warrior_stats().items() if k != "strength"})
    assert partial["score"] == pytest.approx(full["score"], abs=1.0)
    strength = next(s for s in partial["stats"] if s["id"] == "strength")
    assert strength["available"] is False and strength["points"] == 0


def test_no_stats_at_all_falls_back_to_gear_only():
    r = score(stats={}, equipment=gear(weapon_dps=None))
    assert r["statsAvailable"] is False
    assert r["score"] > 0
    assert r["gear"]["points"] == pytest.approx(r["score"], abs=0.2)


def test_item_quality_is_the_fallback_when_item_level_is_missing():
    items = [{**it, "itemLevel": None} for it in gear()]
    r = score(equipment=items)
    assert r["gear"]["estimated"] is True
    assert 0 < r["score"] < 1000


def test_empty_optional_slots_are_not_penalised():
    with_oh = gear() + [{"slot": "OFF_HAND", "quality": "EPIC", "itemLevel": 70, "enchantments": []}]
    assert score(equipment=gear())["score"] == pytest.approx(score(equipment=with_oh)["score"], abs=1.0)


def test_unequipped_required_slot_hurts():
    assert score(equipment=gear()[:-3])["score"] < score()["score"]


# ---- spec resolution -----------------------------------------------------


def tank_stats():
    return {
        "melee_crit": {"value": 10.0}, "stamina": {"effective": 380}, "armor": {"effective": 8000},
        "agility": {"effective": 150}, "defense": {"effective": 440},
        "melee_hit": {"value": 8.0}, "expertise": {"value": 6.5},
    }


def test_feral_combat_resolves_to_dps_or_tank_by_stats():
    dps = ss.compute_breakdown(
        "Druid", "Feral Combat", 60,
        {"melee_crit": {"value": 25.0}, "agility": {"effective": 300}, "strength": {"effective": 280},
         "melee_hit": {"value": 8.0}, "expertise": {"value": 6.5}, "melee_haste": {"value": 8.0}},
        gear(),
    )
    tank = ss.compute_breakdown("Druid", "Feral Combat", 60, tank_stats(), gear())
    assert dps["specKey"] == "Feral_DPS" and dps["role"] == "Melee DPS"
    assert tank["specKey"] == "Feral_Tank" and tank["role"] == "Tank"


@pytest.mark.parametrize("name,key", [("Beast Mastery", "Beast_Mastery"), ("beast-mastery", "Beast_Mastery"),
                                     ("BEAST_MASTERY", "Beast_Mastery")])
def test_spec_names_match_loosely(name, key):
    assert ss.compute_breakdown("Hunter", name, 60, {}, gear())["specKey"] == key


@pytest.mark.parametrize("spec", [None, "", "Totally New Spec"])
def test_unknown_spec_uses_role_profile_not_first_spec(spec):
    r = ss.compute_breakdown("Druid", spec, 60, {}, gear())
    assert r["specMatched"] is False and r["specKey"] is None
    assert r["role"] == "Ranged DPS"  # class default, not Balance-by-accident


def test_unknown_class_does_not_crash():
    r = ss.compute_breakdown("Necromancer", "Bone", 60, {}, gear())
    assert r["specMatched"] is False and r["score"] >= 0


def test_healer_uses_spell_family_and_hunter_uses_ranged():
    assert ss._family("Priest", "Healer") == "spell"
    assert ss._family("Hunter", "Ranged DPS") == "ranged"
    assert ss._family("Mage", "Ranged DPS") == "spell"
    assert ss._family("Warrior", "Tank") == "melee"


def test_every_spec_in_the_table_is_scorable():
    table = ss.load_forever_table()
    stat_ids = set(table["targets"])
    for cls, specs in table["classes"].items():
        for key, cfg in specs.items():
            flat = [i for e in cfg["priority"] for i in (e if isinstance(e, list) else [e])]
            assert set(flat) <= stat_ids, f"{cls}/{key} uses unknown stat ids"
            assert cfg["role"] in {"Melee DPS", "Ranged DPS", "Healer", "Tank"}
            r = ss.compute_breakdown(cls, key, 60, {}, gear())
            assert r["specKey"] == key and math.isfinite(r["score"])


def test_model_fingerprint_changes_with_patch(monkeypatch):
    a = ss.model_fingerprint()
    monkeypatch.setenv("RAIDERZ_PATCH", "9.9.9")
    assert ss.model_fingerprint() != a


def test_healer_reads_spell_healing_and_combat_mp5():
    stats = {"spell_healing": 1200, "spell_power": 78, "mana_regen_combat": 100,
             "intellect": {"effective": 320}, "spirit": {"effective": 220}, "spell_crit": {"value": 25.0}}
    r = ss.compute_breakdown("Priest", "Holy", 60, stats, gear())
    by_id = {s["id"]: s for s in r["stats"]}
    assert by_id["healing_power"]["value"] == 1200   # not the unrelated spell_power
    assert by_id["mp5"]["value"] == 100               # not multiplied by 5
    assert r["score"] == 1000.0


def _arms(**slots):
    """slot -> (dps, inventory type)"""
    return [{"slot": slot, "quality": "EPIC", "itemLevel": 70, "weaponDps": dps, "inventoryType": inv}
            for slot, (dps, inv) in slots.items()]


def test_weapon_setups():
    f = 0.5
    two = ss._weapon_setup(_arms(MAIN_HAND=(70.0, "TWOHWEAPON")), "melee", f)
    one_shield = ss._weapon_setup(_arms(MAIN_HAND=(42.0, "WEAPONMAINHAND"), OFF_HAND=(None, "SHIELD")), "melee", f)
    one_alone = ss._weapon_setup(_arms(MAIN_HAND=(42.0, "WEAPON")), "melee", f)
    dual = ss._weapon_setup(_arms(MAIN_HAND=(40.0, "WEAPON"), OFF_HAND=(30.0, "WEAPON")), "melee", f)
    ranged = ss._weapon_setup(_arms(MAIN_HAND=(53.0, "TWOHWEAPON"), RANGED=(32.7, "RANGEDRIGHT")), "ranged", f)
    assert two == ("two_hand", 70.0)
    assert one_shield == ("one_hand", 42.0) and one_alone == ("one_hand", 42.0)
    assert dual == ("dual_wield", 55.0)          # 40 + 0.5 * 30: off-hand swings do half damage
    assert ranged == ("ranged", 32.7)            # hunters use the gun, not the polearm
    # a hunter without a ranged weapon falls back to what is in hand
    assert ss._weapon_setup(_arms(MAIN_HAND=(53.0, "TWOHWEAPON")), "ranged", f) == ("two_hand", 53.0)
    assert ss._weapon_setup([], "melee", f) == (None, None)


def test_two_hand_item_without_dps_is_still_a_two_hander():
    # e.g. a two-handed relic-like item that reports no weapon block
    assert ss._weapon_setup(_arms(MAIN_HAND=(None, "TWOHWEAPON")), "melee", 0.5) == ("two_hand", None)


def test_rows_from_before_hand_types_are_not_guessed():
    legacy = [{"slot": "MAIN_HAND", "weaponDps": 50.0}]
    assert ss._weapon_setup(legacy, "melee", 0.5) == (None, 50.0)


def test_each_setup_is_scored_against_its_own_target():
    """A 2H at the 2H target and a dual-wielder at the dual-wield target are equally 'complete'."""
    def run(arms):
        return ss.compute_breakdown("Warrior", "Arms", 60, warrior_stats(),
                                    [it for it in gear() if it["slot"] != "MAIN_HAND"] + arms)

    two = run(_arms(MAIN_HAND=(70.0, "TWOHWEAPON")))
    dual = run(_arms(MAIN_HAND=(40.0, "WEAPON"), OFF_HAND=(36.0, "WEAPON")))   # 40 + 18 = 58
    shield = run(_arms(MAIN_HAND=(42.0, "WEAPON"), OFF_HAND=(None, "SHIELD")))
    for r, setup in ((two, "two_hand"), (dual, "dual_wield"), (shield, "one_hand")):
        stat = next(s for s in r["stats"] if s["id"] == "weapon_dps")
        assert r["weapon"]["setup"] == setup and stat["ratio"] == pytest.approx(1.0, abs=0.01)
        assert stat["targetKey"] == f"weapon_dps.{setup}"
    # and a 42-dps one-hander is no longer judged against a two-hander's 70
    assert next(s for s in shield["stats"] if s["id"] == "weapon_dps")["ratio"] > 0.95


def test_shirt_tabard_and_ammo_never_count():
    base = score()
    cosmetic = gear() + [{"slot": s, "quality": "POOR", "itemLevel": 1, "enchantments": []}
                         for s in ("SHIRT", "TABARD", "AMMO")]
    r = score(equipment=cosmetic)
    assert r["score"] == base["score"] and r["gear"]["avgIlvl"] == base["gear"]["avgIlvl"]
    assert r["gear"]["equippedSlots"] == base["gear"]["equippedSlots"]
