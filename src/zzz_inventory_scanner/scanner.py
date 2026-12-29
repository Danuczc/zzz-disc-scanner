"""One scan run: walk, read in the background, checkpoint, export."""
from __future__ import annotations

import json
import logging
import queue
import threading
import time
from dataclasses import asdict, fields
from pathlib import Path
from typing import Callable

import cv2

from . import __version__, catalog
from .calibration import Layout, region
from .exporters import fae_zod, legacy
from .gamepad import Gamepad, GamepadError
from .grid import find_selected
from .models import Record
from .ocr import Reader, is_storage_title, parse_count
from .storage import new_run, write_json
from .traversal import Evidence, ScanError, Stopped, Walker
from .validation import ParseError, parse_level, parse_panel
from .windows import GameLost, GameWindow, HandWatch

log = logging.getLogger("scanner")
TEST_ROWS = 4


class Run:
    """Results of a scan on disk. Exports carry '.partial' in the name unless the scan is complete."""

    def __init__(self, mode: str, folder: Path | None = None, top_only: bool = False):
        self.mode = mode
        self.top_only = top_only  # only S-rank level 15, stopping at the first lower disc
        self.folder = folder or new_run()
        self.records: list[Record] = []
        self.expected: int | None = None
        self.evidence = Evidence()
        self.finished = False
        self.error: str | None = None
        self.client: dict = {}

    @property
    def accepted(self) -> list[Record]:
        return [r for r in self.records if r.accepted]

    @property
    def flagged(self) -> list[Record]:
        return [r for r in self.records if not r.accepted]

    @property
    def status(self) -> str:
        walked_all = (
            self.mode == "full" and self.finished and not self.error and self.evidence.started_at_top
            and (self.evidence.reached_bottom or (self.top_only and self.evidence.reached_cutoff))
            and (self.evidence.reached_cutoff or self.expected == self.evidence.visited)
        )
        if walked_all:
            return "complete" if not self.flagged else "complete except flagged"
        return "partial"

    def save(self) -> None:
        write_json(self.folder / "records.json", [r.to_dict() for r in self.records])
        write_json(self.folder / "state.json", {
            "app": __version__, "data": catalog.GAME_VERSION, "mode": self.mode,
            "only_s_rank_level_15": self.top_only, "status": self.status,
            "finished": self.finished, "error": self.error, "inventory_count": self.expected,
            "accepted": len(self.accepted), "flagged": len(self.flagged), "client": self.client,
            "evidence": asdict(self.evidence),
        })
        discs = [r.disc for r in self.accepted]
        done = self.status == "complete"
        for name, data in (("scan_data", legacy.export(discs)), ("fae_zod", fae_zod.export(discs))):
            final, partial = self.folder / f"{name}.json", self.folder / f"{name}.partial.json"
            write_json(final if done else partial, data)
            if done:
                partial.unlink(missing_ok=True)

    def exports(self) -> list[Path]:
        return sorted(p for p in self.folder.glob("*.json") if p.name.startswith(("scan_data", "fae_zod")))

    @classmethod
    def load(cls, folder: Path) -> "Run":
        """Read a saved scan back, for reviewing and correcting it later."""
        state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
        run = cls(state["mode"], folder, state["only_s_rank_level_15"])
        run.records = [Record.from_dict(r) for r in json.loads((folder / "records.json").read_text(encoding="utf-8"))]
        run.expected, run.client = state["inventory_count"], state["client"]
        run.finished, run.error = state["finished"], state["error"]
        known = {f.name for f in fields(Evidence)}
        run.evidence = Evidence(**{k: v for k, v in state["evidence"].items() if k in known})
        return run


class Control:
    """Pause and stop, shared by the buttons and the mouse watch."""

    def __init__(self, notify: Callable[[str], None] = lambda _: None):
        self.stop = threading.Event()
        self.resume = threading.Event()
        self.resume.set()
        self.notify = notify

    def pause(self, reason: str = "Paused.") -> None:
        log.info("pause: %s", reason)
        self.resume.clear()
        self.notify(reason)

    def wait(self) -> None:
        """Block while paused."""
        while not self.resume.wait(0.1):
            if self.stop.is_set():
                break
        if self.stop.is_set():
            raise Stopped


