"""Run the window without the game, with invented discs. For development and screenshots.

The disc pictures in demo_discs were cut from game screenshots and belong to HoYoverse. The app itself does not use them.
"""
from __future__ import annotations

import random
import sys
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from zzz_inventory_scanner import app, catalog, languages, session, storage, updates  # noqa: E402
from zzz_inventory_scanner.models import RawPanel, RawStat, Record  # noqa: E402
from zzz_inventory_scanner.scanner import Run  # noqa: E402

PICTURES = {
    "Monument of the Star": "monument-of-the-star", "Bunny in Wonderland": "bunny-in-wonderland",
    "Moonlight Lullaby": "moonlight-lullaby", "Yunkui Tales": "yunkui-tales", "Phaethon's Melody": "phaethon-s-melody",
    "Branch & Blade Song": "branch-blade-song", "Astral Voice": "astral-voice",
    "Woodpecker Electro": "woodpecker-electro", "Freedom Blues": "freedom-blues", "Swing Jazz": "swing-jazz",
}
HOW_MANY = (7, 5, 8, 2, 3, 5, 8, 5, 7, 4)


def invent(rng: random.Random, name: str):
    """A disc that could exist."""
    slot = rng.randint(1, 6)
    main = rng.choice(catalog.SLOT_MAIN[slot])
    keys = rng.sample([k for k in catalog.SUB_KEYS if k != main], 4)
    plus = [0] * 4
    for _ in range(rng.choice((4, 5))):
        plus[rng.randrange(4)] += 1
    return session.build_disc({"set": name, "slot": slot, "rarity": "S", "level": 15, "main": main,
                               "subs": [{"key": k, "plus": p} for k, p in zip(keys, plus)]})


def card(disc) -> np.ndarray:
    """A plain stand-in for the game's card, with the disc picture where the game shows it."""
    image = np.full((675, 460, 3), 22, np.uint8)
    picture = cv2.imread(str(Path(__file__).parent / "demo_discs" / f"{PICTURES[disc.set_name]}.png"), cv2.IMREAD_UNCHANGED)
    picture = cv2.resize(picture, (156, 124), interpolation=cv2.INTER_AREA).astype(float)
    solid = picture[..., 3:] / 255
    image[61:185, 266:422] = picture[..., :3] * solid + image[61:185, 266:422] * (1 - solid)
    write = lambda text, x, y, size=0.6: cv2.putText(image, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, size, (240,) * 3, 1, cv2.LINE_AA)
    write(disc.set_name, 20, 85)
    write(f"Slot {disc.slot}, Lv. 15/15", 20, 115)
    rows = [(disc.main_key, disc.main_value, 1)] + [(s.key, s.value, s.rolls) for s in disc.substats]
    for (key, value, rolls), y in zip(rows, (300, 378, 430, 481, 532)):
        write(catalog.STATS[key]["label"] + (f" +{rolls - 1}" if rolls > 1 else ""), 30, y)
        write(catalog.format_value(key, value), 350, y)
    return image


def fill(run: Run, discs: list, progress=lambda run: None, control=None, unreadable: int | None = None) -> Run:
    for index in sorted(range(len(discs)), key=lambda i: (i // 9, i % 9 if i // 9 % 2 == 0 else -i)):
        if control:
            control.wait()
            time.sleep(0.12)
        disc, row, col = discs[index], *divmod(index, 9)
        name = f"crops/r{row + 1:03d}c{col + 1}.png"
        (run.folder / name).write_bytes(cv2.imencode(".png", card(disc))[1].tobytes())
        record = Record(index, row, col, RawPanel(), disc, [], [], name)
        if index == unreadable:
            text = lambda key, value, rolls: RawStat(catalog.STATS[key]["label"], f"+{rolls - 1}" if rolls > 1 else "",
                                                     catalog.format_value(key, value))
            subs = [text(s.key, s.value, s.rolls) for s in disc.substats]
            subs[2].value = "A" + subs[2].value
            record.raw = RawPanel(f"{disc.set_name} [{disc.slot}]", "Lv. 15/15", "Sub-Stats",
                                  text(disc.main_key, disc.main_value, 1), subs)
            record.disc, record.problems = None, [f"unreadable value {subs[2].value!r}"]
        run.records.append(record)
        progress(run)
    run.records.sort(key=lambda r: r.index)
    run.expected = run.evidence.visited = len(discs)
    run.finished = run.evidence.started_at_top = run.evidence.reached_bottom = True
    run.save()
    return run


class Game:
    def rect(self):
        return 0, 0, 1920, 1080

    def focus(self):
        pass


def prepare(home: Path) -> None:
    """Two saved scans that differ a little, and a pretend game."""
    for module in (storage, session, app, languages, updates):
        module.home = lambda: home
    rng = random.Random(4)
    discs = [invent(rng, name) for name, count in zip(PICTURES, HOW_MANY) for _ in range(count)]
    older = discs[:5] + discs[7:20] + [invent(rng, "Swing Jazz")] + discs[21:]
    for name, content in (("2026-01-01_183000", older), ("2026-01-08_201500", discs)):
        (home / "scans" / name / "crops").mkdir(parents=True)
        fill(Run("full", home / "scans" / name, top_only=True), content)
    session.list_windows = lambda: [Game()]
    session.newer_version = lambda: None
    session.find_new_sets = lambda: []
    session.prepare = lambda *_: (None, None, len(discs))
    session.Session._get_reader = lambda self: None
    session.scan = lambda window, reader, mode, control, progress, top_only: fill(
        Run(mode, top_only=top_only), discs[:36] if mode == "test" else discs, progress, control, unreadable=22)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        prepare(Path(folder))
        app.enable_dpi_awareness()
        app._window()
