"""A virtual Xbox 360 pad that can press the D-pad and nothing else. Needs the ViGEmBus driver."""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from pathlib import Path

DPAD = {"up": 0x1, "down": 0x2, "left": 0x4, "right": 0x8}
_OK = 0x20000000
DRIVER_URL = "https://github.com/nefarius/ViGEmBus/releases/latest"


class GamepadError(RuntimeError):
    pass


class _Report(ctypes.Structure):
    _fields_ = [("buttons", wintypes.WORD), ("lt", ctypes.c_ubyte), ("rt", ctypes.c_ubyte),
                ("lx", ctypes.c_short), ("ly", ctypes.c_short), ("rx", ctypes.c_short), ("ry", ctypes.c_short)]


def driver_installed() -> bool:
    """Ask the driver for a connection without plugging in a controller."""
    lib = _library()
    client = lib.vigem_alloc()
    try:
        if lib.vigem_connect(client) != _OK:
            return False
        lib.vigem_disconnect(client)
        return True
    finally:
        lib.vigem_free(client)


def _library() -> ctypes.CDLL:
    lib = ctypes.CDLL(str(Path(__file__).parent / "bin" / "ViGEmClient.dll"))
    pointer = ctypes.c_void_p
    for name, args, result in (
        ("vigem_alloc", [], pointer), ("vigem_connect", [pointer], ctypes.c_uint),
        ("vigem_disconnect", [pointer], None), ("vigem_free", [pointer], None),
        ("vigem_target_x360_alloc", [], pointer), ("vigem_target_add", [pointer, pointer], ctypes.c_uint),
        ("vigem_target_remove", [pointer, pointer], ctypes.c_uint), ("vigem_target_free", [pointer], None),
        ("vigem_target_x360_update", [pointer, pointer, _Report], ctypes.c_uint),
    ):
        function = getattr(lib, name)
        function.argtypes, function.restype = args, result
    return lib


class Gamepad:
    def __init__(self):
        self.lib = _library()
        self.client, self.pad = self.lib.vigem_alloc(), None
        if self.lib.vigem_connect(self.client) != _OK:
            self.lib.vigem_free(self.client)
            self.client = None
            raise GamepadError(f"The virtual controller driver (ViGEmBus) is not installed. Get it from {DRIVER_URL}")
        self.pad = self.lib.vigem_target_x360_alloc()
        if self.lib.vigem_target_add(self.client, self.pad) != _OK:
            self.lib.vigem_target_free(self.pad)
            self.pad = None
            self.close()
            raise GamepadError("Windows could not create the virtual controller.")

    def _send(self, buttons: int) -> None:
        if self.lib.vigem_target_x360_update(self.client, self.pad, _Report(buttons)) != _OK:
            raise GamepadError("The virtual controller stopped responding.")

    def tap(self, direction: str, hold: float = 0.05) -> None:
        self._send(DPAD[direction])
        try:
            time.sleep(hold)
        finally:
            self._send(0)

    def close(self) -> None:
        if self.pad:
            self.lib.vigem_target_x360_update(self.client, self.pad, _Report(0))
            self.lib.vigem_target_remove(self.client, self.pad)
            self.lib.vigem_target_free(self.pad)
            self.pad = None
        if self.client:
            self.lib.vigem_disconnect(self.client)
            self.lib.vigem_free(self.client)
            self.client = None

    def __enter__(self) -> "Gamepad":
        return self

    def __exit__(self, *_) -> None:
        self.close()
