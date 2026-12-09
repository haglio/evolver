from __future__ import annotations

import ctypes
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Place:
    database: Path
    drive: Path

    @classmethod
    def on_this_computer(cls) -> Place | None:
        database = Path(os.environ.get("LOCALAPPDATA", "")) / "pCloud" / "data.db"
        drive = pclouds_drive()
        return cls(database, drive) if database.is_file() and drive is not None else None


_PCLOUDS_DRIVE_LABEL = "pCloud Drive"


def pclouds_drive() -> Path | None:
    for letter in "DEFGHIJKLMNOPQRSTUVWXYZ":
        label = ctypes.create_unicode_buffer(261)
        if ctypes.windll.kernel32.GetVolumeInformationW(f"{letter}:\\", label, 261, None, None, None, None, 0) \
                and label.value == _PCLOUDS_DRIVE_LABEL:
            return Path(f"{letter}:\\")
    return None


def read_only(database: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{database.as_uri()}?mode=ro&immutable=1", uri=True)
