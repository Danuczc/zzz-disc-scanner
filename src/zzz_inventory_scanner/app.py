"""Opens the window, plus a --scan option that runs without it."""
from __future__ import annotations

import argparse
import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import __version__, catalog
from .calibration import LayoutError
from .exporters import fae_zod, legacy
from .gamepad import GamepadError
from .scanner import Control, read_selected, scan
from .storage import home, write_json
from .traversal import ScanError
from .windows import GameLost, OwnWindow, enable_dpi_awareness, list_windows, message, webview2_installed

log = logging.getLogger("scanner")
UI = Path(__file__).parent / "ui"


def _window() -> None:
    if not webview2_installed():
        message("The Microsoft Edge WebView2 Runtime is missing. Install it from\n"
                "https://developer.microsoft.com/microsoft-edge/webview2\nand start the scanner again.")
        return
    # Edge sometimes keeps believing that a restored window is still hidden, and leaves it blank.
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = "--disable-features=CalculateNativeWinOcclusion"
    import webview

    from .session import Session

    session = Session()
    window = webview.create_window(
        "ZZZ Drive Disc Scanner", url=(UI / "index.html").as_uri(), js_api=session,
        width=1240, height=860, min_size=(900, 600), background_color="#131311")

    def ready() -> None:
        from System import Action

        def redraw() -> None:
            window.native.browser.webview.Visible = False
            window.native.browser.webview.Visible = True

        session._own = OwnWindow(window.native.Handle.ToInt64(), lambda: window.native.Invoke(Action(redraw)))
        session._own.center()
        session._pick_folder = lambda: (window.create_file_dialog(webview.FileDialog.FOLDER) or [None])[0]

    window.events.before_show += ready
    window.events.closing += session._close
    webview.start(gui="edgechromium")


def _headless(mode: str) -> int:
    """Run one job without the window. Results and errors go to the scans folder."""
    from .ocr import Reader

    windows = list_windows()
    out = home() / "scans" / "last_headless.json"
    try:
        if not windows:
            raise ScanError("Game not found.")
        if mode == "selected":
            record, _ = read_selected(windows[0], Reader())
            result = {"record": record.to_dict()}
            if record.accepted:
                result |= {"legacy": legacy.export([record.disc]), "zod": fae_zod.export([record.disc])}
        else:
            control = Control(lambda reason: (log.warning("%s", reason), control.stop.set()))
            run = scan(windows[0], Reader(), mode, control)
            result = {"folder": str(run.folder), "status": run.status, "error": run.error,
                      "accepted": len(run.accepted), "flagged": len(run.flagged), "expected": run.expected}
    except (ScanError, GameLost, GamepadError, LayoutError) as exc:
        log.error("%s", exc)
        result = {"error": str(exc)}
    write_json(out, result)
    return 1 if result.get("error") else 0


def _read_image(path: Path) -> int:
    """Read one saved card from a scan's crops folder. The release build uses this to prove that reading works."""
    from .ocr import Reader
    from .scanner import read_detail
    from .session import read_image

    record = read_detail(Reader(), read_image(path))
    write_json(home() / "scans" / "last_headless.json", {"record": record.to_dict()})
    return 0 if record.accepted else 1


def main() -> None:
    parser = argparse.ArgumentParser(prog="ZZZDiscScanner")
    parser.add_argument("--scan", choices=["selected", "test", "full"], help="run once without the window")
    parser.add_argument("--read-image", type=Path, metavar="CARD", help="read one picture from a crops folder")
    args = parser.parse_args()
    enable_dpi_awareness()
    handler = RotatingFileHandler(home() / "scans" / "scanner.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.DEBUG)
    log.info("version %s, data %s", __version__, catalog.GAME_VERSION)
    if args.scan:
        raise SystemExit(_headless(args.scan))
    if args.read_image:
        raise SystemExit(_read_image(args.read_image))
    _window()
