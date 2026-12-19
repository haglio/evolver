from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from tasks.origenerator_commands import Handed

TAKEN = Handed(done=1, no_row=0)


class FakeGallery:
    def __init__(self, answer: Handed | None = TAKEN) -> None:
        self.answer = answer
        self.records: list[tuple[Path, dict]] = []
        self.watched_totals: list[dict[Path, dict]] = []
        self.favorites: list[tuple[Path, bool]] = []

    def record(self, video: Path, record: dict) -> Handed | None:
        self.records.append((video, record))
        return self.answer

    def watched(self, totals: dict[Path, dict]) -> Handed | None:
        self.watched_totals.append(dict(totals))
        return self.answer

    def favorite(self, video: Path, is_favorite: bool) -> Handed | None:
        self.favorites.append((video, is_favorite))
        return self.answer


def a_gallery_of(path: Path, rows: list[dict]) -> Path:
    columns = sorted({"prompt_id", "output_files", *(name for row in rows for name in row)})
    conn = sqlite3.connect(path)
    conn.execute(f"CREATE TABLE generations ({', '.join(columns)})")
    for row in rows:
        conn.execute(f"INSERT INTO generations ({', '.join(row)}) VALUES "
                     f"({', '.join('?' for _ in row)})", tuple(row.values()))
    conn.commit()
    conn.close()
    return path


def kept_at(prompt_id: str, video: Path, **columns) -> dict:
    return {"prompt_id": prompt_id,
            "output_files": json.dumps([{"filename": video.name, "library_path": str(video)}]),
            **columns}

