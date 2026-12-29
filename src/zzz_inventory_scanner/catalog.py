from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

DATA = Path(__file__).parent / "data"
_sets = json.loads((DATA / "sets.json").read_text(encoding="utf-8"))
_stats = json.loads((DATA / "stats.json").read_text(encoding="utf-8"))
_texts = json.loads((DATA / "languages.json").read_text(encoding="utf-8"))

GAME_VERSION: str = _sets["game_version"]
SETS: dict[str, str] = _sets["sets"]
STATS: dict[str, dict] = _stats["stats"]
SLOT_MAIN: dict[int, list[str]] = {int(k): v for k, v in _stats["slot_main"].items()}
MAX_LEVEL: dict[str, int] = _stats["max_level"]
INITIAL_SUBSTATS: dict[str, list[int]] = _stats["initial_substats"]
RARITY_BY_MAX = {v: k for k, v in MAX_LEVEL.items()}
SUB_KEYS = [k for k, v in STATS.items() if "sub" in v]


# What the showcase and other languages need. Set and stat names stay English inside the app.
SUITS: dict[str, str] = _texts["suits"]
STAT_IDS: dict[str, str] = _texts["stat_ids"]
AGENTS: dict[str, str] = _texts["agents"]
LANGUAGES: dict[str, dict] = _texts["languages"]

# Letters without a decomposition, and characters that differ only between Chinese and Japanese print.
_ALIKE = str.maketrans({"đ": "d", "ß": "ss", "œ": "oe", "æ": "ae", "ø": "o", "ı": "i", "値": "值", "撃": "擊", "搖": "摇"})


def squash(text: str) -> str:
    """Letters and digits only, without case, spaces or accents."""
    text = unicodedata.normalize("NFKD", text.casefold().translate(_ALIKE))
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return "".join(c for c in unicodedata.normalize("NFC", text) if c.isalnum())


def make_key(name: str) -> str:
    """The key optimizers use for a set. This rule gives the right key for all sets up to game version 3.4."""
    return "".join(w[0].upper() + w[1:] for w in re.sub(r"[^A-Za-z0-9 ]", "", name).split())


def edit_distance(a: str, b: str) -> int:
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, cb in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (ca != cb))
    return row[-1]


def _closest(text: str, options: dict[str, str]) -> tuple[str | None, int]:
    """Match a squashed string, tolerating only OCR-sized typos with a clear winner."""
    target = squash(text)
    if target in options:
        return options[target], 0
    ranked = sorted((edit_distance(target, k), k) for k in options)
    best, key = ranked[0]
    allowed = 2 if len(key) >= 14 else 1 if len(key) >= 7 else 0
    if best <= allowed and (len(ranked) == 1 or ranked[1][0] >= best + 3):
        return options[key], best
    return None, best


_SET_LOOKUP: dict[str, str] = {}
_LABEL_LOOKUP: dict[str, str] = {}
language = "en"


def use_language(code: str) -> None:
    """Read the game's text in this language from now on."""
    global language
    language = code
    for lookup, names in ((_SET_LOOKUP, LANGUAGES[code]["sets"]), (_LABEL_LOOKUP, LANGUAGES[code]["labels"])):
        lookup.clear()
        lookup.update({squash(shown): name for name, shown in names.items()})


def add_set(number: str, key: str, names: dict[str, str]) -> None:
    """Make a set known that came out after this version."""
    SETS[names["en"]], SUITS[number] = key, names["en"]
    for code, texts in LANGUAGES.items():
        if code in names:
            texts["sets"][names["en"]] = names[code]
    use_language(language)


use_language("en")


def match_set(text: str) -> tuple[str | None, int]:
    return _closest(text, _SET_LOOKUP)


def match_label(text: str) -> tuple[str | None, int]:
    found = _closest(text, _LABEL_LOOKUP)
    if found[0] or language == "en":
        return found
    # The models drop some letters with stacked accents. Stat names are a short, fixed list and every value is checked
    # against its possible steps, so missing letters are fine as long as only one name fits. Never done for sets.
    target = squash(text)
    fits = [k for k in _LABEL_LOOKUP if len(target) >= max(6, 0.7 * len(k)) and _is_shortened(target, k)]
    return (_LABEL_LOOKUP[fits[0]], len(fits[0]) - len(target)) if len(fits) == 1 else found


def _is_shortened(short: str, full: str) -> bool:
    letters = iter(full)
    return all(c in letters for c in short)


def stat_key(label: str, percent: bool) -> str | None:
    return next((k for k, v in STATS.items() if v["label"] == label and v["percent"] == percent), None)


def main_value(key: str, rarity: str, level: int) -> float:
    return STATS[key]["main"][rarity] * (0.25 + 0.75 * level / MAX_LEVEL[rarity])


def format_value(key: str, value: float) -> str:
    text = f"{value:.1f}".rstrip("0").rstrip(".")
    return text + "%" if STATS[key]["percent"] else text
