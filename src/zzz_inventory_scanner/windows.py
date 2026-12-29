"""Window lookup, screen capture and the hand watch. No process memory, hooks or injected code."""
from __future__ import annotations

import ctypes
import logging
import threading
import time
import winreg
import winsound
from ctypes import wintypes
from typing import Callable

import mss
import numpy as np

log = logging.getLogger("scanner")
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

HWND = wintypes.HWND
user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [wintypes.POINT], HWND
user32.GetAncestor.argtypes, user32.GetAncestor.restype = [HWND, wintypes.UINT], HWND
user32.GetForegroundWindow.restype = HWND
user32.SetForegroundWindow.argtypes = [HWND]
user32.GetClientRect.argtypes = user32.GetWindowRect.argtypes = [HWND, ctypes.POINTER(wintypes.RECT)]
user32.OpenClipboard.argtypes = [HWND]
user32.SetClipboardData.argtypes, user32.SetClipboardData.restype = [wintypes.UINT, wintypes.HANDLE], wintypes.HANDLE
kernel32.GlobalAlloc.argtypes, kernel32.GlobalAlloc.restype = [wintypes.UINT, ctypes.c_size_t], wintypes.HGLOBAL
kernel32.GlobalLock.argtypes, kernel32.GlobalLock.restype = [wintypes.HGLOBAL], ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
user32.SendMessageW.argtypes = [HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SendMessageW.restype = ctypes.c_ssize_t
user32.LoadIconW.argtypes, user32.LoadIconW.restype = [wintypes.HINSTANCE, wintypes.LPCWSTR], wintypes.HICON
user32.MonitorFromWindow.argtypes, user32.MonitorFromWindow.restype = [HWND, wintypes.DWORD], wintypes.HMONITOR
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
user32.ShowWindow.argtypes = [HWND, ctypes.c_int]
user32.SetWindowPos.argtypes = [HWND, HWND, *[ctypes.c_int] * 4, wintypes.UINT]
user32.MessageBoxW.argtypes = [HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
user32.ClientToScreen.argtypes = [HWND, ctypes.POINTER(wintypes.POINT)]
user32.GetWindowThreadProcessId.argtypes = [HWND, ctypes.POINTER(wintypes.DWORD)]
for _name in ("IsWindow", "IsIconic", "IsWindowVisible", "GetDpiForWindow"):
    getattr(user32, _name).argtypes = [HWND]
user32.GetWindowTextW.argtypes = user32.GetClassNameW.argtypes = [HWND, wintypes.LPWSTR, ctypes.c_int]
user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]

class GameLost(RuntimeError):
    """Input must not continue: focus, geometry or an overlay got in the way."""


def enable_dpi_awareness() -> None:
    if not user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):  # per monitor v2
        user32.SetProcessDPIAware()


def _text(function, hwnd) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    function(hwnd, buffer, 256)
    return buffer.value


def list_windows() -> list["GameWindow"]:
    """Windows titled like the game, the real Unity window first."""
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        title = _text(user32.GetWindowTextW, hwnd)
        if user32.IsWindowVisible(hwnd) and title.replace(" ", "").lower() == "zenlesszonezero":
            found.append(GameWindow(hwnd, title, _text(user32.GetClassNameW, hwnd)))
        return True

    user32.EnumWindows(visit, 0)
    return sorted(found, key=lambda w: w.class_name != "UnityWndClass")