class GuardedGame:
    """Pauses instead of failing when focus or an overlay interferes, then checks nothing moved."""

    def __init__(self, window: GameWindow, control: Control, pad: Gamepad, now: Callable[[], float] = time.monotonic):
        self.window, self.control, self.pad, self.now = window, control, pad, now
        self.paused = 0.0  # seconds
        self.hand = HandWatch()
        self.walker: Walker | None = None

    def clock(self) -> float:
        """Time spent scanning. Waiting limits must not run out during a pause."""
        return self.now() - self.paused

    def _retry(self, action):
        while True:
            if self.control.stop.is_set():
                raise Stopped
            if self.control.resume.is_set() and self.hand.noticed():
                self.control.pause("Paused because you used the mouse or keyboard. Press Resume or Stop.")
            if not self.control.resume.is_set():
                self._recover()
            try:
                return action()
            except GameLost as exc:
                self.control.pause(f"{exc} Press Resume to continue.")
                self._recover()

    def _recover(self) -> None:
        began = self.now()
        try:
            self._wait_for_game()
        finally:
            self.paused += self.now() - began
            log.info("paused for %.1f s", self.now() - began)

    def _wait_for_game(self) -> None:
        while True:
            self.control.wait()
            try:
                self.window.focus()
                time.sleep(0.4)
                self.hand.reset()
                if not self.walker or not self.walker.selected or self._still_selected():
                    return
                raise ScanError("The selected disc or scroll position changed while paused. Start a new scan.")
            except GameLost as exc:
                self.control.pause(f"{exc} Press Resume to try again.")

    def _still_selected(self) -> bool:
        for _ in range(15):  # the frame pulses
            found = find_selected(self.walker.layout.canvas(self.window.frame()))
            if found and self.walker.expects(found):
                return True
            time.sleep(0.1)
        return False

    def frame(self):
        return self._retry(self.window.frame)

    def tap(self, direction):
        def press():
            self.window.guard()
            self.pad.tap(direction)

        self._retry(press)


def read_detail(reader: Reader, detail, index=0, row=None, col=None) -> Record:
    """Read a card, retrying at another scale before flagging it."""
    record = None
    for scale in (2.0, 1.5, 2.6):
        raw = reader.panel(detail, scale)
        disc, problems, notes = parse_panel(raw)
        if not (raw.header.strip() if catalog.language != "en" else "stat" in raw.header.lower()):
            problems = [*problems, "the Sub-Stats heading is missing; the card is not in its normal position"]
        attempt = Record(index, row, col, raw, disc, problems, notes)
        if attempt.accepted:
            if record:
                attempt.notes.append(f"first read failed: {'; '.join(record.problems)}")
            return attempt
        record = record or attempt
    return record


def prepare(window: GameWindow, reader: Reader):
    """Check the storage screen is open. Returns layout, canvas and the owned-disc count. Sends no input."""
    frame = window.frame()
    layout = Layout.for_client((frame.shape[1], frame.shape[0]))
    title = ""
    for _ in range(3):
        canvas = layout.canvas(window.frame())
        title = reader.title(canvas)
        count = parse_count(title)
        if is_storage_title(title) or (catalog.language != "en" and count is not None and "/3000" in title.replace(" ", "")):
            return layout, canvas, count
        time.sleep(0.3)
    if "/3000" in title.replace(" ", ""):
        raise ScanError("The game's text is not in English. Choose your game language in Settings, then try again.")
    raise ScanError(f"Drive Disc storage is not on screen (expected its English title, read {title!r}).")


def read_selected(window: GameWindow, reader: Reader) -> tuple[Record, object]:
    """Preview the selected disc. No clicking or scrolling."""
    _, canvas, _ = prepare(window, reader)
    detail = region(canvas, "detail").copy()
    return read_detail(reader, detail), detail


def is_top_disc(record: Record) -> bool | None:
    """S-rank level 15? None when the level itself could not be read."""
    try:
        return parse_level(record.raw.level) == (15, "S")
    except ParseError:
        return None


