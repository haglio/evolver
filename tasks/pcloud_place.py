from __future__ import annotations

import ctypes
import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path


class Upload(Enum):
    NOT_PCLOUDS = auto()
    UNFINISHED = auto()
    LISTED = auto()


@dataclass(frozen=True)
class Place:
    database: Path
    drive: Path

    @classmethod
    def on_this_computer(cls) -> Place | None:
        database = Path(os.environ.get("LOCALAPPDATA", "")) / "pCloud" / "data.db"
        drive = pclouds_drive() if database.is_file() else None
        return None if drive is None else cls(database, drive)

    def upload_of(self, path: Path) -> Upload:
        try:
            *folders, name = path.resolve().relative_to(self.drive.resolve()).parts
        except ValueError:
            return Upload.NOT_PCLOUDS
        with closing(read_only(self.database)) as db:
            parent: int | None = THE_TOP_OF_THE_DRIVE
            for folder in folders:
                parent = _child_folder(db, parent, folder)
                if parent is None:
                    return Upload.UNFINISHED
            listed = db.execute("select size from file where parentfolderid = ? and name = ?",
                                (parent, name)).fetchone()
            whole = listed is not None and listed[0] == path.stat().st_size
            return Upload.LISTED if whole else Upload.UNFINISHED


THE_TOP_OF_THE_DRIVE = 0


def upload_of(path: Path) -> Upload:
    place = Place.on_this_computer()
    return Upload.NOT_PCLOUDS if place is None else place.upload_of(path)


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
