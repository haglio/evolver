from __future__ import annotations

import shutil
from dataclasses import replace
from pathlib import Path

from app_support import library_layout, library_moves
from app_support.funscript import (
    ACTIONS,
    AT,
    BOOKMARKS,
    CHAPTERS,
    DURATION,
    METADATA,
    actions_of,
    generated_mark_of,
)
from app_support.funscript import read as read_script
from app_support.json_store import locked_update, read_json_or_empty
from app_support.video_names import strip_processing_suffixes

import config
from util import provenance
from util.media_files import kept_by_another_app, remove_empty_dirs


def script_path_for_video(video: Path) -> Path:
    kept_elsewhere = kept_by_another_app(video)
    script = None if kept_elsewhere else config.script_of(video)
    if script is None:
        raise ValueError(f"{video} is not in the video library")
    return script


def scripts_held_for(*videos: Path | None) -> list[Path]:
    held = []
    for video in filter(None, videos):
        try:
            script = script_path_for_video(video)
        except ValueError:
            continue
        if script.is_file():
            held.append(script)
    return held


def generated_mark(script: Path) -> Path | None:
    return generated_mark_of(script, scripts_tree=config.SCRIPT_LIBRARY_DIR, marks_tree=config.GENERATED_SCRIPTS_DIR)


GENERATED = "funscript_generated"


_STAGES_IN_THE_ORDER_A_VERSION_KEEPS_THE_MARK = (
    library_layout.ORIGINALS, library_layout.ENHANCED, library_layout.INBOX, library_layout.TRASH)


def record_marked_for(script: Path, filing: library_layout.Filing) -> Path | None:
    item = item_marked_for(script, filing)
    return None if item is None else filing.record_of(item)


def item_marked_for(script: Path, filing: library_layout.Filing) -> Path | None:
    filed = library_layout.place_filed_at(script)
    if filed is None:
        return None
    as_its_original = replace(filed, stage=library_layout.ORIGINALS).folder_in(
        filing.library, library_layout.ITEMS) / f"{Path(script).stem}.mp4"
    if as_its_original.exists():
        return as_its_original
    in_the_trash = library_layout.filed_again(as_its_original, stage=library_layout.TRASH)
    versions = library_moves.other_versions_of(as_its_original) or _versions_in_the_trash(in_the_trash)
    if versions:
        return min(versions, key=lambda version: (
            _STAGES_IN_THE_ORDER_A_VERSION_KEEPS_THE_MARK.index(library_layout.place_filed_at(version).stage),
            version.stem != as_its_original.stem, version.name))
    return in_the_trash if filed.stage == library_layout.TRASH else as_its_original


def _versions_in_the_trash(named_in_the_trash: Path) -> list[Path]:
    folder = named_in_the_trash.parent
    return [version for version in folder.iterdir()
            if strip_processing_suffixes(version.stem) == named_in_the_trash.stem] if folder.is_dir() else []


def move_marks_out_of_records_of_no_item(filing: library_layout.Filing) -> int:
    moved = 0
    for stage in (library_layout.ORIGINALS, library_layout.TRASH):
        for folder, _, names in Path(filing.records, stage, library_layout.VIDEOS).walk():
            place = library_layout.place_filed_at(folder / "any record")
            if place is None:
                continue
            items = place.folder_in(filing.library, library_layout.ITEMS)
            kept = {item.stem for item in items.iterdir()} if items.is_dir() else set()
            for name in names:
                stem = Path(name).stem
                if name.endswith(".json") and stem not in kept:
                    moved += _moved_into_the_record_of_its_item(folder / name, items / f"{stem}.mp4", filing)
    return moved


def _moved_into_the_record_of_its_item(orphan: Path, named_as_its_item: Path, filing: library_layout.Filing) -> bool:
    if read_json_or_empty(orphan).get(GENERATED) is not True:
        return False
    home = record_marked_for(library_layout.funscript_of(named_as_its_item), filing)
    if home is None or home == orphan:
        return False
    locked_update(home, lambda remembered: {**remembered, GENERATED: True})
    if not locked_update(orphan, _all_but_the_mark):
        orphan.unlink()
    return True


def _record_marked_in_a_reorganized_library(script: Path) -> Path | None:
    return record_marked_for(script, config.FILING)


