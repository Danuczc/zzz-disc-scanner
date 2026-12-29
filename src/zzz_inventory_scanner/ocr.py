"""Read the detail card field by field with RapidOCR (PP-OCRv4 models, bundled with the package)."""
from __future__ import annotations

import re
from pathlib import Path

import cv2
import numpy as np

from .calibration import region
from .models import RawPanel, RawStat

# Rectangles inside the 460x675 detail region.
NAME_X = (15, 262)
NAME_LINES = ((59, 90), (87, 118))
NAME_SECOND = (92, 104)  # a second line crosses these rows; the slot badge under a one-line name starts lower
LEVEL = (70, 188, 215, 224)
SUB_HEADER = (30, 318, 200, 348)
MAIN_Y, SUB_Y, SUB_STEP, ROW_HALF = 294, 373, 51.3, 17
LABEL_X, VALUE_X = (30, 335), (335, 432)  # "Anomaly Proficiency +2" ends near 320


class Reader:
    def __init__(self, threads: int = 4, model: Path | None = None):
        from rapidocr_onnxruntime import RapidOCR

        extra = {"rec_model_path": str(model)} if model else {}
        self.engine = RapidOCR(intra_op_num_threads=threads, inter_op_num_threads=1, **extra)

    def lines(self, image: np.ndarray, scale: float = 2.0) -> list[str]:
        """Detect and read text lines, top to bottom."""
        big = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        result, _ = self.engine(big, use_cls=False)
        found = sorted(result or [], key=lambda r: (min(p[1] for p in r[0]) // (18 * scale), r[0][0][0]))
        return [text for _, text, _ in found]

    def read_batch(self, images: list[np.ndarray | None]) -> list[str]:
        """Recognise already isolated single lines."""
        real = [i for i in images if i is not None]
        if not real:
            return ["" for _ in images]
        texts, _ = self.engine.text_rec(real)
        found = iter(t[0].strip() for t in texts)
        return [next(found) if i is not None else "" for i in images]

    def title(self, canvas: np.ndarray) -> str:
        return " ".join(self.lines(region(canvas, "title"), 1.0))

    def panel(self, detail: np.ndarray, scale: float = 2.0) -> RawPanel:
        crops = [_line(detail, LEVEL, scale), _line(detail, SUB_HEADER, scale, floor=70)]
        rows = [MAIN_Y] + [SUB_Y + SUB_STEP * i for i in range(4)]
        orange: list[bool] = []
        for y in rows:
            top, bottom = round(y - ROW_HALF), round(y + ROW_HALF)
            label = detail[top:bottom, LABEL_X[0]:LABEL_X[1]]
            mask = _orange(label)
            columns = np.flatnonzero(mask.sum(axis=0) > 1)
            has_plus = len(columns) >= 6
            orange.append(has_plus)
            if has_plus:
                start = max(0, columns[0] - 5)
                plus = _line(label, (start, 0, min(label.shape[1], columns[-1] + 8), label.shape[0]), scale)
                label = label[:, :start]
            else:
                plus = None
            crops += [_line(label, (0, 0, label.shape[1], label.shape[0]), scale), plus,
                      _line(detail, (VALUE_X[0], top, VALUE_X[1], bottom), scale)]
        crops += _name_lines(detail, scale)
        texts = self.read_batch(crops)
        stats = []
        for i, has_plus in enumerate(orange):
            label, plus, value = texts[2 + i * 3:5 + i * 3]
            if i and re.sub("[^a-z]", "", label.lower()).startswith("seteff"):
                break  # fewer than four substats: the next heading has moved up
            stats.append(RawStat(label, plus or ("?" if has_plus else ""), value))
        name = " ".join(t for t in texts[-2:] if t)
        return RawPanel(name, texts[0], texts[1], stats[0], [s for s in stats[1:] if s.label or s.value])


def _name_lines(detail: np.ndarray, scale: float) -> list[np.ndarray | None]:
    """The white set name without the artwork behind it, as one or two lines."""
    area = detail[:, NAME_X[0]:NAME_X[1]].copy()
    area[area.min(axis=2) < 140] = 0
    second = (area[NAME_SECOND[0]:NAME_SECOND[1]].max(axis=2) > 200).sum() > 25
    out = []
    for i, (top, bottom) in enumerate(NAME_LINES):
        out.append(_line(area, (0, top, area.shape[1], bottom), scale) if i == 0 or second else None)
    return out


def _orange(image: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    return cv2.inRange(hsv, (8, 130, 150), (25, 255, 255)) > 0


def _line(image: np.ndarray, rect, scale: float, floor: int = 120) -> np.ndarray | None:
    """Trim a rectangle to its bright text. None when the rectangle is empty."""
    x0, y0, x1, y1 = rect
    crop = image[y0:y1, x0:x1]
    bright = crop.max(axis=2) > floor
    columns, lines = np.flatnonzero(bright.sum(axis=0) > 0), np.flatnonzero(bright.sum(axis=1) > 0)
    if len(columns) < 5 or len(lines) < 5:
        return None
    crop = crop[max(0, lines[0] - 5):lines[-1] + 6, max(0, columns[0] - 6):columns[-1] + 7]
    return cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)


def parse_count(title: str) -> int | None:
    """The owned count from 'Drive Disc Storage [ 121/3000 ]'."""
    match = re.search(r"(\d+)\s*/\s*(\d{3,5})", title)
    return int(match.group(1)) if match else None


def is_storage_title(title: str) -> bool:
    return "discstorage" in re.sub(r"[^a-z]", "", title.lower())
