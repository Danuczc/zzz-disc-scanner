"""Ask GitHub whether a newer version is out or the game has new sets. Sends nothing about the user."""
from __future__ import annotations

import json
import logging
import re
import urllib.request

from . import REPOSITORY, __version__, catalog
from .storage import home, write_json

log = logging.getLogger("scanner")


ENKA_DATA = "https://raw.githubusercontent.com/EnkaNetwork/API-docs/master/store/zzz"
OPTIMIZER_SETS = "https://raw.githubusercontent.com/frzyc/genshin-optimizer/master/libs/zzz/consts/src/disc.ts"


def _get(url: str, limit: int = 5_000_000) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "zzz-disc-scanner"})
    with urllib.request.urlopen(request, timeout=15) as answer:
        return answer.read(limit)


def as_numbers(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version)[:3])


def newer_version() -> str | None:
    request = urllib.request.Request(f"https://api.github.com/repos/{REPOSITORY}/releases/latest",
                                     headers={"User-Agent": "zzz-disc-scanner", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(request, timeout=8) as answer:
            tag = str(json.loads(answer.read(1_000_000))["tag_name"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        log.info("update check: %s", exc)
        return None
    return tag.lstrip("v") if as_numbers(tag) > as_numbers(__version__) else None


def _added_file():
    return home() / "new_sets.json"


def load_added_sets() -> None:
    """Sets the user accepted earlier."""
    try:
        for number, entry in json.loads(_added_file().read_text(encoding="utf-8")).items():
            catalog.add_set(number, entry["key"], entry["names"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass


def find_new_sets() -> list[dict]:
    """Sets the game has and this version does not know. Nothing is added here."""
    try:
        suits = json.loads(_get(f"{ENKA_DATA}/equipments.json"))["Suits"]
        fresh = {n: s["Name"] for n, s in suits.items() if n not in catalog.SUITS}
        if not fresh:
            return []
        texts = json.loads(_get(f"{ENKA_DATA}/locs.json"))
        try:
            known = set(re.findall(r"'(\w+)'", _get(OPTIMIZER_SETS).decode("utf-8")))
        except OSError:
            known = set()
        out = []
        for number, key in fresh.items():
            names = {code: texts[code][key].replace("\xa0", " ").strip() for code in catalog.LANGUAGES if texts.get(code, {}).get(key)}
            if names.get("en"):
                made = catalog.make_key(names["en"])
                out.append({"number": number, "name": names["en"], "key": made, "confirmed": made in known, "names": names})
        return out
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        log.info("set check: %s", exc)
        return []


def keep_set(entry: dict) -> None:
    catalog.add_set(entry["number"], entry["key"], entry["names"])
    try:
        saved = json.loads(_added_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    saved[entry["number"]] = {"key": entry["key"], "names": entry["names"]}
    write_json(_added_file(), saved)
