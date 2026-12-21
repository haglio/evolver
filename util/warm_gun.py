from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from app_support import library_layout
from app_support.video_names import SOUND_MARK, strip_processing_suffixes

from util import lanes, run_reads

JOURNAL_PATTERN = "*.jsonl"
FIELDS = ("t", "event", "path")
FAVORITE_EVENTS = {"favorite": True, "unfavorite": False}
PHONE_JOURNAL = "warm-gun-journal.jsonl"
PHONES_FOLDER_FOR_GENAU = "genau"


@dataclass(frozen=True, order=True)
class Event:
    t: int
    event: str
    path: str


def read_journals(directories: Iterable[Path]) -> dict[str, list[Event]]:
    events: dict[str, set[Event]] = {}
    for directory in directories:
        if not directory.is_dir():
            continue
        for journal in sorted(directory.glob(JOURNAL_PATTERN)):
            found = events.setdefault(journal.name, set())
            for line in journal.read_text(encoding="utf-8").splitlines():
                event = _event(line)
                if event is not None:
                    found.add(event)
    return {name: sorted(found) for name, found in sorted(events.items())}


def _event(line: str) -> Event | None:
    try:
        record = json.loads(line)
    except json.JSONDecodeError:
        return None
    if not isinstance(record, dict):
        return None
    t, event, path = (record.get(field) for field in FIELDS)
    if isinstance(t, bool) or not isinstance(t, int | float):
        return None
    if not (isinstance(event, str) and event and isinstance(path, str) and path):
        return None
    return Event(int(t), event, path)


def library_video(journal_path: str) -> Path | None:
    items = lanes.library_items()
    named_so = _versions_by_name(items).get(_name_every_version_shares(journal_path), [])
    was_a_flick = _was_played_as_a_flick(journal_path)
    versions = [version for version in named_so if lanes.is_a_flick(version) == was_a_flick] or named_so
    enhanced = [version for version in versions if version.is_relative_to(items / library_layout.ENHANCED)]
    match enhanced or versions:
        case [only]:
            return only
    return None


def _versions_by_name(items: Path) -> dict[str, list[Path]]:
    def walked() -> dict[str, list[Path]]:
        found: dict[str, list[Path]] = {}
        for version, _filed in lanes.kept_to_play(items):
            found.setdefault(_name_every_version_shares(version), []).append(version)
        return found

    return run_reads.until_files_move(f"versions by name {items}", walked)


def _name_every_version_shares(video: str | Path) -> str:
    return strip_processing_suffixes(Path(video).stem).replace(SOUND_MARK, "").rstrip("_").lower()


def _was_played_as_a_flick(journal_path: str) -> bool:
    folders = Path(journal_path).parent.parts
    return (lanes.is_a_flick(Path(journal_path))
            or PHONES_FOLDER_FOR_GENAU in folders or lanes.genau_source() in folders)