class GameWindow:
    def __init__(self, hwnd: int, title: str, class_name: str):
        self.hwnd, self.title, self.class_name = hwnd, title, class_name
        self.size: tuple[int, int] | None = None

    def rect(self) -> tuple[int, int, int, int]:
        """Client area as desktop left, top, width, height. Left/top can be negative on other monitors."""
        if not user32.IsWindow(self.hwnd):
            raise GameLost("The game window is gone.")
        if user32.IsIconic(self.hwnd):
            raise GameLost("The game is minimised.")
        box, origin = wintypes.RECT(), wintypes.POINT()
        user32.GetClientRect(self.hwnd, ctypes.byref(box))
        user32.ClientToScreen(self.hwnd, ctypes.byref(origin))
        return origin.x, origin.y, box.right, box.bottom

    def dpi(self) -> int:
        return user32.GetDpiForWindow(self.hwnd)

    def covered(self) -> bool:
        """True when another window sits over the grid or the detail card."""
        left, top, width, height = self.rect()
        points = [(fx, fy) for fx in (0.08, 0.35, 0.65, 0.75, 0.94) for fy in (0.13, 0.3, 0.55, 0.8)]
        return any(self._owner(left + int(fx * width), top + int(fy * height)) != self.hwnd for fx, fy in points)

    @staticmethod
    def _owner(x: int, y: int):
        return user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(x, y)), 2)

    def frame(self) -> np.ndarray:
        left, top, width, height = self.rect()
        if self.covered():
            raise GameLost("Another window covers the game.")
        with mss.MSS() as screen:
            shot = screen.grab({"left": left, "top": top, "width": width, "height": height})
        return np.asarray(shot)[:, :, :3].copy()

    def focus(self) -> None:
        user32.SetForegroundWindow(self.hwnd)
        deadline = time.monotonic() + 3
        while user32.GetForegroundWindow() != self.hwnd:
            if time.monotonic() > deadline:
                raise GameLost("Windows did not bring the game to the front. Click the game, then resume.")
            time.sleep(0.05)
        self.size = self.rect()[2:]

    def guard(self) -> None:
        if user32.GetForegroundWindow() != self.hwnd:
            raise GameLost("The game lost focus.")
        if self.size and self.rect()[2:] != self.size:
            raise GameLost("The game window was resized.")


class OwnWindow:
    """The scanner's own window: steps aside for the game and comes back."""

    def __init__(self, hwnd: int, redraw: Callable[[], None] = lambda: None):
        self.hwnd, self.redraw = hwnd, redraw
        dark = ctypes.c_int(1)  # DWMWA_USE_IMMERSIVE_DARK_MODE
        ctypes.windll.dwmapi.DwmSetWindowAttribute(HWND(hwnd), 20, ctypes.byref(dark), 4)

    def center(self) -> None:
        """Place the window in the middle of its screen, clear of the taskbar and never larger than the space there."""
        box, area = wintypes.RECT(), (wintypes.DWORD * 10)(40)  # MONITORINFO: size, monitor, work area, flags
        user32.GetWindowRect(self.hwnd, ctypes.byref(box))
        user32.GetMonitorInfoW(user32.MonitorFromWindow(self.hwnd, 2), area)
        left, top, right, bottom = (ctypes.c_long(v).value for v in area[5:9])
        width, height = min(box.right - box.left, right - left), min(box.bottom - box.top, bottom - top)
        user32.SetWindowPos(self.hwnd, None, left + (right - left - width) // 2, top + (bottom - top - height) // 2,
                            width, height, 0x0004 | 0x0010)

    def overlaps(self, game: GameWindow) -> bool:
        left, top, width, height = game.rect()
        box = wintypes.RECT()
        user32.GetWindowRect(self.hwnd, ctypes.byref(box))
        return box.left < left + width and box.right > left and box.top < top + height and box.bottom > top

    def hide(self) -> None:
        user32.ShowWindow(self.hwnd, 6)  # SW_MINIMIZE

    def show(self) -> None:
        if user32.IsIconic(self.hwnd):
            user32.ShowWindow(self.hwnd, 9)  # SW_RESTORE
            self.redraw()
        for place in (-1, -2):  # topmost, then normal again: puts it above the game without keeping it there
            user32.SetWindowPos(self.hwnd, HWND(place), 0, 0, 0, 0, 0x0003 | 0x0010)
        user32.SetForegroundWindow(self.hwnd)


class _NotifyIcon(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", HWND), ("uID", wintypes.UINT), ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON), ("szTip", wintypes.WCHAR * 128),
                ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD), ("szInfo", wintypes.WCHAR * 256),
                ("uTimeout", wintypes.UINT), ("szInfoTitle", wintypes.WCHAR * 64), ("dwInfoFlags", wintypes.DWORD),
                ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wintypes.HICON)]


