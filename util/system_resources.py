from __future__ import annotations

import shutil
import time
from pathlib import Path

from app_support.computer_load import memory_status, read_computer_seconds


def measure_cpu_busy_percent(sample_seconds: float, *, read=read_computer_seconds) -> float:
    start = read()
    time.sleep(max(sample_seconds, 0.05))
    return max(0.0, min(100.0, read().busy_share_since(start) * 100.0))


def free_bytes(path: Path) -> int:
    return shutil.disk_usage(path).free


def free_gb(path: Path) -> float:
    return free_bytes(path) / (1024 ** 3)


def available_ram_gb(*, read=memory_status) -> float:
    return read().physical_free / (1024 ** 3)

