"""Where things are on the storage screen.

All analysis happens on a 1920x1080 reference canvas. A 16:9 client is just resized onto it. Any other shape is
refused until the user draws the four regions, and each region is then resampled onto its reference rectangle.
Reference numbers were measured on the live 3.4 storage screen at 1920x1080 on 2026-12-28.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .storage import home, write_json

REF_W, REF_H = 1920, 1080
Rect = tuple[int, int, int, int]  # x0, y0, x1, y1

REGIONS: dict[str, Rect] = {
    "title": (60, 115, 700, 165),
    "grid": (90, 171, 1325, 898),
    "scrollbar": (1355, 215, 1376, 888),
    "detail": (1395, 215, 1855, 890),
}

COLS = 9
COL_X0, COL_DX = 166.4, 135.2
ROW_PITCH = 174.4


class LayoutError(RuntimeError):
    pass


@dataclass
class Layout:
    size: tuple[int, int]  # client size the layout is valid for
    regions: dict[str, tuple[float, float, float, float]] = field(default_factory=dict)  # fractions; empty = 16:9

    @classmethod
    def for_client(cls, size: tuple[int, int]) -> "Layout":
        path = profile_path(size)
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls(size, {k: tuple(v) for k, v in data["regions"].items()})
        width, height = size
        if width < 1280 or height < 720:
            raise LayoutError(f"The game is only {width}x{height}. Use 1280x720 or larger, ideally 1920x1080.")
        if abs(width / height - 16 / 9) > 0.01:
            raise LayoutError(f"{width}x{height} is not 16:9. Set the game to 1920x1080 or 2560x1440, or use Calibrate.")
        return cls(size)

    def save(self) -> Path:
        path = profile_path(self.size)
        write_json(path, {"size": self.size, "regions": self.regions})
        return path

    def canvas(self, frame: np.ndarray) -> np.ndarray:
        if (frame.shape[1], frame.shape[0]) != tuple(self.size):
            raise LayoutError(f"The game window changed size to {frame.shape[1]}x{frame.shape[0]}. Start again.")
        if not self.regions:
            if frame.shape[:2] == (REF_H, REF_W):
                return frame
            return _resize(frame, REF_W, REF_H)
        out = np.zeros((REF_H, REF_W, 3), np.uint8)
        height, width = frame.shape[:2]
        for name, (x0, y0, x1, y1) in REGIONS.items():
            fx0, fy0, fx1, fy1 = self.regions[name]
            crop = frame[round(fy0 * height):round(fy1 * height), round(fx0 * width):round(fx1 * width)]
            out[y0:y1, x0:x1] = _resize(crop, x1 - x0, y1 - y0)
        return out


def _resize(image: np.ndarray, width: int, height: int) -> np.ndarray:
    shrink = image.shape[1] > width
    return cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA if shrink else cv2.INTER_CUBIC)


def profile_path(size: tuple[int, int]) -> Path:
    return home() / "profiles" / f"{size[0]}x{size[1]}.json"


def region(canvas: np.ndarray, name: str) -> np.ndarray:
    x0, y0, x1, y1 = REGIONS[name]
    return canvas[y0:y1, x0:x1]
