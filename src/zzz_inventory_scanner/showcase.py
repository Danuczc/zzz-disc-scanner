"""Compare a scan with the agents in the player's public in-game showcase, as shown by Enka.Network."""
from __future__ import annotations

import json
import logging
import re
import time
import urllib.error
import urllib.request

from . import REPOSITORY, __version__, catalog
from .models import Disc, Record, Substat

log = logging.getLogger("scanner")
URL = "https://enka.network/api/zzz/uid/{}"
_RARITY = {4: "S", 3: "A", 2: "B"}
_kept: dict[str, tuple[float, dict]] = {}  # uid -> valid until, answer


class ShowcaseError(RuntimeError):
    pass


def fetch(uid: str) -> dict:
    """The raw showcase. Enka asks callers not to repeat a request before the time it names has passed."""
    if not re.fullmatch(r"\d{8,10}", uid):
        raise ShowcaseError("A UID has 8 to 10 digits.")
    if uid in _kept and time.monotonic() < _kept[uid][0]:
        return _kept[uid][1]
    agent = f"zzz-disc-scanner/{__version__} (+https://github.com/{REPOSITORY})"
    try:
        with urllib.request.urlopen(urllib.request.Request(URL.format(uid), headers={"User-Agent": agent}), timeout=20) as answer:
            data = json.loads(answer.read(5_000_000))
    except urllib.error.HTTPError as exc:
        reasons = {400: "Enka does not accept this UID.", 404: "No player has this UID.",
                   424: "The game is under maintenance. Try again later.", 429: "Too many requests. Wait a minute and try again."}
        raise ShowcaseError(reasons.get(exc.code, f"Enka has a problem right now ({exc.code}). Try again later.")) from exc
    except (OSError, ValueError) as exc:
        raise ShowcaseError("Enka could not be reached. Check your internet connection.") from exc
    _kept[uid] = (time.monotonic() + max(60, int(data.get("ttl") or 0)), data)
    return data


def discs(data: dict) -> list[tuple[str, Disc]]:
    """Every disc in the showcase with the agent wearing it."""
    out = []
    try:
        for agent in data["PlayerInfo"]["ShowcaseDetail"]["AvatarList"] or []:
            name = catalog.AGENTS.get(str(agent["Id"]), f"Agent {agent['Id']}")
            for item in agent.get("EquippedList") or []:
                gear = item["Equipment"]
                number = int(gear["Id"])  # set, then rarity, then slot
                rarity, level = _RARITY[number // 10 % 10], int(gear["Level"])
                main = catalog.STAT_IDS[str(gear["MainPropertyList"][0]["PropertyId"])]
                subs = []
                for stat in gear.get("RandomPropertyList") or []:
                    key, rolls = catalog.STAT_IDS[str(stat["PropertyId"])], int(stat["PropertyLevel"])
                    subs.append(Substat(key, round(catalog.STATS[key]["sub"][rarity] * rolls, 1), rolls))
                out.append((name, Disc(catalog.SUITS.get(str(number // 100 * 100), "Unknown set"), number % 10, rarity, level,
                                       main, round(catalog.main_value(main, rarity, level), 1), subs)))
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        log.exception("unexpected showcase format")
        raise ShowcaseError("Enka's answer has a format this version does not know.") from exc
    return out


def identity(disc: Disc) -> tuple:
    """Two discs with the same identity cannot be told apart in the game either."""
    return (disc.set_name, disc.slot, disc.rarity, disc.level, disc.main_key,
            tuple(sorted((s.key, s.rolls) for s in disc.substats)))


def compare(records: list[Record], worn: list[tuple[str, Disc]], top_only: bool) -> dict:
    """Sort the showcase's discs into same, different, missing and skipped, and note who wears what."""
    left = [r for r in records if r.disc]
    result = {"same": [], "different": [], "missing": [], "skipped": 0}
    unsure = []
    for agent, disc in worn:
        if top_only and (disc.rarity, disc.level) != ("S", 15):
            result["skipped"] += 1
            continue
        found = next((r for r in left if identity(r.disc) == identity(disc)), None)
        if found:
            left.remove(found)
            result["same"].append((agent, disc, found))
        else:
            unsure.append((agent, disc))
    for agent, disc in unsure:
        shared = lambda r: len({(s.key, s.rolls) for s in r.disc.substats} & {(s.key, s.rolls) for s in disc.substats})
        close = [r for r in left if (r.disc.set_name, r.disc.slot, r.disc.main_key) == (disc.set_name, disc.slot, disc.main_key)
                 and shared(r) >= 2]
        if close:
            best = max(close, key=shared)
            left.remove(best)
            result["different"].append((agent, disc, best))
        else:
            result["missing"].append((agent, disc))
    return result
