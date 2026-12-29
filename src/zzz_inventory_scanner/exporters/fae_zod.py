"""ZOD v1, the envelope written by Zenless Optimizer and by the scanners that feed it.

Pinned against frzyc/genshin-optimizer@07f25c1f (Database.exportZOOD writes format "ZOD", version 1),
D1firehail/AdeptiScanner-ZZZ@96441078 and Ch3rryTea/Ch3rryScannerZZZ@f950eff6.
"upgrades" is the TOTAL roll count, so an unupgraded substat is 1, not 0.
"""
from __future__ import annotations

from .. import catalog as c
from ..models import Disc
from ..validation import validate

SOURCE = "ZZZ Inventory Scanner"
_DISC_FIELDS = {"setKey", "slotKey", "level", "rarity", "mainStatKey", "substats"}


def export(discs: list[Disc]) -> dict:
    for disc in discs:
        if problems := validate(disc):
            raise ValueError(f"refusing to export an invalid disc: {'; '.join(problems)}")
    data = {
        "format": "ZOD",
        "version": 1,
        "source": SOURCE,
        "discs": [
            {
                "setKey": c.SETS[d.set_name],
                "slotKey": str(d.slot),
                "level": d.level,
                "rarity": d.rarity,
                "mainStatKey": d.main_key,
                "substats": [{"key": s.key, "upgrades": s.rolls} for s in d.substats],
            }
            for d in discs
        ],
    }
    check(data)
    return data


def check(data: dict) -> None:
    """Strict check. The optimizer's own schema silently defaults unknown enums, so it cannot catch these."""
    if data.get("format") != "ZOD" or data.get("version") != 1 or not isinstance(data.get("discs"), list):
        raise ValueError("not a ZOD v1 envelope")
    set_keys = set(c.SETS.values())
    for i, disc in enumerate(data["discs"]):
        if set(disc) != _DISC_FIELDS:
            raise ValueError(f"disc {i}: unexpected fields {sorted(set(disc) ^ _DISC_FIELDS)}")
        ok = (
            disc["setKey"] in set_keys
            and disc["slotKey"] in {"1", "2", "3", "4", "5", "6"}
            and disc["rarity"] in c.MAX_LEVEL
            and type(disc["level"]) is int
            and 0 <= disc["level"] <= c.MAX_LEVEL[disc["rarity"]]
            and disc["mainStatKey"] in c.SLOT_MAIN[int(disc["slotKey"])]
            and all(
                set(s) == {"key", "upgrades"} and s["key"] in c.SUB_KEYS and type(s["upgrades"]) is int
                and 1 <= s["upgrades"] <= 6 for s in disc["substats"]
            )
        )
        if not ok:
            raise ValueError(f"disc {i}: value outside the pinned ZOD enums: {disc}")
