from __future__ import annotations

import hashlib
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
)
from app_support.funscript import read as read_script
from app_support.json_store import locked_update, read_json_or_empty

import config
from util import provenance


def script_path_for_video(video: Path) -> Path:
    script = config.FILING.script_of(video)
    if script is None:
        raise ValueError(f"{video} is not in the video library")
    return script


GENERATED = "funscript_generated"
GENERATED_AS = "funscript_generated_sha256"


def _contents_of(script: Path) -> str | None:
    return hashlib.sha256(script.read_bytes()).hexdigest() if script.is_file() else None


def _still_as_generated(script: Path, generated_as: object) -> bool:
    contents = _contents_of(script)
    return not generated_as or contents is None or generated_as == contents


def record_marked_for(script: Path, filing: library_layout.Filing) -> Path | None:
    filed = library_layout.place_filed_at(script)
    if filed is None:
        return None
    kept_with = library_layout.TRASH if filed.stage == library_layout.TRASH else library_layout.ORIGINALS
    as_made = replace(filed, stage=kept_with).folder_in(filing.library, library_layout.ITEMS) / f"{Path(script).stem}.mp4"
    if not as_made.exists():
        kept_in = library_layout.TRASH if kept_with == library_layout.TRASH else library_layout.ENHANCED
        versions = library_moves.other_versions_of(as_made, kept_in=(kept_in,))
        if versions:
            return library_layout.kept_for(min(versions))[0]
    return filing.record_of(as_made)


def _record_marked(script: Path) -> Path | None:
    return record_marked_for(script, config.FILING)


def _marked(remembered: dict, contents: str | None) -> dict:
    unmarked = {key: value for key, value in remembered.items() if key != GENERATED_AS}
    return {**unmarked, GENERATED: True, **({GENERATED_AS: contents} if contents else {})}


def mark_generated(script: Path) -> None:
    record = _record_marked(script)
    if record is not None:
        contents = _contents_of(script)
        locked_update(record, lambda remembered: _marked(remembered, contents))


def _mark_of(script: Path) -> tuple[bool, object]:
    record = _record_marked(script)
    if record is None:
        return False, None
    remembered = read_json_or_empty(record)
    return remembered.get(GENERATED) is True, remembered.get(GENERATED_AS)


def is_marked_generated(script: Path) -> bool:
    marked, generated_as = _mark_of(script)
    return marked and _still_as_generated(script, generated_as)


def remember_what_was_generated(script: Path) -> bool:
    marked, generated_as = _mark_of(script)
    if marked and not generated_as:
        mark_generated(script)
        return True
    return False


def made_by_goblinscript(script: Path) -> bool:
    metadata = read_script(script).get(METADATA)
    return isinstance(metadata, dict) and str(metadata.get("creator") or "").startswith("GoblinScript")


def copy_mark(script: Path, copied_to: Path) -> None:
    if is_marked_generated(script):
        mark_generated(copied_to)


def copy_script(script: Path, copied_to: Path) -> None:
    copied_to.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(script, copied_to)
    copy_mark(script, copied_to)


def _all_but_the_mark(remembered: dict) -> dict | None:
    marks = (GENERATED, GENERATED_AS)
    return {key: value for key, value in remembered.items() if key not in marks} if GENERATED in remembered else None


def drop_mark(script: Path) -> None:
    record = _record_marked(script)
    if record is not None and record.is_file():
        locked_update(record, _all_but_the_mark)


def delete_script(script: Path) -> None:
    script.unlink()
    drop_mark(script)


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
