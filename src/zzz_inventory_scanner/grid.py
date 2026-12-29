"""Find cards, the selected card and the scrollbar on the reference canvas."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .calibration import COL_DX, COL_X0, COLS, REGIONS, ROW_PITCH


@dataclass
class Row:
    bar_y: float  # centre of the coloured rarity bar
    cols: list[int]


def column_x(col: int) -> float:
    return COL_X0 + COL_DX * col


def find_rows(canvas: np.ndarray) -> list[Row]:
    """Rarity bars are the only full-width strips of one saturated colour on a card."""
    _, top, _, bottom = REGIONS["grid"]
    hits: list[tuple[float, int]] = []
    for col in range(COLS):
        x = round(column_x(col))
        strip = canvas[top:bottom, x - 38:x + 39]
        hsv = cv2.cvtColor(strip, cv2.COLOR_BGR2HSV)
        spread = strip.astype(np.float32).std(axis=1).max(axis=1)
        mean = hsv.reshape(hsv.shape[0], -1, 3).mean(axis=1)
        gold = (mean[:, 0] > 14) & (mean[:, 0] < 25)
        cool = (mean[:, 0] > 90) & (mean[:, 0] < 168)
        on = (spread < 14) & (mean[:, 1] > 110) & (mean[:, 2] > 110) & (gold | cool)
        start = None
        for i, value in enumerate([*on, False]):
            if value and start is None:
                start = i
            elif not value and start is not None:
                if 8 <= i - start <= 20:
                    hits.append((top + (start + i - 1) / 2, col))
                start = None
    rows: list[list[tuple[float, int]]] = []
    for hit in sorted(hits):
        if rows and hit[0] - rows[-1][0][0] < ROW_PITCH / 3:
            rows[-1].append(hit)
        else:
            rows.append([hit])
    return [Row(float(np.median([y for y, _ in r])), sorted({c for _, c in r})) for r in rows]


def _frame_colour(canvas: np.ndarray) -> np.ndarray:
    """The selection frame cycles from orange through yellow to green (hue 16 to 55 on the live screen)."""
    hsv = cv2.cvtColor(canvas, cv2.COLOR_BGR2HSV)
    return cv2.inRange(hsv, (12, 130, 105), (60, 255, 255))


def find_selected(canvas: np.ndarray) -> tuple[float, int] | None:
    """Return (bar_y, column) of the selected card, taken from its own rarity bar where that is visible."""
    found = _find_frame(canvas)
    if found is None:
        return None
    near = [r.bar_y for r in find_rows(canvas) if abs(r.bar_y - found[0]) < 30 and found[1] in r.cols]
    return (near[0], found[1]) if near else found


def _find_frame(canvas: np.ndarray) -> tuple[float, int] | None:
    """Return (bar_y, column) of the card with the coloured selection frame."""
    x0, y0, x1, y1 = REGIONS["grid"]
    mask = _frame_colour(canvas[y0:y1, x0:x1]) > 0
    best = None
    for col in range(COLS):
        x = round(column_x(col)) - x0
        # Both vertical sides of the frame, just outside the card.
        left = mask[:, max(0, x - 68):x - 57].any(axis=1)
        right = mask[:, x + 58:x + 69].any(axis=1)
        ys = np.flatnonzero(left & right)
        if len(ys) >= 60 and (best is None or len(ys) > best[0]):
            best = (len(ys), ys, col, x)
    if best is None:
        return None
    _, ys, col, x = best
    # The bottom edge sits 13 px below the bar centre, the top edge 111 px above. Only lines at the ends of the
    # frame's own sides count: artwork inside the card can be the same colour.
    lines = np.flatnonzero(mask[:, x - 30:x + 30].mean(axis=1) > 0.8)
    low = lines[(lines > ys.max() - 9) & (lines < ys.max() + 6)]
    if len(low):
        return float(y0 + low.mean() - 13), col
    top = lines[(lines > ys.min() - 6) & (lines < ys.min() + 9)]
    return (float(y0 + top.mean() + 111), col) if len(top) else None


def scrollbar(canvas: np.ndarray) -> tuple[float, float] | None:
    """Thumb (top, bottom) as fractions of the track, or None when there is no thumb."""
    x0, y0, x1, y1 = REGIONS["scrollbar"]
    column = canvas[y0 + 18:y1 - 18, x0 + 8:x0 + 13].max(axis=2).max(axis=1)
    on = np.flatnonzero(column > 90)
    if len(on) < 10:
        return None
    return float(on[0] / len(column)), float((on[-1] + 1) / len(column))
