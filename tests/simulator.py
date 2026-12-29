"""A fake storage screen with its own clock. Like the game, it scrolls by itself when the selection nears an edge."""
import cv2
import numpy as np

from zzz_inventory_scanner.calibration import COL_DX, COL_X0, COLS, REF_H, REF_W, REGIONS, ROW_PITCH

GOLD, YELLOW = (0, 181, 255), (0, 213, 229)
FIRST_BAR = 323


class Sim:
    def __init__(self, contents, size=(REF_W, REF_H), update_delay=0.0, glide=0.0, selected=0, wraps=False):
        self.contents, self.size = contents, size
        self.update_delay, self.glide, self.wraps = update_delay, glide, wraps
        self.now = 0.0
        self.selected = selected
        self.shown, self.pending = contents[selected] if contents else None, None
        self.offset = self.target = 0.0
        self.taps = []
        self.faults = {}  # tap number -> how many moves that tap really makes
        self.dead_from = None
        self.scrolls = set()  # taps that are ignored, while the list scrolls down a row by itself
        self.hidden = False  # no selection frame until the first tap
        self.pulse = False
        self._scroll()
        self.offset = self.target

    @property
    def rows(self):
        return -(-len(self.contents) // COLS)

    @property
    def max_offset(self):
        return max(0.0, (self.rows - 4) * ROW_PITCH)

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        if self.pending and self.now >= self.pending[0]:
            self.shown, self.pending = self.pending[1], None
        if self.glide:
            step = min(abs(self.target - self.offset), self.glide * seconds)
            self.offset += np.sign(self.target - self.offset) * step
        else:
            self.offset = self.target

    def tap(self, direction):
        self.taps.append(direction)
        if len(self.taps) in self.scrolls:
            self.target = float(np.clip(self.target + ROW_PITCH, 0, self.max_offset))
            return
        self.hidden = False
        if self.dead_from is not None and len(self.taps) >= self.dead_from:
            return
        if len(self.taps) == 1:
            return  # the first press only switches the game to controller mode
        for _ in range(self.faults.get(len(self.taps), 1)):
            row, col = divmod(self.selected, COLS)
            if self.wraps and direction in ("left", "right"):
                self.selected = int(np.clip(self.selected + (1 if direction == "right" else -1), 0,
                                            len(self.contents) - 1))
                continue
            row = (row + {"down": 1, "up": -1}.get(direction, 0)) % self.rows  # the real list wraps
            col += {"right": 1, "left": -1}.get(direction, 0)
            if 0 <= row < self.rows and 0 <= col < COLS:
                if direction in ("up", "down"):
                    self.selected = min(row * COLS + col, len(self.contents) - 1)
                elif row * COLS + col < len(self.contents):
                    self.selected = row * COLS + col
        self.pending = (self.now + self.update_delay, self.contents[self.selected])
        self._scroll()

    def _frame_colour(self):
        if not self.pulse:
            return YELLOW
        hue = 16 + 39 * abs(1 - self.now % 2)  # orange to green and back, as in the game
        return cv2.cvtColor(np.uint8([[[hue, 220, 200]]]), cv2.COLOR_HSV2BGR)[0, 0].tolist()

    def _scroll(self):
        screen_row = self.selected // COLS - round(self.target / ROW_PITCH)
        if screen_row >= 3:
            self.target += (screen_row - 2) * ROW_PITCH
        elif screen_row < 1:
            self.target += (screen_row - 1) * ROW_PITCH
        self.target = float(np.clip(self.target, 0, self.max_offset))

    def frame(self):
        img = np.zeros((REF_H, REF_W, 3), np.uint8)
        x0, y0, x1, y1 = REGIONS["grid"]
        for index, content in enumerate(self.contents):
            bar = round(FIRST_BAR + index // COLS * ROW_PITCH - self.offset)
            if not y0 - 150 < bar < y1 + 150:
                continue
            x = round(COL_X0 + index % COLS * COL_DX)
            art = np.random.default_rng(content).integers(0, 255, (3, 3, 3), dtype=np.uint8)
            top = bar - 90
            tile = cv2.resize(art, (100, 78), interpolation=cv2.INTER_NEAREST)
            a, b = max(top, 0), min(top + 78, REF_H)
            if a < b:
                img[a:b, x - 50:x + 50] = tile[a - top:b - top]
            cv2.rectangle(img, (x - 55, bar - 6), (x + 55, bar + 6), GOLD, -1)
            if index == self.selected and not self.hidden and not (self.pulse and self.now % 1 < 0.3):
                cv2.rectangle(img, (x - 62, bar - 111), (x + 62, bar + 13), self._frame_colour(), 6)
        clean = np.zeros_like(img)
        clean[y0:y1, x0:x1] = img[y0:y1, x0:x1]
        if self.max_offset:
            a, _, c, d = REGIONS["scrollbar"]
            top, track = REGIONS["scrollbar"][1] + 18, d - 18 - REGIONS["scrollbar"][1] - 18
            size = track * 4 / self.rows
            start = top + (track - size) * self.offset / self.max_offset
            clean[round(start):round(start + size), a + 7:c - 7] = 128
        if self.shown is not None:
            detail = clean[REGIONS["detail"][1]:REGIONS["detail"][3], REGIONS["detail"][0]:REGIONS["detail"][2]]
            pattern = np.random.default_rng(1000 + self.shown).random((8, 60)) > 0.5
            detail[250:410, 30:430] = cv2.resize(pattern.astype(np.uint8) * 255, (400, 160),
                                                 interpolation=cv2.INTER_NEAREST)[..., None]
            detail[600:640, 0:8], detail[600:640, 8:16] = self.shown % 256, self.shown // 256
        if self.size != (REF_W, REF_H):
            clean = cv2.resize(clean, self.size, interpolation=cv2.INTER_AREA)
        return clean


def content_of(detail):
    return int(detail[620, 4, 0]) + 256 * int(detail[620, 12, 0])
