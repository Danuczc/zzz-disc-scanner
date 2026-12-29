"""Turn raw OCR text into a Disc, or say precisely why that is not possible."""
from __future__ import annotations

import re

from . import catalog as c
from .models import Disc, RawPanel, RawStat, Substat

_DIGITS = str.maketrans({"O": "0", "o": "0", "Q": "0", "D": "0", "I": "1", "l": "1", "|": "1", "i": "1"})


class ParseError(ValueError):
    pass


def parse_value(text: str) -> tuple[float, bool]:
    clean = text.replace(" ", "").translate(_DIGITS).replace("％", "%")
    match = re.fullmatch(r"(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d)?)(%?)", clean)
    if not match:
        raise ParseError(f"unreadable value {text!r}")
    number, percent = match.groups()
    if not percent and re.fullmatch(r"\d+[.,]\d{3}", number):
        number = re.sub(r"[.,]", "", number)  # thousands separator
    return float(number.replace(",", ".")), bool(percent)


def parse_name(text: str, notes: list[str]) -> tuple[str, int]:
    match = re.fullmatch(r"\s*(.+?)\s*[\[(【［{〔「]\s*([1-6lI|])\s*[\])】］}〕」]?\s*", text, re.S)
    if not match:
        raise ParseError(f"no [slot] in name {text!r}")
    raw_name, raw_slot = match.groups()
    name, distance = c.match_set(raw_name)
    if name is None:
        raise ParseError(f"unknown set {raw_name!r} (not guessed)")
    if distance:
        notes.append(f"set name {raw_name!r} read as {name!r} (edit distance {distance})")
    return name, int(raw_slot.translate(_DIGITS))


def parse_level(text: str) -> tuple[int, str]:
    match = re.search(r"([\dOoIl]{1,2})/([\dOoIl]{1,2})", text.replace(" ", ""))
    if not match:
        raise ParseError(f"unreadable level {text!r}")
    level, top = (int(g.translate(_DIGITS)) for g in match.groups())
    if top not in c.RARITY_BY_MAX:
        raise ParseError(f"impossible max level {top}")
    if level > top:
        raise ParseError(f"level {level} above max {top}")
    return level, c.RARITY_BY_MAX[top]


def parse_stat(raw: RawStat, notes: list[str]) -> tuple[str, float]:
    label, distance = c.match_label(raw.label)
    if label is None:
        raise ParseError(f"unknown stat label {raw.label!r}")
    if distance:
        notes.append(f"stat label {raw.label!r} read as {label!r}")
    value, percent = parse_value(raw.value)
    key = c.stat_key(label, percent)
    if key is None:
        raise ParseError(f"{label} cannot be {'a percentage' if percent else 'flat'} ({raw.value!r})")
    return key, value


def parse_substat(raw: RawStat, rarity: str, notes: list[str]) -> Substat:
    key, value = parse_stat(raw, notes)
    if key not in c.SUB_KEYS:
        raise ParseError(f"{key} is not a substat")
    step = c.STATS[key]["sub"][rarity]
    # "Missing decimal point" has one reading only if dropping it gives a legal roll count and the raw text does not.
    rolls = round(value / step)
    if not (1 <= rolls <= 6 and abs(rolls * step - value) < 0.05):
        fixed = value / 10
        rolls = round(fixed / step)
        if not (c.STATS[key]["percent"] and "." not in raw.value and 1 <= rolls <= 6 and abs(rolls * step - fixed) < 0.05):
            raise ParseError(f"{raw.label} {raw.value} is not a multiple of {step} for rarity {rarity}")
        notes.append(f"{raw.label} {raw.value!r} read as {fixed} (missing decimal point)")
        value = fixed
    plus = re.sub(r"\D", "", raw.plus.translate(_DIGITS))
    if plus and int(plus) != rolls - 1:
        raise ParseError(f"{raw.label} shows +{plus} but {raw.value} means +{rolls - 1}")
    if not plus and rolls > 1:
        notes.append(f"{raw.label}: +{rolls - 1} inferred from {raw.value}; the marker was not read")
    if raw.plus and not plus:
        raise ParseError(f"{raw.label} has an unreadable upgrade marker {raw.plus!r}")
    return Substat(key, value, rolls)


def validate(disc: Disc) -> list[str]:
    """Rules a real disc always satisfies. Also applied to manual corrections."""
    out = []
    if disc.set_name not in c.SETS:
        out.append(f"unknown set {disc.set_name!r}")
    if disc.rarity not in c.MAX_LEVEL:
        return out + [f"unknown rarity {disc.rarity!r}"]
    if disc.slot not in c.SLOT_MAIN:
        return out + [f"invalid slot {disc.slot}"]
    if not 0 <= disc.level <= c.MAX_LEVEL[disc.rarity]:
        return out + [f"level {disc.level} out of range for {disc.rarity}"]
    if disc.main_key not in c.SLOT_MAIN[disc.slot]:
        out.append(f"main stat {disc.main_key} impossible in slot {disc.slot}")
    else:
        expected = c.main_value(disc.main_key, disc.rarity, disc.level)
        tolerance = 0.11 if c.STATS[disc.main_key]["percent"] else 1.01
        if abs(expected - disc.main_value) > tolerance:
            out.append(f"main stat {disc.main_value:g} does not fit level {disc.level} (expected {expected:g})")
    keys = [s.key for s in disc.substats]
    if len(set(keys)) != len(keys):
        out.append("duplicate substat")
    if disc.main_key in keys:
        out.append("substat repeats the main stat")
    for sub in disc.substats:
        if sub.key not in c.SUB_KEYS:
            out.append(f"{sub.key} is not a substat")
        elif abs(c.STATS[sub.key]["sub"][disc.rarity] * sub.rolls - sub.value) > 0.05 or not 1 <= sub.rolls <= 6:
            out.append(f"{sub.key} value {sub.value:g} does not match {sub.rolls} roll(s)")
    count, total, gained = len(disc.substats), sum(s.rolls for s in disc.substats), disc.level // 3
    starts = c.INITIAL_SUBSTATS[disc.rarity]
    if not any(total == s + gained and count == min(4, s + gained) for s in starts):
        out.append(f"{count} substats with {total} total rolls is impossible at {disc.rarity} level {disc.level}")
    return out


def parse_panel(raw: RawPanel) -> tuple[Disc | None, list[str], list[str]]:
    """Return (disc, problems, notes). A disc comes back only when every field parsed."""
    problems: list[str] = []
    notes: list[str] = []

    def attempt(fn, *args):
        try:
            return fn(*args)
        except ParseError as exc:
            problems.append(str(exc))
            return None

    name = attempt(parse_name, raw.name, notes)
    level = attempt(parse_level, raw.level)
    main = attempt(parse_stat, raw.main, notes)
    subs = [attempt(parse_substat, s, level[1], notes) for s in raw.substats] if level else []
    if problems:
        return None, problems, notes
    disc = Disc(name[0], name[1], level[1], level[0], main[0], main[1], subs)
    return disc, validate(disc), notes
