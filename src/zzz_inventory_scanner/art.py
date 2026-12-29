"""Cut the disc picture out of a card screenshot, so the app ships no game artwork and new sets work by themselves."""
from __future__ import annotations

import base64

import cv2
import numpy as np

# Outline of the disc case on the 460x675 card.
_LEFT, _TOP, _WIDTH, _HEIGHT = 266, 61, 156, 124
_OUTLINE = np.array([
    (312, 64), (317, 63.2), (355, 65), (395, 68.5), (407, 70), (415, 73.5), (419.5, 79), (419.8, 85), (412.3, 115),
    (403.6, 145), (398.6, 165), (394.6, 182.5), (386, 182.5), (376, 180.5), (325, 169.6), (275, 158.2), (269.5, 155),
    (268.2, 150), (269.5, 145), (278, 125), (287, 105), (296.5, 85), (301.3, 75), (306, 68)]) - (_LEFT, _TOP)
_SCALE, _SMOOTH = 2, 4


def _mask() -> np.ndarray:
    big = _SCALE * _SMOOTH
    mask = np.zeros((_HEIGHT * big, _WIDTH * big), np.uint8)
    cv2.fillPoly(mask, [np.round(_OUTLINE * big).astype(np.int32)], 255)
    return cv2.resize(mask, (_WIDTH * _SCALE, _HEIGHT * _SCALE), interpolation=cv2.INTER_AREA)


def cut_disc(card: np.ndarray) -> np.ndarray:
    """BGRA picture of the disc case with a transparent background."""
    part = card[_TOP:_TOP + _HEIGHT, _LEFT:_LEFT + _WIDTH]
    part = cv2.resize(part, (_WIDTH * _SCALE, _HEIGHT * _SCALE), interpolation=cv2.INTER_LANCZOS4)
    return np.dstack([part, _mask()])


def data_uri(image: np.ndarray, extension: str = ".png") -> str:
    data = cv2.imencode(extension, image)[1].tobytes()
    kind = "jpeg" if extension == ".jpg" else extension[1:]
    return f"data:image/{kind};base64,{base64.b64encode(data).decode()}"
