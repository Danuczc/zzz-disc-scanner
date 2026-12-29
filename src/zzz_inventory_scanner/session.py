"""What the window can do, without the window itself. Its public methods are called from JavaScript.

Scanning runs in one background thread. It never calls into the page: it queues events, and the page collects them.
"""
from __future__ import annotations

import logging
import json
import os
import shutil
import subprocess
import threading
import time
import webbrowser
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

from . import REPOSITORY, __version__, catalog, showcase
from .art import cut_disc, data_uri
from .calibration import REF_H, REF_W, REGIONS, Layout, LayoutError, profile_path
from .gamepad import DRIVER_URL, GamepadError, driver_installed
from .languages import MODELS, ModelError, fetch_model, model_path, ready
from .models import Disc, RawPanel, Record, Substat
from .scanner import Control, Run, prepare, read_selected, scan
from .storage import DEFAULTS, home, load_settings, save_settings
from .traversal import ScanError
from .updates import find_new_sets, keep_set, load_added_sets, newer_version
from .validation import ParseError, parse_level, parse_name, parse_panel, parse_stat, parse_substat, validate
from .windows import GameLost, GameWindow, alert, copy_text, list_windows

log = logging.getLogger("scanner")
COUNTDOWN = 3
SETTLE = 0.45  # lets the minimise animation finish before the first capture
CARD_HEIGHT = 560  # below this the card only has buttons
LINKS = {"driver": DRIVER_URL, "fae": "https://zfae.net", "release": f"https://github.com/{REPOSITORY}/releases/latest"}


def stat_name(key: str) -> str:
    """Name for a list, where HP and HP% must be told apart."""
    label, percent = catalog.STATS[key]["label"], catalog.STATS[key]["percent"]
    return f"{label}%" if percent and catalog.stat_key(label, False) else label


def when(folder: Path) -> str:
    name = folder.name
    return f"{name[:10]} at {name[11:13]}:{name[13:15]}"


def read_image(path: Path) -> np.ndarray:
    return cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR)


def build_disc(form: dict) -> Disc:
    """A disc from the correction form. Values follow from the upgrade counts, so they cannot be mistyped."""
    rarity, level, main = form["rarity"], int(form["level"]), form["main"]
    subs = []
    for sub in form["subs"]:
        if sub["key"]:
            rolls = int(sub["plus"]) + 1
            subs.append(Substat(sub["key"], round(catalog.STATS[sub["key"]]["sub"][rarity] * rolls, 1), rolls))
    return Disc(form["set"], int(form["slot"]), rarity, level, main,
                round(catalog.main_value(main, rarity, level), 1), subs)


def readable(raw: RawPanel) -> dict:
    """The correction form for a flagged disc, filled in as far as its text could be read."""
    def attempt(parse, *args):
        try:
            return parse(*args)
        except ParseError:
            return None

    name, slot = attempt(parse_name, raw.name, []) or ("", 1)
    level, rarity = attempt(parse_level, raw.level) or (15, "S")
    mains = catalog.SLOT_MAIN[slot]
    main = attempt(parse_stat, raw.main, [])
    subs = [attempt(parse_substat, s, rarity, []) for s in raw.substats[:4]]
    return {"set": name, "slot": slot, "rarity": rarity, "level": level,
            "main": main[0] if main and main[0] in mains else mains[0],
            "subs": [{"key": s.key, "plus": s.rolls - 1} if s else {"key": "", "plus": 0} for s in subs]}


