import pytest

from zzz_inventory_scanner import catalog
from zzz_inventory_scanner.models import RawPanel, RawStat
from zzz_inventory_scanner.validation import parse_panel


def panel(name="Woodpecker Electro [5]", level="Lv. 15/15", main=("Fire DMG Bonus", "30%"), subs=None):
    subs = subs or [("HP", "+1", "6%"), ("CRIT Rate", "+1", "4.8%"), ("Anomaly Proficiency", "+1", "18"),
                    ("CRIT DMG", "+1", "9.6%")]
    return RawPanel(name, level, "Sub-Stats", RawStat(main[0], "", main[1]), [RawStat(*s) for s in subs])


def ok(raw):
    disc, problems, notes = parse_panel(raw)
    assert not problems, problems
    return disc, notes


def bad(raw, text):
    disc, problems, _ = parse_panel(raw)
    assert any(text in p for p in problems), problems


def test_specification_example():
    disc, notes = ok(panel())
    assert (disc.set_name, disc.slot, disc.rarity, disc.level, disc.main_key) == (
        "Woodpecker Electro", 5, "S", 15, "fire_dmg_")
    assert [(s.key, s.rolls) for s in disc.substats] == [("hp_", 2), ("crit_", 2), ("anomProf", 2), ("crit_dmg_", 2)]
    assert notes == []


@pytest.mark.parametrize("name", catalog.SETS)
def test_every_known_set_is_exact(name):
    disc, notes = ok(panel(f"{name} [5]"))
    assert disc.set_name == name and notes == []


def test_known_sets_can_never_be_confused_with_each_other():
    for name in catalog.SETS:
        others = [catalog.edit_distance(catalog.squash(name), catalog.squash(o)) for o in catalog.SETS if o != name]
        assert min(others) >= 3


@pytest.mark.parametrize("name", ["Neon Requiem", "Thunder Medal Deluxe", "Chaos Metal", "Soul Punk", "Astral Vow"])
def test_unknown_sets_are_flagged_not_guessed(name):
    bad(panel(f"{name} [5]"), "unknown set")


def test_small_ocr_typo_is_fixed_and_logged():
    disc, notes = ok(panel("Monument of the Stor [5]"))
    assert disc.set_name == "Monument of the Star" and "edit distance 1" in notes[0]


@pytest.mark.parametrize("slot,main", [(1, ("HP", "2200")), (2, ("ATK", "316")), (3, ("DEF", "184")),
                                       (4, ("Anomaly Proficiency", "92")), (5, ("PEN Ratio", "24%")),
                                       (6, ("Energy Regen", "60%"))])
def test_slots(slot, main):
    subs = [("DEF", "+1", "9.6%"), ("PEN", "+1", "18"), ("CRIT Rate", "+1", "4.8%"), ("CRIT DMG", "+1", "9.6%")]
    assert ok(panel(f"Soul Rock [{slot}]", main=main, subs=subs))[0].slot == slot


def test_slot_main_mismatch():
    bad(panel("Soul Rock [6]"), "impossible in slot 6")


def test_missing_slot():
    bad(panel("Soul Rock"), "no [slot]")


def test_flat_and_percent_can_coexist():
    disc, _ = ok(panel(subs=[("ATK", "", "3%"), ("ATK", "+1", "38"), ("DEF", "+2", "45"), ("PEN", "+1", "18")]))
    assert [s.key for s in disc.substats] == ["atk_", "atk", "def", "pen"]


def test_unlevelled_with_three_and_four_substats():
    three = [("HP", "", "112"), ("ATK", "", "19"), ("PEN", "", "9")]
    assert ok(panel(level="Lv. 00/15", main=("Fire DMG Bonus", "7.5%"), subs=three))[0].level == 0
    ok(panel(level="Lv. 0/15", main=("Fire DMG Bonus", "7.5%"), subs=three + [("CRIT Rate", "", "2.4%")]))


def test_a_and_b_rank():
    a = panel(level="Lv. 12/12", main=("Fire DMG Bonus", "20%"),
              subs=[("HP", "+1", "158"), ("ATK", "", "15"), ("CRIT DMG", "", "3.2%"), ("PEN", "+1", "12")])
    assert ok(a)[0].rarity == "A"
    b = panel(level="Lv. 0/9", main=("Fire DMG Bonus", "2.5%"), subs=[("HP", "", "39")])
    assert ok(b)[0].rarity == "B"


def test_partial_level_main_value():
    subs = [("HP", "+1", "224"), ("ATK", "", "19"), ("PEN", "", "9"), ("DEF", "", "15")]
    assert ok(panel(level="Lv. 05/15", main=("Fire DMG Bonus", "15%"), subs=subs))[0].level == 5


def test_missing_decimal_has_one_reading():
    disc, notes = ok(panel(subs=[("HP", "+1", "6%"), ("CRIT Rate", "+1", "48%"), ("PEN", "+1", "18"),
                                 ("CRIT DMG", "+1", "9.6%")]))
    assert disc.substats[1].value == 4.8 and any("decimal" in n for n in notes)


def test_missing_plus_is_inferred_and_logged_but_wrong_plus_is_flagged():
    base = [("HP", "+1", "6%"), ("PEN", "+1", "18"), ("CRIT DMG", "+1", "9.6%")]
    _, notes = ok(panel(subs=base + [("CRIT Rate", "", "4.8%")]))
    assert any("inferred" in n for n in notes)
    bad(panel(subs=base + [("CRIT Rate", "+3", "4.8%")]), "shows +3")
    bad(panel(subs=base + [("CRIT Rate", "?", "4.8%")]), "unreadable upgrade marker")


def test_ocr_digit_lookalikes_and_thousands():
    disc, _ = ok(panel("Soul Rock [l]", "Lv. I5/l5", ("HP", "2,200"),
                       [("PEN", "+1", "I8"), ("ATK", "+1", "38"), ("CRIT Rate", "+1", "4,8%"), ("DEF", "+1", "3O")]))
    assert disc.slot == 1 and disc.main_value == 2200


@pytest.mark.parametrize("subs,message", [
    ([("HP", "", "6.1%"), ("ATK", "", "19"), ("PEN", "", "9"), ("DEF", "", "15")], "not a multiple"),
    ([("HP", "", "112"), ("HP", "", "112"), ("PEN", "+5", "54"), ("DEF", "", "15")], "duplicate"),
    ([("HP", "", "112"), ("ATK", "", "19"), ("PEN", "", "9"), ("DEF", "", "15")], "total rolls"),
    ([("PEN Ratio", "", "2.4%"), ("ATK", "", "19"), ("PEN", "", "9"), ("DEF", "", "15")], "not a substat"),
    ([("Impact", "", "112"), ("ATK", "", "19"), ("PEN", "", "9"), ("DEF", "", "15")], "cannot be flat"),
    ([("CRIT", "", "2.4%"), ("ATK", "", "19"), ("PEN", "", "9"), ("DEF", "", "15")], "unknown stat"),
])
def test_impossible_substats(subs, message):
    bad(panel(subs=subs), message)


def test_substat_repeating_main():
    bad(panel("Soul Rock [2]", main=("ATK", "316"),
              subs=[("ATK", "+4", "95"), ("HP", "", "112"), ("PEN", "", "9"), ("DEF", "", "15")]), "repeats the main")
