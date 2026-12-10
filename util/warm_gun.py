from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from app_support import library_layout

import config
from util import lanes, run_reads
from util.media_files import library_videos

JOURNAL_PATTERN = "*.jsonl"
FIELDS = ("t", "event", "path")
FAVORITE_EVENTS = {"favorite": True, "unfavorite": False}
PHONE_JOURNAL = "warm-gun-journal.jsonl"
PHONES_NAME_FOR_GENAUS_FLICKS_FOLDER = "clips"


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
    parts = journal_path.replace("\\", "/").split("/")
    item = _item_of_the_reorganized_library(parts)
    if item is not None:
        filed = library_layout.place_filed_at(item)
        is_an_ai_original = (filed.stage == library_layout.ORIGINALS and filed.made_by_a_model
                             and filed.item_type == library_layout.VIDEOS)
        return lanes.enhanced_of(item) if is_an_ai_original else item
    match parts:
        case ["1_sorted", source, orient, name]:
            return lanes.upscale_of(source, orient, Path(name).stem)
        case ["non_AI", *rest] if rest:
            return config.NON_AI_DIR.joinpath(*rest)
        case ["genau", folder_named, *inside] if inside:
            return _genau_flick(lanes.genau_flicks_dir(), folder_named, inside)
        case [*_, "2_outbox", "upscaled_by_orientation", orient, source, name]:
            return _where_the_retired_outbox_moved(orient, source, name)
    named = config.LIBRARY_ROOT.joinpath(*parts)
    return named if any(named.is_relative_to(folder) for folder in lanes.upscale_folders()) else None


def _where_the_retired_outbox_moved(orient: str, source: str, name: str) -> Path | None:
    if lanes.is_genau_lane(source):
        genau = lanes.genau_delivery_dir()
        return None if genau is None else genau / name
    return lanes.kino_upscales_dir() / orient / source / name


def _genau_flick(flicks_folder: Path | None, folder_named: str, inside: list[str]) -> Path | None:
    if flicks_folder is None or folder_named not in (flicks_folder.name, PHONES_NAME_FOR_GENAUS_FLICKS_FOLDER):
        return None
    named = flicks_folder.joinpath(*inside)
    if len(inside) == 1:
        found = _flicks_by_name(flicks_folder).get(inside[0], [])
        if named not in found and len(found) == 1:
            return found[0]
    return named


def _flicks_by_name(flicks_folder: Path) -> dict[str, list[Path]]:
    def walked() -> dict[str, list[Path]]:
        found: dict[str, list[Path]] = {}
        for flick in run_reads.videos_in(flicks_folder, library_videos):
            found.setdefault(flick.name, []).append(flick)
        return found

    return run_reads.until_files_move(f"flicks by name {flicks_folder}", walked)


def _item_of_the_reorganized_library(parts: list[str]) -> Path | None:
    if config.FILING.reorganized_items is None or parts[:1] != [library_layout.ITEMS]:
        return None
    item = config.FILING.library.joinpath(*parts)
    return item if library_layout.place_filed_at(item) is not None else None


def played_video(journal_path: str) -> Path | None:
    item = _item_of_the_reorganized_library(journal_path.replace("\\", "/").split("/"))
    if item is not None:
        return item
    match journal_path.replace("\\", "/").split("/"):
        case ["1_sorted", source, orient, name]:
            return config.SORTED_DIR.joinpath(source, orient, name)
    return library_video(journal_path)