def alert(hwnd: int, title: str, text: str) -> None:
    """Sound plus a Windows notification. The tray icon it needs goes away again after a few seconds."""
    winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS | winsound.SND_ASYNC)
    shell = ctypes.windll.shell32
    icon = _NotifyIcon(cbSize=ctypes.sizeof(_NotifyIcon), hWnd=hwnd, uID=1, uFlags=0x2 | 0x4 | 0x10,  # icon, tip, info
                       hIcon=user32.SendMessageW(hwnd, 0x7F, 0, 0) or user32.LoadIconW(None, ctypes.cast(32512, wintypes.LPCWSTR)),
                       szTip="ZZZ Drive Disc Scanner", szInfoTitle=title[:63], szInfo=text[:255], dwInfoFlags=0x4 | 0x10)
    shell.Shell_NotifyIconW(0, ctypes.byref(icon))
    timer = threading.Timer(8, shell.Shell_NotifyIconW, (2, ctypes.byref(icon)))
    timer.daemon = True
    timer.start()


def copy_text(hwnd: int, text: str) -> bool:
    data = (text + "\0").encode("utf-16-le")
    for _ in range(10):  # another program may hold the clipboard for a moment
        if user32.OpenClipboard(hwnd):
            break
        time.sleep(0.03)
    else:
        return False
    try:
        user32.EmptyClipboard()
        handle = kernel32.GlobalAlloc(0x2, len(data))
        ctypes.memmove(kernel32.GlobalLock(handle), data, len(data))
        kernel32.GlobalUnlock(handle)
        return bool(user32.SetClipboardData(13, handle))  # CF_UNICODETEXT
    finally:
        user32.CloseClipboard()


def webview2_installed() -> bool:
    """The Edge engine that draws the window. Part of Windows 11 and nearly every Windows 10."""
    key = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for root, prefix in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node"), (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE"),
                         (winreg.HKEY_CURRENT_USER, "Software")):
        try:
            with winreg.OpenKey(root, f"{prefix}\\{key}") as handle:
                if winreg.QueryValueEx(handle, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            pass
    return False


def message(text: str) -> None:
    user32.MessageBoxW(None, text, "ZZZ Drive Disc Scanner", 0x10)


def cursor() -> tuple[int, int]:
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


class _LastInput(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("tick", wintypes.DWORD)]


def last_input() -> int:
    """When Windows last saw the real mouse or keyboard. A controller, real or virtual, does not count."""
    info = _LastInput(ctypes.sizeof(_LastInput))
    user32.GetLastInputInfo(ctypes.byref(info))
    return info.tick


class HandWatch:
    """Notices a hand on the mouse or keyboard.

    The cursor alone is not enough: the game may hold it in place while a controller is in use. Windows hides key presses
    from a normal program while a game running as administrator has focus, but it still says when the last input was.
    A single cursor jump is ignored, since the game may place the cursor. Input that leaves the cursor in place has to be
    steady, since some mice report tiny movements now and then while they lie still."""

    def __init__(self, read: Callable[[], tuple[int, int]] = cursor, clock: Callable[[], float] = time.monotonic,
                 touched: Callable[[], int] = last_input):
        self.read, self.clock, self.touched = read, clock, touched
        self.reset()

    def reset(self) -> None:
        self.last, self.tick = self.read(), self.touched()
        self.moves: list[float] = []
        self.inputs: list[float] = []

    def noticed(self) -> bool:
        now, position, tick = self.clock(), self.read(), self.touched()
        distance = abs(position[0] - self.last[0]) + abs(position[1] - self.last[1])
        self.moves = [t for t in self.moves if now - t < 1.0] + ([now] if distance > 5 else [])
        self.inputs = [t for t in self.inputs if now - t < 1.0] + ([now] if tick != self.tick else [])
        self.last, self.tick = position, tick
        if len(self.moves) < 3 and len(self.inputs) < 6:
            return False
        log.info("hand noticed: %d cursor moves, %d inputs within a second", len(self.moves), len(self.inputs))
        return True
