"""Regenerate the set/stat tables. Facts only: names, optimizer keys and roll sizes."""
import json
import re
from pathlib import Path

NAMES = """Astral Voice|Bloodwing Nocturne|Branch & Blade Song|Bunny in Wonderland|Chaos Jazz|Chaotic Metal
Dawn's Bloom|Fanged Metal|Feathered Fate|Freedom Blues|Hormone Punk|Inferno Metal|King of the Summit
Monument of the Star|Moonlight Lullaby|Notes From the Chained|Phaethon's Melody|Polar Metal|Proto Punk
Puffer Electro|Shadow Harmony|Shining Aria|Shockstar Disco|Soul Rock|Swing Jazz|The Sky Ablaze|Thorned Rose
Thunder Metal|White Water Ballad|Woodpecker Electro|Wuthering Salon|Yunkui Tales"""
names = [n.strip() for n in re.split(r"[|\n]", NAMES)]


def key(name):
    words = re.sub(r"[^A-Za-z ]", "", name).split()
    return "".join(w[0].upper() + w[1:] for w in words)


sets = {
    "game_version": "3.4",
    "checked": "2026-12-28",
    "provenance": [
        "frzyc/genshin-optimizer@07f25c1f180a9ee9abcb307bcaca3bae25ae82f0 libs/zzz/consts/src/disc.ts (30 sets)",
        "frzyc/genshin-optimizer PR 3366 @d629a3321005e8ad4895fb9f150b07d1bbe9ee8e (adds BloodwingNocturne, MonumentOfTheStar)",
        "Ch3rryTea/Ch3rryScannerZZZ@f950eff62f27ae43414d61e4d4108977e2a8647d assets/ArtifactInfo.json (same 32 keys)",
    ],
    "sets": {n: key(n) for n in names},
}
pct = lambda s, a, b: {"S": s, "A": a, "B": b}
stats = {
    "provenance": sets["provenance"],
    "stats": {
        "hp": {"label": "HP", "percent": False, "sub": pct(112, 79, 39), "main": pct(2200, 1468, 734)},
        "atk": {"label": "ATK", "percent": False, "sub": pct(19, 15, 7), "main": pct(316, 212, 104)},
        "def": {"label": "DEF", "percent": False, "sub": pct(15, 10, 5), "main": pct(184, 124, 60)},
        "hp_": {"label": "HP", "percent": True, "sub": pct(3, 2, 1), "main": pct(30, 20, 10)},
        "atk_": {"label": "ATK", "percent": True, "sub": pct(3, 2, 1), "main": pct(30, 20, 10)},
        "def_": {"label": "DEF", "percent": True, "sub": pct(4.8, 3.2, 1.6), "main": pct(48, 32, 16)},
        "pen": {"label": "PEN", "percent": False, "sub": pct(9, 6, 3)},
        "crit_": {"label": "CRIT Rate", "percent": True, "sub": pct(2.4, 1.6, 0.8), "main": pct(24, 16, 8)},
        "crit_dmg_": {"label": "CRIT DMG", "percent": True, "sub": pct(4.8, 3.2, 1.6), "main": pct(48, 32, 16)},
        "anomProf": {"label": "Anomaly Proficiency", "percent": False, "sub": pct(9, 6, 3), "main": pct(92, 60, 32)},
        "pen_": {"label": "PEN Ratio", "percent": True, "main": pct(24, 16, 8)},
        "anomMas_": {"label": "Anomaly Mastery", "percent": True, "main": pct(30, 20, 10)},
        "impact_": {"label": "Impact", "percent": True, "main": pct(18, 12, 6)},
        "enerRegen_": {"label": "Energy Regen", "percent": True, "main": pct(60, 40, 20)},
        **{f"{e.lower()}_dmg_": {"label": f"{e} DMG Bonus", "percent": True, "main": pct(30, 20, 10)}
           for e in ("Physical", "Fire", "Ice", "Electric", "Ether", "Wind")},
    },
    "slot_main": {
        "1": ["hp"], "2": ["atk"], "3": ["def"],
        "4": ["hp_", "atk_", "def_", "crit_", "crit_dmg_", "anomProf"],
        "5": ["hp_", "atk_", "def_", "pen_", "physical_dmg_", "fire_dmg_", "ice_dmg_", "electric_dmg_",
              "ether_dmg_", "wind_dmg_"],
        "6": ["hp_", "atk_", "def_", "anomMas_", "impact_", "enerRegen_"],
    },
    "max_level": {"S": 15, "A": 12, "B": 9},
    "initial_substats": {"S": [3, 4], "A": [2, 3], "B": [1, 2]},
}
out = Path(__file__).resolve().parents[1] / "src/zzz_inventory_scanner/data"
for name, data in (("sets", sets), ("stats", stats)):
    (out / f"{name}.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(len(sets["sets"]), "sets")