def _keep_picture(window: GameWindow, layout: Layout, folder: Path) -> None:
    """Save the disc grid as it looked when a scan failed. Leaves out the rest of the screen, which shows the UID."""
    try:
        grid = region(layout.canvas(window.frame()), "grid")
        (folder / "problem.png").write_bytes(cv2.imencode(".png", grid)[1].tobytes())
    except (GameLost, RuntimeError, OSError, cv2.error) as exc:
        log.info("no picture of the problem: %s", exc)


def scan(window: GameWindow, reader: Reader, mode: str, control: Control,
         progress: Callable[[Run], None] = lambda _: None, top_only: bool = True) -> Run:
    with Gamepad() as pad:
        return _scan(window, pad, reader, mode, control, progress, top_only)


def _scan(window, pad, reader, mode, control, progress, top_only) -> Run:
    window.focus()
    time.sleep(0.6)  # also lets the game notice the new controller
    layout, _, count = prepare(window, reader)
    run = Run(mode, top_only=top_only)
    run.expected = count
    run.client = {"size": layout.size, "dpi": window.dpi(), "profile": "custom" if layout.regions else "16:9"}
    log.info("%s scan, %s, count %s, folder %s", mode, run.client, count, run.folder)

    jobs: queue.Queue = queue.Queue()
    reader_error: list[BaseException] = []
    row_tops: dict[int, dict[int, bool | None]] = {}

    def read(row, col, detail):
        record = read_detail(reader, detail, len(run.records), row, col)
        top = is_top_disc(record)
        row_tops.setdefault(row, {})[col] = top
        if top_only and top is False:
            log.info("row %d, column %d is %s: below S-rank level 15, not kept", row + 1, col + 1, record.raw.level)
            return
        record.image = f"crops/r{row + 1:03d}c{col + 1}.png"
        _, data = cv2.imencode(".png", detail)
        (run.folder / record.image).write_bytes(data.tobytes())
        run.records.append(record)
        for line in record.problems + record.notes:
            log.info("row %d, column %d: %s", row + 1, col + 1, line)
        run.save()
        progress(run)

    def work():
        while (job := jobs.get()) is not None:
            try:
                if not reader_error:
                    read(*job)
            except Exception as exc:  # surfaced to the walker below
                log.exception("reading row %d, column %d failed", job[0] + 1, job[1] + 1)
                reader_error.append(exc)
            finally:
                jobs.task_done()

    def found(row, col, detail):
        if reader_error:
            raise ScanError(f"Reading failed: {reader_error[0]}")
        jobs.put((row, col, detail))

    def row_done(row) -> bool:
        """Continue below this row? Relies on the list being sorted with S-rank level 15 first, and checks that."""
        if not top_only:
            return True
        jobs.join()
        tops = [row_tops.get(row, {})[c] for c in sorted(row_tops.get(row, {}))]
        if False not in tops:
            return True
        if True in tops[tops.index(False):]:
            raise ScanError("A lower disc comes before an S-rank level 15 disc. Sort the list by level or rarity, "
                            "highest first, or switch off Only S-rank level 15.")
        return False

    game = GuardedGame(window, control, pad)
    walker = Walker(game, layout, found, row_done, clock=game.clock)
    game.walker = walker
    run.evidence = walker.evidence
    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    try:
        if count == 0:
            walker.evidence.started_at_top = walker.evidence.reached_bottom = True
        else:
            walker.walk(TEST_ROWS if mode == "test" else None)
        run.finished = True
    except Stopped:
        run.error = "Stopped by you."
    except (ScanError, GameLost, GamepadError, ValueError, RuntimeError) as exc:
        run.error = str(exc)
        log.exception("scan ended early")
        _keep_picture(window, layout, run.folder)
    finally:
        jobs.put(None)
        worker.join()
        if reader_error and not run.error:
            run.error, run.finished = f"Reading failed: {reader_error[0]}", False
        visited = run.evidence.visited
        if run.finished and mode == "full" and not run.evidence.reached_cutoff and run.expected != visited:
            run.error = f"Visited {visited} discs but the title shows {run.expected}. A filter may be on."
        run.records.sort(key=lambda r: (r.row, r.col))  # the walk is a snake; exports follow the game's order
        for index, record in enumerate(run.records):
            record.index = index
        run.save()
        progress(run)
    log.info("%s: %d accepted, %d flagged, %s", run.status, len(run.accepted), len(run.flagged), run.error or "ok")
    return run