def explain(disc: Disc) -> list[str]:
    """Why this disc cannot exist, in words for the correction form."""
    out = []
    for problem in validate(disc):
        if problem == "duplicate substat":
            out.append("The same substat is listed twice.")
        elif problem == "substat repeats the main stat":
            out.append("A substat repeats the main stat.")
        elif "total rolls is impossible" in problem:
            totals = [start + disc.level // 3 for start in catalog.INITIAL_SUBSTATS[disc.rarity]]
            counts = sorted({min(4, t) for t in totals})
            kind = f"{'A' if disc.rarity == 'B' else 'An'} {disc.rarity}-rank level {disc.level} disc"
            if len(disc.substats) not in counts:
                out.append(f"{kind} has {' or '.join(map(str, counts))} substats.")
            else:
                allowed = sorted({t - min(4, t) for t in totals if min(4, t) == len(disc.substats)})
                out.append(f"The upgrades add up to {sum(s.rolls - 1 for s in disc.substats)}. "
                           f"{kind} has {' or '.join(map(str, allowed))}.")
        else:
            out.append(problem[0].upper() + problem[1:] + ".")
    return out


class Session:
    def __init__(self, own=None):
        self._own = own  # OwnWindow, set once the window exists
        self._lock = threading.RLock()
        self._events: list[dict] = []
        self._reader = None
        self._run: Run | None = None
        self._control = Control()
        self._window: GameWindow | None = None
        self._thread: threading.Thread | None = None
        self._phase = "ready"  # ready, count, scan, pause
        self._text = ("Ready to scan", "")
        self._hidden = False
        self._count = 0  # seconds left in a countdown
        self._loading = False
        self._settings = load_settings()
        self._new_sets: dict[str, dict] = {}  # number -> set waiting for the user's yes
        load_added_sets()
        wanted = self._settings["language"]
        catalog.use_language(wanted if wanted in catalog.LANGUAGES and ready(wanted) else "en")
        self._pick_folder = lambda: None  # set once the window exists
        self._sent = 0
        self._pictures: dict[str, str] = {}  # record image -> picture key, fixed by what was first read
        self._sent_pictures: set[str] = set()

    # -- called by the page --------------------------------------------------------------------------------------
    def boot(self) -> dict:
        with self._lock:
            self._events.clear()
            self._sent_pictures.clear()
            if self._phase == "ready" and self._run is None:
                self._load_last()
            self._send_all()
            self._send_changes()
            self._send_state()
        if self._settings["updates"]:
            threading.Thread(target=self._check_update, daemon=True).start()
        return {
            "settings": self._settings, "language": catalog.language,
            "languages": self._languages(),
            "version": __version__, "sets": sorted(catalog.SETS), "maxLevel": catalog.MAX_LEVEL,
            "mains": {slot: [{"key": k, "name": stat_name(k)} for k in keys] for slot, keys in catalog.SLOT_MAIN.items()},
            "subs": [{"key": k, "name": stat_name(k)} for k in catalog.SUB_KEYS], "game": self.game(),
        }

    def poll(self) -> list[dict]:
        with self._lock:
            events, self._events = self._events, []
        return events

    def game(self) -> dict:
        if self._phase != "ready":
            return {"found": True, "text": ""}
        found = list_windows()
        self._window = found[0] if found else None
        if not self._window:
            return {"found": False, "text": "Game not found. Start Zenless Zone Zero and open Storage > Drive Discs."}
        try:
            _, _, width, height = self._window.rect()
        except GameLost as exc:
            return {"found": False, "text": str(exc)}
        try:
            Layout.for_client((width, height))
        except LayoutError as exc:
            return {"found": False, "text": str(exc)}
        return {"found": True, "text": f"Game found, {width} x {height}"}

    def set_setting(self, name: str, value) -> None:
        if name in DEFAULTS and type(value) is type(DEFAULTS[name]):
            with self._lock:
                self._settings[name] = value
                save_settings(self._settings)

    @staticmethod
    def _languages() -> list[dict]:
        return [{"code": code, "name": texts["name"],
                 "megabytes": 0 if ready(code) else round(MODELS[texts["model"]][0] / 1e6)}
                for code, texts in catalog.LANGUAGES.items()]

    def set_language(self, code: str) -> dict:
        """Read the game in another language. Some languages need a text model first, which is fetched in the background."""
        if code not in catalog.LANGUAGES or self._phase != "ready" or self._loading:
            return {"error": "Wait until the scan or download has finished."}
        self._loading = True
        threading.Thread(target=self._change_language, args=(code,), daemon=True).start()
        return {}

    def _change_language(self, code: str) -> None:
        tell = lambda **event: self._event({"kind": "language", "language": catalog.language, "percent": None, "text": "",
                                                 "done": None, **event})
        try:
            fetch_model(code, lambda percent: tell(percent=percent))
            if catalog.LANGUAGES[code]["model"] != catalog.LANGUAGES[catalog.language]["model"]:
                self._reader = None
            catalog.use_language(code)
            self.set_setting("language", code)
            tell(language=code, done=self._languages(), text=f"The scanner now reads {catalog.LANGUAGES[code]['name']}." + (
                "" if code == "en" else " This is new, so try Read selected disc first."))
        except (ModelError, OSError) as exc:
            tell(text=str(exc))
        finally:
            self._loading = False

    def accept_set(self, number: str) -> None:
        """The user confirmed the key of a new set."""
        if entry := self._new_sets.pop(number, None):
            self._add_set(entry)

    def _add_set(self, entry: dict) -> None:
        with self._lock:
            keep_set(entry)
            self._event({"kind": "sets", "sets": sorted(catalog.SETS), "added": entry["name"], "ask": None})
            changed = []
            for record in self._run.records if self._run and self._phase == "ready" else []:
                if not record.accepted and not record.corrected:
                    disc, problems, notes = parse_panel(record.raw)
                    if disc and not problems:
                        record.disc, record.problems, record.notes = disc, [], [*record.notes, *notes]
                        changed.append(record)
            if changed:
                self._run.save()
                self._send(changed, reset=False)
                self._text = self._summary(self._run)
                self._send_changes()
                self._send_state()

    def check_showcase(self, uid: str) -> dict:
        """Compare this scan with the player's public showcase. Sends the UID to Enka.Network, so only on request."""
        if not self._run or self._phase != "ready":
            return {"error": "Finish a scan first."}
        uid = uid.strip()
        try:
            worn = showcase.discs(showcase.fetch(uid))
        except showcase.ShowcaseError as exc:
            return {"error": str(exc)}
        self.set_setting("uid", uid)
        if not worn:
            return {"error": "This showcase is empty or hidden. Add agents to it in the game and make it public."}
        with self._lock:
            result = showcase.compare(self._run.records, worn, self._run.top_only)
            for record in self._run.records:
                record.agent = None
            for agent, _, record in result["same"] + result["different"]:
                record.agent = agent
            self._run.save()
            self._send(self._run.records, reset=False)
        line = lambda agent, disc: {"agent": agent, "disc": self._describe(Record(0, None, None, RawPanel(), disc))}
        return {"same": len(result["same"]), "skipped": result["skipped"],
                "different": [line(a, d) | {"id": r.image, "scanned": self._describe(r)} for a, d, r in result["different"]],
                "missing": [line(a, d) for a, d in result["missing"]]}

    def setup(self) -> list[dict]:
        """What has to be in place before a scan. Looks only, and does not touch the game."""
        game = self.game()
        driver = driver_installed()
        return [
            {"ok": driver, "name": "Controller driver", "link": None if driver else "driver",
             "text": "ViGEmBus is installed." if driver else "ViGEmBus is missing. Install it, then check again."},
            {"ok": game["found"], "name": "Game", "link": None, "text": game["text"]},
        ]

    def check_screen(self) -> dict:
        """Look at the game once and tell whether disc storage is open in English."""
        name = "Disc storage"
        try:
            if self._phase != "ready" or not self.game()["found"]:
                raise GameLost("Start the game first.")
            self._step_aside()
            time.sleep(SETTLE)
            _, _, count = prepare(self._window, self._get_reader())
        except (GameLost, LayoutError, ScanError) as exc:
            text = str(exc) if not isinstance(exc, ScanError) else (
                "Not found. Open Storage > Drive Discs, and check that the game language above is right.")
            return {"ok": False, "name": name, "link": None, "text": text}
        finally:
            self._come_back()
        return {"ok": True, "name": name, "link": None, "text": f"Open, with {count} discs." if count else "Open."}

    def open_link(self, name: str) -> None:
        webbrowser.open(LINKS[name])

    def start(self, mode: str, top_only: bool) -> dict:
        if self._phase != "ready":
            return {"error": "A scan is already running."}
        game = self.game()
        if not self._window:
            return {"error": game["text"]}
        self._control = Control(self._paused)
        self._phase = "scan" if mode == "selected" else "count"
        self._thread = threading.Thread(target=self._work, args=(mode, bool(top_only)), daemon=True)
        self._thread.start()
        return {}

    def pause(self) -> None:
        if self._phase == "scan":
            self._control.pause("Paused.")

    def resume(self) -> None:
        with self._lock:
            if self._phase != "pause":
                return
            self._phase = "count"
        if not self._countdown("Resuming in"):
            return  # stopped: the scan thread notices by itself
        try:
            self._step_aside()
        except GameLost as exc:
            self._phase = "pause"
            self._say("Paused", str(exc))
            return
        time.sleep(SETTLE)
        self._phase = "scan"
        self._say("Scanning", "Move the mouse any time to pause.")
        self._control.resume.set()

    def stop(self) -> None:
        self._control.stop.set()

    def card(self, image: str) -> str:
        """The screenshot a disc was read from."""
        record = self._find(image)
        return data_uri(read_image(self._run.folder / record.image)[:CARD_HEIGHT], ".jpg") if record else ""

    def check(self, form: dict) -> dict:
        """Values and problems for the correction form as it stands."""
        disc = build_disc(form)
        values = iter(catalog.format_value(s.key, s.value) for s in disc.substats)
        return {"main": catalog.format_value(disc.main_key, disc.main_value),
                "subs": [next(values) if s["key"] else "" for s in form["subs"]], "problems": explain(disc)}

    def correct(self, image: str, form: dict) -> dict:
        record = self._find(image)
        if not record or self._phase != "ready":
            return {"problems": ["This disc cannot be corrected while a scan is running."]}
        disc = build_disc(form)
        if problems := explain(disc):
            return {"problems": problems}
        with self._lock:
            record.disc, record.problems, record.corrected = disc, [], True
            self._run.save()
            self._events.append({"kind": "discs", "reset": False, "discs": [self._view(record)], "pictures": {}})
            self._send_changes()
            self._text = self._summary(self._run)
            self._send_state()
        return {"problems": []}

    def import_to_fae(self) -> dict:
        """Put the export's path on the clipboard and open FAE. The user does the import there."""
        path = self._run.folder / "fae_zod.json" if self._run else None
        if not path or self._run.status != "complete" or not path.exists():
            return {"error": "Finish a scan first."}
        copied = copy_text(self._own.hwnd, str(path))
        webbrowser.open(LINKS["fae"])
        return {"copied": copied, "path": str(path)}

    def history(self) -> list[dict]:
        """Saved scans, newest first."""
        out = []
        for folder in self._folders():
            try:
                state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
                if not state["accepted"] + state["flagged"]:
                    continue
                out.append({"folder": folder.name, "when": when(folder), "discs": state["accepted"] + state["flagged"],
                            "flagged": state["flagged"], "mode": state["mode"], "complete": state["status"] == "complete",
                            "open": bool(self._run and self._run.folder == folder)})
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return out

    def open_scan(self, name: str) -> dict:
        folder = next((f for f in self._folders() if f.name == name), None)
        if not folder or self._phase != "ready":
            return {"error": "Wait until the scan has finished."}
        try:
            run = Run.load(folder)
        except (OSError, ValueError, KeyError, TypeError):
            return {"error": "This scan could not be read."}
        with self._lock:
            self._show_run(run)
            self._send_all()
            self._send_changes()
            self._send_state()
        return {}

    def add_scans(self) -> dict:
        """Copy scans over from an older version's folder. The originals stay where they are."""
        chosen = self._pick_folder()
        if not chosen:
            return {"added": 0}
        target, added = home() / "scans", 0
        for state in sorted(Path(chosen).rglob("state.json")):
            source = state.parent
            if (source / "records.json").exists() and not (target / source.name).exists():
                try:
                    Run.load(source)
                except (OSError, ValueError, KeyError, TypeError):
                    continue
                shutil.copytree(source, target / source.name)
                added += 1
        return {"added": added}

    def show_file(self, kind: str) -> dict:
        """Open the folder with one export selected."""
        if self._run:
            name = {"fae": "fae_zod", "old": "scan_data"}[kind]
            choices = [f"{name}.json"] if kind == "fae" else [f"{name}.json", f"{name}.partial.json"]
            for path in (self._run.folder / c for c in choices):
                if path.exists():
                    subprocess.Popen(f'explorer /select,"{path}"')
                    return {}
        return {"error": "Finish a scan first."}

    def open_folder(self) -> None:
        os.startfile(self._run.folder if self._run else home() / "scans")

    def calibration(self) -> dict:
        """A screenshot of the game and the four boxes to adjust on it."""
        self.game()
        if not self._window or self._phase != "ready":
            return {"error": "Game not found." if not self._window else "Wait until the scan has finished."}
        try:
            self._step_aside()
            time.sleep(SETTLE)
            frame = self._window.frame()
        except GameLost as exc:
            return {"error": str(exc)}
        finally:
            self._come_back()
        size = frame.shape[1], frame.shape[0]
        try:
            saved = Layout.for_client(size).regions
        except LayoutError:
            saved = {}
        boxes = {k: saved.get(k) or (r[0] / REF_W, r[1] / REF_H, r[2] / REF_W, r[3] / REF_H) for k, r in REGIONS.items()}
        scale = min(1.0, 1600 / size[0])
        small = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        return {"image": data_uri(small, ".jpg"), "size": size, "boxes": boxes}

    def save_calibration(self, size: list[int], boxes: dict) -> None:
        Layout(tuple(size), {k: tuple(boxes[k]) for k in REGIONS}).save()

    def reset_calibration(self, size: list[int]) -> None:
        profile_path(tuple(size)).unlink(missing_ok=True)

    # -- scanning ------------------------------------------------------------------------------------------------
    def _work(self, mode: str, top_only: bool) -> None:
        log.info("started: %s, only S-rank level 15: %s", mode, top_only)
        try:
            if mode != "selected":
                self._reset(None)
                if not self._countdown("Starting in"):
                    self._finish("Stopped", "The scan had not started yet.")
                    return
            self._step_aside()
            time.sleep(SETTLE)
            self._get_reader()
            if mode == "selected":
                self._say("Reading", "Reading the selected disc.")
                self._selected(*read_selected(self._window, self._reader))
                return
            self._phase = "scan"
            self._say("Scanning", "Move the mouse any time to pause.")
            run = scan(self._window, self._reader, mode, self._control, self._progress, top_only)
            self._reset(run)  # the finished run is re-sorted into the game's order
            self._finish(*self._summary(run), tell=not self._control.stop.is_set())
        except (ScanError, GameLost, GamepadError, LayoutError) as exc:
            log.error("%s: %s", mode, exc)
            self._finish("The scan could not run", str(exc), tell=True)
        except Exception as exc:
            log.exception("unexpected failure")
            self._finish("Something went wrong", f"{exc}. Details are in scans/scanner.log.", tell=True)

    def _countdown(self, title: str) -> bool:
        """False when Stop was pressed meanwhile."""
        try:
            for self._count in range(COUNTDOWN, 0, -1):
                self._say(title, "Hands off the mouse and keyboard.")
                if self._control.stop.wait(1):
                    return False
        finally:
            self._count = 0
        return not self._control.stop.is_set()

    def _get_reader(self):
        if self._reader is None:
            from .ocr import Reader
            self._reader = Reader(model=model_path(catalog.language))
        return self._reader

    def _selected(self, record: Record, card) -> None:
        with self._lock:
            view = self._view(record) | {"picture": "selected"}
            self._events.append({"kind": "selected", "disc": view, "picture": data_uri(cut_disc(card)),
                                 "card": data_uri(card[:CARD_HEIGHT], ".jpg")})
        if record.accepted:
            self._finish("The selected disc reads correctly", "Nothing was pressed or saved.")
        else:
            self._finish("The selected disc could not be read", "Compare it with its screenshot on the right.")

    def _progress(self, run: Run) -> None:
        with self._lock:
            self._run = run
            fresh = run.records[self._sent:]
            self._sent = len(run.records)
            if fresh:
                self._send(fresh, reset=False)
            self._send_state()

    def _paused(self, reason: str) -> None:
        self._phase = "pause"
        self._come_back()
        self._say("Paused", reason)
        if reason != "Paused.":  # not by the Pause button
            self._tell("Paused", reason)

    def _finish(self, title: str, text: str, tell: bool = False) -> None:
        self._phase = "ready"
        self._come_back()
        self._say(title, text)
        if tell:
            self._tell(title, text)

    def _tell(self, title: str, text: str) -> None:
        if self._settings["alerts"]:
            try:
                alert(self._own.hwnd, title, text)
            except (OSError, RuntimeError) as exc:
                log.info("no notification: %s", exc)

    @staticmethod
    def _summary(run: Run) -> tuple[str, str]:
        flagged = len(run.flagged)
        if run.status == "complete":
            return "All discs read", "Your file is ready for FAE."
        if run.status == "complete except flagged":
            return (f"{flagged} disc{'s need' if flagged > 1 else ' needs'} a look",
                    "Correct the marked discs to finish your FAE file.")
        if run.mode == "test" and not run.error:
            return "Test finished", "Check that the discs below are in the same order as in the game."
        return "Scan not complete", f"{run.error or ''} Do not import it into FAE: missing discs would be removed.".strip()

    def _step_aside(self) -> None:
        overlaps = self._own.overlaps(self._window)
        self._window.focus()
        if overlaps:
            self._hidden = True
            self._own.hide()

    def _come_back(self) -> None:
        if self._hidden:
            self._hidden = False
            self._own.show()

    def _close(self) -> None:
        """Let a running scan save and unplug the virtual controller before the app ends."""
        self._control.stop.set()
        if self._thread:
            self._thread.join(3)

    # -- events --------------------------------------------------------------------------------------------------
    def _say(self, title: str, text: str) -> None:
        with self._lock:
            self._text = (title, text)
            self._send_state()

    def _event(self, event: dict) -> None:
        with self._lock:
            self._events.append(event)

    def _send_state(self) -> None:
        run = self._run
        self._events.append({
            "kind": "state", "phase": self._phase, "title": self._text[0], "text": self._text[1], "count": self._count,
            "read": len(run.records) if run else 0, "flagged": len(run.flagged) if run else 0,
            "exportable": bool(run and self._phase == "ready" and run.status == "complete"),
        })

    def _reset(self, run: Run | None) -> None:
        with self._lock:
            self._run = run
            if run is None:
                self._pictures.clear()
            self._send_all()
            self._send_changes()

    def _send_all(self) -> None:
        records = self._run.records if self._run else []
        self._sent = len(records)
        self._send(records, reset=True)

    def _send(self, records: list[Record], reset: bool) -> None:
        discs, pictures = [], {}
        for record in records:
            view = self._view(record)
            discs.append(view)
            self._add_picture(pictures, view["picture"], self._run.folder / record.image)
        self._events.append({"kind": "discs", "reset": reset, "discs": discs, "pictures": pictures})

    def _add_picture(self, pictures: dict, key: str, path: Path) -> None:
        if key not in self._sent_pictures:
            self._sent_pictures.add(key)
            try:
                pictures[key] = data_uri(cut_disc(read_image(path)))
            except (OSError, cv2.error):
                log.warning("no picture for %s", path.name)

    def _send_changes(self) -> None:
        """Compare a complete scan with the complete one before it."""
        event = {"kind": "changes", "since": "", "fresh": [], "gone": [], "pictures": {}}
        before = self._run_before(self._run) if self._run and self._run.status == "complete" else None
        if before:
            left = Counter(showcase.identity(r.disc) for r in before.records)
            for record in self._run.records:
                key = showcase.identity(record.disc)
                if left[key]:
                    left[key] -= 1
                else:
                    event["fresh"].append(record.image)
            for record in before.records:
                key = showcase.identity(record.disc)
                if left[key]:
                    left[key] -= 1
                    picture = f"{record.disc.set_name}/{record.disc.rarity}"
                    self._add_picture(event["pictures"], picture, before.folder / record.image)
                    event["gone"].append(self._describe(record) | {"id": None, "picture": picture})
            event["since"] = when(before.folder)
        self._events.append(event)

    def _run_before(self, run: Run) -> Run | None:
        if run.mode != "full":
            return None
        for folder in self._folders():
            if folder.name < run.folder.name:
                try:
                    older = Run.load(folder)
                except (OSError, ValueError, KeyError, TypeError):
                    continue
                if older.status == "complete" and older.top_only == run.top_only:
                    return older
        return None

    def _view(self, record: Record) -> dict:
        disc = record.disc
        if record.image and record.image not in self._pictures:
            # Discs of one set look the same, so they share a picture. A misread disc keeps its own.
            alike = disc and not record.corrected
            self._pictures[record.image] = (f"{disc.set_name}/{disc.rarity}" if alike
                                             else f"{self._run.folder.name}/{record.image}")
        return self._describe(record) | {"picture": self._pictures.get(record.image)}

    @staticmethod
    def _describe(record: Record) -> dict:
        disc, raw = record.disc, record.raw
        view = {"id": record.image, "row": record.row, "col": record.col, "ok": record.accepted,
                "corrected": record.corrected, "problems": record.problems, "agent": record.agent}
        if not disc:
            form = readable(raw)
            named = {"name": form["set"], "slot": form["slot"]} if form["set"] else {
                "name": raw.name or "Unreadable disc", "slot": "?"}
            return view | named | {"rank": raw.level or "Level unreadable",
                           "main": {"name": raw.main.label or "?", "value": raw.main.value or "?"}, "form": form,
                           "subs": [{"name": s.label or "?", "plus": s.plus, "value": s.value or "?"} for s in raw.substats]}
        label = lambda key: catalog.STATS[key]["label"]
        return view | {
            "name": disc.set_name, "slot": disc.slot, "rank": f"{disc.rarity}-rank, level {disc.level}",
            "main": {"name": label(disc.main_key), "value": catalog.format_value(disc.main_key, disc.main_value)},
            "subs": [{"name": label(s.key), "plus": f"+{s.rolls - 1}" if s.rolls > 1 else "",
                      "value": catalog.format_value(s.key, s.value)} for s in disc.substats],
            "form": {"set": disc.set_name, "slot": disc.slot, "rarity": disc.rarity, "level": disc.level,
                     "main": disc.main_key, "subs": [{"key": s.key, "plus": s.rolls - 1} for s in disc.substats]}}

    def _find(self, image: str) -> Record | None:
        return next((r for r in self._run.records if r.image == image), None) if self._run else None

    @staticmethod
    def _folders() -> list[Path]:
        return sorted((p for p in (home() / "scans").iterdir() if p.is_dir()), reverse=True)

    def _show_run(self, run: Run) -> None:
        self._run = run
        self._pictures.clear()
        title, text = self._summary(run)
        self._text = (title, f"Scan from {when(run.folder)}. {text}")

    def _check_update(self) -> None:
        if version := newer_version():
            self._event({"kind": "update", "version": version})
        for entry in find_new_sets():
            if entry["confirmed"]:
                self._add_set(entry)
            else:
                self._new_sets[entry["number"]] = entry
                self._event({"kind": "sets", "sets": sorted(catalog.SETS), "added": None,
                             "ask": {k: entry[k] for k in ("number", "name", "key")}})

    def _load_last(self) -> None:
        """Show the newest full scan again, so it can still be corrected or exported."""
        for folder in self._folders():
            try:
                run = Run.load(folder)
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if run.mode == "full" and run.records:
                self._show_run(run)
                return
        self._text = ("Ready to scan", "Open Storage > Drive Discs in the game, sorted by highest level first.")
