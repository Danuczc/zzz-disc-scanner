"""Walk the storage grid one D-pad step at a time, in a snake: right along a row, down, left along the next.

Nothing is inferred from where a card sits on screen, because the game scrolls by itself. Each sideways step must move
the coloured selection frame exactly one column. Each step down must leave the row it came from directly above the new
one, which is checked by comparing the cards themselves. The list wraps around at both ends, so the ends are
recognised from the scrollbar and the selected row, never by pressing until nothing happens. Identical discs are separate steps, so both are kept.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable, Protocol

import cv2
import numpy as np

from . import grid
from .calibration import COLS, ROW_PITCH, Layout, region

log = logging.getLogger("scanner")
MAX_DISCS = 3000
TAPS = 6  # tries before the controller counts as dead
Position = tuple[float, int]  # rarity bar y, column


class ScanError(RuntimeError):
    pass


class Stopped(Exception):
    pass


class Game(Protocol):
    def frame(self) -> np.ndarray: ...
    def tap(self, direction: str) -> None: ...


@dataclass
class Evidence:
    """Why the walk believes it saw everything it was asked to see."""

    started_at_top: bool = False
    reached_bottom: bool = False
    reached_cutoff: bool = False
    rows: int = 0
    visited: int = 0
    row_checks: list[float] = field(default_factory=list)  # image difference that proved each step down
    repeated_taps: int = 0
    corrected_steps: int = 0


def text_mask(detail: np.ndarray) -> np.ndarray:
    """Bright text of the card, ignoring the disc artwork, which may animate."""
    mask = detail[48:545, 20:432].max(axis=2) > 130
    mask[:140, 235:] = False
    return mask


def same(a: np.ndarray, b: np.ndarray) -> bool:
    return np.count_nonzero(a != b) < 60


class Walker:
    def __init__(self, game: Game, layout: Layout, on_disc: Callable[[int, int, np.ndarray], None],
                 row_done: Callable[[int], bool] = lambda row: True, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic, max_seconds: float = 3600):
        self.game, self.layout, self.on_disc, self.row_done = game, layout, on_disc, row_done
        self.sleep, self.clock = sleep, clock
        self.deadline = clock() + max_seconds
        self.evidence = Evidence()
        self.selected: Position | None = None
        self.moving: str | None = None  # direction of a tap whose result has not been seen yet
        self.last_text: np.ndarray | None = None

    # -- looking -------------------------------------------------------------------------------------------------
    def look(self) -> np.ndarray:
        return self.layout.canvas(self.game.frame())

    def _settled(self) -> tuple[np.ndarray, Position]:
        """Wait until the grid and the selection frame are both still. One frame without it proves nothing."""
        end = self.clock() + 3
        before, position, quiet = self.look(), None, 0
        while self.clock() < end:
            self.sleep(0.04)
            now = self.look()
            found = grid.find_selected(now)
            still = _shift(before, now) < 1.5 and found is not None and (position is None or _at(found, position))
            quiet = quiet + 1 if still else 0
            before, position = now, found or position
            if quiet >= 2:
                return now, found
        raise ScanError("No selected disc is visible, or the grid never stopped moving.")

    # -- moving --------------------------------------------------------------------------------------------------
    def _tap(self, direction: str) -> tuple[np.ndarray, Position]:
        if self.clock() > self.deadline:
            raise ScanError("Time limit reached.")
        self.moving = direction
        self.game.tap(direction)
        self.sleep(0.06)
        result = self._settled()
        self.moving = None
        return result

    def expects(self, found: Position) -> bool:
        """May the selection be here after a pause? A tap from just before it may or may not have landed; the steps
        themselves then check columns and compare rows as usual."""
        if self.selected is None or _at(found, self.selected):
            return True
        if self.moving in ("up", "down"):
            return found[1] == self.selected[1]
        step = {"left": -1, "right": 1}.get(self.moving, 0)
        return bool(step) and _at(found, (self.selected[0], self.selected[1] + step))

    def _step(self, canvas, direction: str) -> tuple[np.ndarray, Position]:
        """Tap until something changes. The game swallows the first tap while it switches to controller mode."""
        start = self.selected
        for attempt in range(TAPS):
            now, position = self._tap(direction)
            log.debug("tap %s: %s -> %s, scrollbar %s", direction, start, position, grid.scrollbar(now))
            if not _at(position, start) or _shift(canvas, now) > 1.5 or _thumb_moved(canvas, now):
                self.selected = position
                return now, position
            self.evidence.repeated_taps += 1
            self.sleep(0.1 * (attempt + 1))
        raise ScanError("The game does not react to the virtual controller.")

    def _sideways(self, canvas, target: int) -> np.ndarray:
        """Move to a column of the current row, correcting a double step instead of trusting the tap."""
        row_y = self.selected[0]
        for _ in range(2 * COLS):
            col = self.selected[1]
            if col == target:
                return canvas
            before = canvas
            canvas, position = self._step(canvas, "right" if target > col else "left")
            if position[1] == col and _thumb_moved(before, canvas) and _row_difference(before, (row_y, col), canvas, position) < 14:
                # The game ignored the tap but scrolled the list, sometimes with a delay. Same disc, new height.
                row_y = position[0]
                self.evidence.repeated_taps += 1
                continue
            if abs(position[0] - row_y) > 12 or (position[1] > col) != (target > col):
                raise ScanError("A sideways step left the row.")
            self.evidence.corrected_steps += abs(position[1] - col) != 1
        raise ScanError(f"Could not reach column {target + 1}.")

    def _down(self, canvas) -> np.ndarray:
        """Move down exactly one row, proving that no row was skipped."""
        came_from = self.selected
        for _ in range(4):
            now, position = self._step(canvas, "down")
            difference = _row_difference(canvas, came_from, now, (position[0] - ROW_PITCH, position[1]))
            if difference < 14:
                self.evidence.row_checks.append(round(difference, 1))
                return now
            if _thumb_moved(canvas, now) and _row_difference(canvas, came_from, now, position) < 14:
                self.evidence.repeated_taps += 1  # ignored tap, but the list scrolled: still in the old row
                canvas, came_from = now, position
                continue
            # Overshot, or a sideways wrap. Go back up until the old row is selected again, then retry.
            self.evidence.corrected_steps += 1
            for _ in range(3):
                now, position = self._step(now, "up")
                if _row_difference(canvas, came_from, now, position) < 14:
                    break
            else:
                raise ScanError("A row was skipped and could not be found again.")
            canvas, came_from = now, position
        raise ScanError("The controller keeps skipping rows.")

    def _to_start(self) -> np.ndarray:
        try:
            canvas, self.selected = self._settled()
        except ScanError:
            # The game shows no selection until a controller is used. Any tap brings it back, wherever that is.
            canvas, self.selected = self._tap("up")
        for _ in range(MAX_DISCS // COLS + 5):
            if self._at_end(canvas, top=True):
                break
            canvas, _ = self._step(canvas, "up")
        else:
            raise ScanError("Could not get to the top of the disc list.")
        self.evidence.started_at_top = True
        return self._sideways(canvas, 0)

    # -- walking -------------------------------------------------------------------------------------------------
    def walk(self, max_rows: int | None = None) -> Evidence:
        canvas = self._to_start()
        row = 0
        while True:
            columns = self._columns(canvas)
            if self.selected[1] not in (0, columns - 1):
                canvas = self._sideways(canvas, columns - 1)
            order = range(columns) if self.selected[1] == 0 else range(columns - 1, -1, -1)
            for col in order:
                if self.evidence.visited >= MAX_DISCS:
                    raise ScanError(f"Stopped at the {MAX_DISCS}-disc limit.")
                canvas = self._sideways(canvas, col)
                self.on_disc(row, col, self._detail())
                self.evidence.visited += 1
            row += 1
            self.evidence.rows = row
            if not self.row_done(row - 1):
                self.evidence.reached_cutoff = True
                return self.evidence
            if row == max_rows:
                return self.evidence
            if self._at_end(canvas, top=False):
                self.evidence.reached_bottom = True
                return self.evidence
            if columns < COLS:
                raise ScanError(f"Row {row} is short but is not the last row.")
            canvas = self._down(canvas)

    def _at_end(self, canvas, top: bool) -> bool:
        """Is the selection in the very first (or last) row of the list?"""
        bar = grid.scrollbar(canvas)
        if bar is not None and (bar[0] > 0.03 if top else bar[1] < 0.97):
            return False
        rows = grid.find_rows(canvas)
        return bool(rows) and abs(rows[0 if top else -1].bar_y - self.selected[0]) < 12

    def _columns(self, canvas) -> int:
        """How many cards the selected row holds."""
        row = next((r for r in grid.find_rows(canvas) if abs(r.bar_y - self.selected[0]) < 12), None)
        if row is None or row.cols != list(range(len(row.cols))) or self.selected[1] not in row.cols:
            raise ScanError("The selected row could not be read correctly.")
        return len(row.cols)

    def _detail(self) -> np.ndarray:
        end = self.clock() + 3
        before, quiet, waited = None, 0, False
        while self.clock() < end:
            detail = region(self.look(), "detail").copy()
            text = text_mask(detail)
            quiet = quiet + 1 if before is not None and same(before, text) else 0
            before = text
            if quiet >= 2:
                if self.last_text is None or not same(self.last_text, text) or waited:
                    self.last_text = text
                    return detail
                # Unchanged from the previous disc: either a twin or a slow update. Give it time, then believe it.
                waited, quiet = True, 0
                self.sleep(0.35)
            self.sleep(0.04)
        raise ScanError("The disc details never settled.")


def _row_difference(before, old: Position, after, new: Position) -> float:
    """Compare the artwork of two rows, leaving out the columns that carry the selection frame."""
    diffs = []
    for col in range(COLS):
        if col in (old[1], new[1]):
            continue
        a, b = _art(before, old[0], col), _art(after, new[0], col)
        if a is None or b is None:
            return 255.0
        diffs.append(float(cv2.absdiff(a, b).mean()))
    return max(diffs)


def _art(canvas, bar_y: float, col: int) -> np.ndarray | None:
    x, y = round(grid.column_x(col)), round(bar_y)
    if y - 80 < 171:
        return None
    # Blur: the row may rest a pixel off after scrolling.
    return cv2.GaussianBlur(canvas[y - 75:y - 15, x - 40:x + 41], (0, 0), 2.5)


def _at(a: Position, b: Position) -> bool:
    return a[1] == b[1] and abs(a[0] - b[0]) < 12


def _thumb_moved(a: np.ndarray, b: np.ndarray) -> bool:
    """Scrolling through rows of identical discs changes nothing but the scrollbar."""
    old, new = grid.scrollbar(a), grid.scrollbar(b)
    return old is not None and new is not None and abs(old[0] - new[0]) > 0.0015


def _shift(a: np.ndarray, b: np.ndarray) -> float:
    return float(cv2.absdiff(region(a, "grid"), region(b, "grid")).mean())