def mark_generated(script: Path) -> None:
    record = _record_marked_in_a_reorganized_library(script)
    if record is not None:
        locked_update(record, lambda remembered: {**remembered, GENERATED: True})
        return
    mark = generated_mark(script)
    if mark is not None:
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.touch()


def is_marked_generated(script: Path) -> bool:
    record = _record_marked_in_a_reorganized_library(script)
    if record is not None:
        return read_json_or_empty(record).get(GENERATED) is True
    mark = generated_mark(script)
    return mark is not None and mark.exists()


def written_by_no_person(script: Path, *, origenerator_scripts: Path) -> bool:
    return script.is_relative_to(origenerator_scripts) or is_marked_generated(script)


def made_by_goblinscript(script: Path) -> bool:
    metadata = read_script(script).get(METADATA)
    return isinstance(metadata, dict) and str(metadata.get("creator") or "").startswith("GoblinScript")


def written_by_a_person(script: Path) -> bool:
    return not (made_by_goblinscript(script)
                or written_by_no_person(script, origenerator_scripts=config.ORIGENERATOR_SCRIPTS_DIR))


def copy_mark(script: Path, copied_to: Path) -> None:
    if is_marked_generated(script):
        mark_generated(copied_to)


def copy_script(script: Path, copied_to: Path) -> None:
    copied_to.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(script, copied_to)
    copy_mark(script, copied_to)


def carry_mark(script: Path, moved_to: Path) -> None:
    record = _record_marked_in_a_reorganized_library(script)
    if record is not None and record == _record_marked_in_a_reorganized_library(moved_to):
        return
    copy_mark(script, moved_to)
    drop_mark(script)


def _all_but_the_mark(remembered: dict) -> dict | None:
    return {key: value for key, value in remembered.items() if key != GENERATED} if GENERATED in remembered else None


def drop_mark(script: Path) -> None:
    record = _record_marked_in_a_reorganized_library(script)
    if record is not None:
        if record.is_file():
            locked_update(record, _all_but_the_mark)
        return
    mark = generated_mark(script)
    if mark is not None:
        mark.unlink(missing_ok=True)


def delete_script(script: Path) -> None:
    script.unlink()
    drop_mark(script)


def remove_empty_mark_folders() -> None:
    remove_empty_dirs(config.GENERATED_SCRIPTS_DIR)


def trim(script: dict, start_seconds: float, duration_seconds: float) -> dict:
    start_ms = round(start_seconds * 1000)
    end_ms = start_ms + round(duration_seconds * 1000)
    source = sorted(actions_of(script), key=lambda action: action[AT])

    inside = [action for action in source if start_ms <= action[AT] <= end_ms]
    before = [action for action in source if action[AT] < start_ms]
    if before and (not inside or inside[0][AT] != start_ms):
        inside.insert(0, {**before[-1], AT: start_ms})

    actions = [{**action, AT: action[AT] - start_ms} for action in inside]
    trimmed = {**script, ACTIONS: actions}

    metadata = script.get(METADATA)
    if isinstance(metadata, dict):
        trimmed[METADATA] = _retime_metadata(metadata, duration_seconds)
    return trimmed


def place(script: dict, start_seconds: float, duration_seconds: float) -> dict:
    start_ms = round(start_seconds * 1000)
    actions = [
        {**action, AT: action[AT] + start_ms}
        for action in sorted(actions_of(script), key=lambda action: action[AT])
    ]
    placed = {**script, ACTIONS: actions}

    metadata = script.get(METADATA)
    if isinstance(metadata, dict):
        placed[METADATA] = _retime_metadata(metadata, duration_seconds)
    return placed


def stamped_in_its_own_metadata(script: dict, act: str) -> dict:
    metadata = script.get(METADATA)
    metadata = metadata if isinstance(metadata, dict) else {}
    return {**script, METADATA: provenance.recorded(metadata, act, provenance.by_evolver())}


def _retime_metadata(metadata: dict, duration_seconds: float) -> dict:
    retimed = dict(metadata)
    if DURATION in retimed:
        retimed[DURATION] = int(duration_seconds)
    for absolute in (BOOKMARKS, CHAPTERS):
        if absolute in retimed:
            retimed[absolute] = []
    return retimed
