"""Regenerate data/languages.json: set, stat and agent names in every text language of the game.

The names come from the game by way of https://github.com/EnkaNetwork/API-docs (store/zzz).
"""
import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENKA_DATA = "https://raw.githubusercontent.com/EnkaNetwork/API-docs/master/store/zzz"

LANGUAGES = {  # code: own name, text model (None: the bundled one)
    "en": ("English", None), "de": ("Deutsch", None), "es": ("Español", None), "fr": ("Français", None),
    "id": ("Bahasa Indonesia", None), "pt": ("Português", None), "vi": ("Tiếng Việt", "latin"),
    "ru": ("Русский", "eslav"), "th": ("ไทย", "th"), "ko": ("한국어", "korean"), "ja": ("日本語", "ch"),
    "zh-cn": ("简体中文", "ch"), "zh-tw": ("繁體中文", "ch"),
}
STAT_IDS = {
    "11103": "hp", "11102": "hp_", "12103": "atk", "12102": "atk_", "13103": "def", "13102": "def_", "23203": "pen",
    "23103": "pen_", "20103": "crit_", "21103": "crit_dmg_", "31203": "anomProf", "31402": "anomMas_",
    "30502": "enerRegen_", "12202": "impact_", "31503": "physical_dmg_", "31603": "fire_dmg_", "31703": "ice_dmg_",
    "31803": "electric_dmg_", "31903": "ether_dmg_", "32303": "wind_dmg_",
}


def load(name):
    with urllib.request.urlopen(f"{ENKA_DATA}/{name}.json", timeout=60) as answer:
        return json.load(answer)


locs, equipments, avatars, properties = (load(n) for n in ("locs", "equipments", "avatars", "property"))
clean = lambda text: text.replace("\xa0", " ").strip()
stats = json.loads((ROOT / "src/zzz_inventory_scanner/data/stats.json").read_text(encoding="utf-8"))["stats"]
name = lambda language, key: clean(locs[language][key])
suits = {k: name("en", v["Name"]) for k, v in equipments["Suits"].items()}
flat = lambda number: properties[number]["Name"].removesuffix("_Ratio") if number != "23103" else properties[number]["Name"]
out = {
    "provenance": "names from the game, by way of EnkaNetwork/API-docs store/zzz",
    "suits": suits,
    "stat_ids": STAT_IDS,
    "agents": {k: name("en", v["Name"]) for k, v in avatars.items() if v["Name"] in locs["en"]},
    "languages": {
        code: {
            "name": own, "model": model,
            "sets": {suits[k]: name(code, v["Name"]) for k, v in equipments["Suits"].items()},
            "labels": {stats[key]["label"]: name(code, flat(number)) for number, key in STAT_IDS.items()},
        } for code, (own, model) in LANGUAGES.items()
    },
}
path = ROOT / "src/zzz_inventory_scanner/data/languages.json"
path.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
print(len(suits), "sets,", len(out["agents"]), "agents,", len(LANGUAGES), "languages")
