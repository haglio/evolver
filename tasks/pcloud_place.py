from __future__ import annotations

import ctypes
import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Place:
    database: Path
    drive: Path

    @classmethod
    def on_this_computer(cls) -> Place | None:
        database = Path(os.environ.get("LOCALAPPDATA", "")) / "pCloud" / "data.db"
        drive = pclouds_drive() if database.is_file() else None
        return None if drive is None else cls(database, drive)

    def in_the_cloud(self, path: Path) -> bool:
        try:
            *folders, name = path.resolve().relative_to(self.drive.resolve()).parts
        except ValueError:
            return True
        with closing(read_only(self.database)) as db:
            parent: int | None = THE_TOP_OF_THE_DRIVE
            for folder in folders:
                parent = _child_folder(db, parent, folder)
                if parent is None:
                    return False
            listed = db.execute("select size from file where parentfolderid = ? and name = ?",
                                (parent, name)).fetchone()
            return listed is not None and listed[0] == path.stat().st_size


THE_TOP_OF_THE_DRIVE = 0


def in_the_cloud(path: Path) -> bool:
    place = Place.on_this_computer()
    return place is None or place.in_the_cloud(path)


def _child_folder(db: sqlite3.Connection, parent: int, name: str) -> int | None:
    found = db.execute("select id from folder where parentfolderid = ? and name = ? and id != ?",
                       (parent, name, parent)).fetchone()
    return None if found is None else found[0]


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
