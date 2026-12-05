from __future__ import annotations

import ctypes
import time


def started_at() -> float:
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetTickCount64.restype = ctypes.c_ulonglong
    return time.time() - kernel32.GetTickCount64() / 1000.0
