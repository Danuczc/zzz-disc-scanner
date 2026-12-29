"""Atomic files and per-run folders."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())
    for attempt in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:  # antivirus or a viewer holding the old file briefly
            if attempt == 4:
                raise
            time.sleep(0.05 * (attempt + 1))


def home() -> Path:
    """Writable folder: next to the packaged exe when possible, otherwise Documents."""
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
    probe = base / "scans"
    try:
        probe.mkdir(exist_ok=True)
        test = probe / ".write-test"
        test.touch()
        test.unlink()
        return base
    except OSError:
        fallback = Path.home() / "Documents" / "ZZZ Inventory Scanner"
        (fallback / "scans").mkdir(parents=True, exist_ok=True)
        return fallback


DEFAULTS = {"theme": "yellow", "alerts": True, "updates": True, "top_only": True, "setup_done": False,
            "language": "en", "uid": ""}


def load_settings() -> dict:
    try:
        saved = json.loads((home() / "settings.json").read_text(encoding="utf-8"))
        return {k: saved[k] if type(saved.get(k)) is type(v) else v for k, v in DEFAULTS.items()}
    except (OSError, ValueError, AttributeError):
        return dict(DEFAULTS)


def save_settings(settings: dict) -> None:
    write_json(home() / "settings.json", settings)


def new_run() -> Path:
    stamp = time.strftime("%Y-%m-%d_%H%M%S")
    path = home() / "scans" / stamp
    number = 1
    while path.exists():
        number += 1
        path = home() / "scans" / f"{stamp}_{number}"
    (path / "crops").mkdir(parents=True)
    return path
