"""samsaq/ZZZ-Scanner scan_data.json: a top-level array of string-valued records.

Field contract checked against samsaq/ZZZ-Scanner@ed260460 imageScanner.py extract_metadata().
"""
from __future__ import annotations

from ..catalog import MAX_LEVEL, STATS, format_value
from ..models import Disc


def export(discs: list[Disc]) -> list[dict]:
    return [_record(d) for d in discs]


def _record(disc: Disc) -> dict:
    main_label = STATS[disc.main_key]["label"]
    main_value = format_value(disc.main_key, disc.main_value)
    return {
        "set_name": disc.set_name,
        "partition_number": str(disc.slot),
        "drive_rarity": disc.rarity,
        "drive_current_level": str(disc.level),
        "drive_max_level": str(MAX_LEVEL[disc.rarity]),
        "drive_base_stat": main_label,
        "drive_base_stat_number": main_value,
        "drive_base_stat_combined": f"{main_label} {main_value}",
        "random_stats": [
            [STATS[s.key]["label"] + (f"+{s.rolls - 1}" if s.rolls > 1 else ""), format_value(s.key, s.value)]
            for s in disc.substats
        ],
    }
