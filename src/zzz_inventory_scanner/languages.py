"""Extra text models for languages the bundled one cannot read. Fetched only when such a language is chosen."""
from __future__ import annotations

import hashlib
import logging
import os
import urllib.request
from pathlib import Path
from typing import Callable

from .catalog import LANGUAGES
from .storage import home

log = logging.getLogger("scanner")
_SOURCE = "https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5/rec/{}_PP-OCRv5_rec_mobile.onnx"
MODELS = {  # size in bytes and SHA-256, as published in RapidOCR's own model list
    "ch": (16631306, "5825fc7ebf84ae7a412be049820b4d86d77620f204a041697b0494669b1742c5"),
    "korean": (13488748, "cd6e2ea50f6943ca7271eb8c56a877a5a90720b7047fe9c41a2e541a25773c9b"),
    "latin": (7904513, "b20bd37c168a570f583afbc8cd7925603890efbcdc000a59e22c269d160b5f5a"),
    "eslav": (7911802, "08705d6721849b1347d26187f15a5e362c431963a2a62bfff4feac578c489aab"),
    "th": (7915294, "de541dd83161c241ff426f7ecfd602a0ba77d686cf3ab9a6c255ea82fd08006e"),
}


class ModelError(RuntimeError):
    pass


def model_path(language: str) -> Path | None:
    """Where the model for this language belongs. None when the bundled one is enough."""
    model = LANGUAGES[language]["model"]
    return home() / "models" / f"{model}.onnx" if model else None


def ready(language: str) -> bool:
    path = model_path(language)
    return path is None or (path.exists() and path.stat().st_size == MODELS[path.stem][0])


def fetch_model(language: str, progress: Callable[[int], None] = lambda _: None) -> None:
    """Download the model for a language and keep it only if it is exactly the expected file."""
    if ready(language):
        return
    path = model_path(language)
    size, digest = MODELS[path.stem]
    request = urllib.request.Request(_SOURCE.format(path.stem), headers={"User-Agent": "zzz-disc-scanner"})
    data, shown = bytearray(), -1
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:
            while len(data) <= size and (part := answer.read(1 << 17)):
                data += part
                if (percent := len(data) * 100 // size) != shown:
                    shown = percent
                    progress(percent)
    except OSError as exc:
        raise ModelError("The download did not work. Check your internet connection and try again.") from exc
    if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
        raise ModelError("The download was damaged or is not the expected file. Nothing was installed.")
    path.parent.mkdir(exist_ok=True)
    part = path.with_suffix(".part")
    part.write_bytes(data)
    os.replace(part, path)
    log.info("installed text model %s", path.stem)
