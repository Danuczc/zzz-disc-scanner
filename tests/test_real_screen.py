"""Against a real 1080p storage capture (game 3.4), with the account bar and UID blanked."""
from pathlib import Path

import cv2
import pytest

from zzz_inventory_scanner import grid
from zzz_inventory_scanner.calibration import Layout, region
from zzz_inventory_scanner.ocr import Reader, is_storage_title, parse_count
from zzz_inventory_scanner.scanner import read_detail

FRAME = cv2.imread(str(Path(__file__).parent / "fixtures/storage_1080p.png"))


@pytest.fixture(scope="module")
def reader():
    return Reader()


@pytest.mark.parametrize("size", [(1920, 1080), (2560, 1440), (1280, 720)])
def test_reads_real_card(reader, size):
    canvas = Layout(size).canvas(cv2.resize(FRAME, size, interpolation=cv2.INTER_CUBIC))
    title = reader.title(canvas)
    assert is_storage_title(title) and parse_count(title) == 121
    rows = grid.find_rows(canvas)
    assert [len(r.cols) for r in rows] == [9] * 4
    bar, col = grid.find_selected(canvas)
    assert col == 0 and abs(bar - rows[0].bar_y) < 5
    assert grid.scrollbar(canvas)[0] < 0.03
    record = read_detail(reader, region(canvas, "detail"))
    assert record.accepted, record.problems
    disc = record.disc
    assert (disc.set_name, disc.slot, disc.rarity, disc.level, disc.main_key) == (
        "Monument of the Star", 2, "S", 15, "atk")
    assert [(s.key, s.value, s.rolls) for s in disc.substats] == [
        ("def_", 9.6, 2), ("atk_", 3.0, 1), ("crit_", 7.2, 3), ("crit_dmg_", 9.6, 2)]


@pytest.mark.parametrize("name,summary", [
    ("monument_4_long_label", ("Monument of the Star", 4, 15, "crit_", [("anomProf", 2), ("def_", 2), ("def", 1), ("crit_dmg_", 3)])),
    ("astral_6_one_line", ("Astral Voice", 6, 15, "anomMas_", [("hp_", 3), ("crit_", 2), ("anomProf", 2), ("def", 2)])),
    ("freedom_2_wrapped_slot", ("Freedom Blues", 2, 15, "atk", [("anomProf", 3), ("hp_", 1), ("pen", 2), ("atk_", 3)])),
    ("phaethon_3_level0", ("Phaethon's Melody", 3, 0, "def", [("pen", 1), ("crit_dmg_", 1), ("anomProf", 1)])),
])
def test_real_cards(reader, name, summary):
    record = read_detail(reader, cv2.imread(str(Path(__file__).parent / f"fixtures/card_{name}.png")))
    assert record.accepted, record.problems
    disc = record.disc
    assert (disc.set_name, disc.slot, disc.level, disc.main_key, [(s.key, s.rolls) for s in disc.substats]) == summary


def test_green_phase_of_the_selection_frame():
    canvas = FRAME.copy()
    canvas[171:898, 90:1325] = cv2.imread(str(Path(__file__).parent / "fixtures/grid_green_frame.png"))
    bar, col = grid.find_selected(canvas)
    assert col == 0 and abs(bar - 323) < 5


def test_blank_card_is_flagged(reader):
    assert not read_detail(reader, region(FRAME, "detail") * 0).accepted
