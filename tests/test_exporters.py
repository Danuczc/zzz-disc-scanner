import json

import pytest

from zzz_inventory_scanner.exporters import fae_zod, legacy
from zzz_inventory_scanner.models import Disc, Record, RawPanel, Substat
from zzz_inventory_scanner.scanner import Run
from zzz_inventory_scanner.storage import write_json

DISC = Disc("Woodpecker Electro", 5, "S", 15, "fire_dmg_", 30.0, [
    Substat("hp_", 6.0, 2), Substat("crit_", 4.8, 2), Substat("anomProf", 18.0, 2), Substat("crit_dmg_", 9.6, 2)])


def test_legacy_golden():
    assert json.loads(json.dumps(legacy.export([DISC]))) == [{
        "set_name": "Woodpecker Electro", "partition_number": "5", "drive_rarity": "S", "drive_current_level": "15",
        "drive_max_level": "15", "drive_base_stat": "Fire DMG Bonus", "drive_base_stat_number": "30%",
        "drive_base_stat_combined": "Fire DMG Bonus 30%",
        "random_stats": [["HP+1", "6%"], ["CRIT Rate+1", "4.8%"], ["Anomaly Proficiency+1", "18"],
                         ["CRIT DMG+1", "9.6%"]]}]


def test_zod_golden():
    assert fae_zod.export([DISC]) == {
        "format": "ZOD", "version": 1, "source": "ZZZ Inventory Scanner",
        "discs": [{"setKey": "WoodpeckerElectro", "slotKey": "5", "level": 15, "rarity": "S",
                   "mainStatKey": "fire_dmg_",
                   "substats": [{"key": "hp_", "upgrades": 2}, {"key": "crit_", "upgrades": 2},
                                {"key": "anomProf", "upgrades": 2}, {"key": "crit_dmg_", "upgrades": 2}]}]}


def test_duplicates_survive_export():
    assert len(fae_zod.export([DISC, DISC])["discs"]) == len(legacy.export([DISC, DISC])) == 2


@pytest.mark.parametrize("change", [{"setKey": "NeonRequiem"}, {"slotKey": 5}, {"slotKey": "7"}, {"level": 16},
                                    {"level": "15"}, {"rarity": "X"}, {"mainStatKey": "atk"},
                                    {"substats": [{"key": "crit", "upgrades": 1}]},
                                    {"substats": [{"key": "crit_", "upgrades": 0}]}, {"id": "a"}])
def test_strict_check_rejects_what_the_optimizer_would_default(change):
    data = fae_zod.export([DISC])
    data["discs"][0].update(change)
    with pytest.raises(ValueError):
        fae_zod.check(data)


def test_invalid_disc_is_never_exported():
    with pytest.raises(ValueError):
        fae_zod.export([Disc("Neon Requiem", 5, "S", 15, "fire_dmg_", 30.0, DISC.substats)])


def make_run(tmp_path, records, expected, finished=True):
    run = Run("full", tmp_path)
    run.records, run.expected, run.finished = records, expected, finished
    run.evidence.started_at_top = run.evidence.reached_bottom = True
    run.evidence.visited = len(records)
    return run


def test_only_a_reconciled_scan_is_called_complete(tmp_path):
    good, flagged = Record(0, 0, 0, RawPanel(), DISC), Record(1, 0, 1, RawPanel(), None, ["unknown set"])
    assert make_run(tmp_path, [good], 1).status == "complete"
    assert make_run(tmp_path, [good], 2).status == "partial"
    assert make_run(tmp_path, [good], None).status == "partial"
    cutoff = make_run(tmp_path, [good], 121)
    cutoff.top_only, cutoff.evidence.reached_bottom, cutoff.evidence.reached_cutoff = True, False, True
    assert cutoff.status == "complete"
    cutoff.error = "stopped"
    assert cutoff.status == "partial"
    assert make_run(tmp_path, [good], 1, finished=False).status == "partial"
    assert make_run(tmp_path, [good, flagged], 2).status == "complete except flagged"


def test_partial_files_are_labelled_and_replaced(tmp_path):
    run = make_run(tmp_path, [Record(0, 0, 0, RawPanel(), DISC)], 1, finished=False)
    run.save()
    assert {p.name for p in run.exports()} == {"scan_data.partial.json", "fae_zod.partial.json"}
    run.finished = True
    run.save()
    assert {p.name for p in run.exports()} == {"scan_data.json", "fae_zod.json"}


def test_failed_write_keeps_the_old_file(tmp_path):
    path = tmp_path / "a.json"
    write_json(path, {"ok": 1})
    with pytest.raises(TypeError):
        write_json(path, {"bad": object()})
    assert json.loads(path.read_text()) == {"ok": 1}


def test_record_round_trip():
    record = Record(3, 0, 3, RawPanel("x"), DISC, [], ["note"], "crops/0003.png")
    assert Record.from_dict(json.loads(json.dumps(record.to_dict()))) == record
