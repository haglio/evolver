from __future__ import annotations

import logging
import shutil
from pathlib import Path

from app_support import video_ids

from util import nonai_library, script_library, sidecar, video_kind
from util.library_moves import move_its_records

log = logging.getLogger(__name__)

_FILE_SCOPED_SIDECAR_KEYS = frozenset({"version", video_ids.ID_KEY})


def carry_metadata(source: Path, out: Path) -> bool:
    payload = sidecar.read(sidecar.sidecar_path(source))
    carried = {
        key: value for key, value in _without_the_length(payload).items()
        if key not in _FILE_SCOPED_SIDECAR_KEYS
    }
    if not carried:
        return False

    def carry_them_over(existing: dict) -> dict | None:
        merged = _filled_in(existing, carried)
        return merged if merged != existing else None

    if sidecar.update(sidecar.sidecar_path(out), carry_them_over) is None:
        return False
    log.info("Carried metadata onto the enhanced video: %s -> %s", source.name, out.name)
    return True


def _filled_in(own: dict, carried: dict) -> dict:
    filled = dict(own)
    for key, value in carried.items():
        if key not in own:
            filled[key] = value
        elif isinstance(own[key], dict) and isinstance(value, dict):
            filled[key] = _filled_in(own[key], value)
    return filled


def _without_the_length(payload: dict) -> dict:
    block = payload.get(video_kind.BLOCK)
    if not isinstance(block, dict) or video_kind.DURATION_FIELD not in block:
        return payload
    rest = {key: value for key, value in block.items() if key != video_kind.DURATION_FIELD}
    others = {key: value for key, value in payload.items() if key != video_kind.BLOCK}
    return {**others, video_kind.BLOCK: rest} if rest else others


def carry_funscript(source: Path, out: Path) -> None:
    script = script_library.script_path_for_video(source)
    destination = script_library.script_path_for_video(out)
    if script.is_file() and not destination.exists():
        script_library.copy_script(script, destination)
        log.info("Carried funscript onto the enhanced video: %s -> %s", source.name, out.name)


def hand_over(source: Path, out: Path) -> None:
    carry_metadata(source, out)
    carry_funscript(source, out)


def has_somewhere_to_go(source: Path, *, archive_root: Path | None) -> bool:
    return archive_root is not None or nonai_library.filed().retired_beside_the_enhanced(source) is not None


def retire_original(source: Path, *, archive_root: Path | None) -> None:
    if archive_root is not None:
        _archive_off_the_synced_drive_the_encodes_fill(source, archive_root)
        return
    dest = nonai_library.filed().retired_beside_the_enhanced(source)
    if dest is None:
        return
    if dest.exists():
        log.warning("Original collides with %s; leaving it at %s.", dest, source)
        return
    source.replace(dest)
    move_its_records(source, dest)
    log.info("Retired original: %s -> %s", source, dest)


def _archive_off_the_synced_drive_the_encodes_fill(source: Path, archive_root: Path) -> None:
    library = nonai_library.filed()
    dest = archive_root / source.relative_to(library.root)
    dest.parent.mkdir(parents=True, exist_ok=True)
    script = library.funscript_archived_with(source)
    for kept in (sidecar.sidecar_path(source), script):
        if kept is not None and kept.exists():
            shutil.move(str(kept), str(dest.with_suffix(kept.suffix)))
    if script is not None:
        script_library.drop_mark(script)
    shutil.move(str(source), str(dest))
    log.info("Archived original: %s -> %s", source, dest)
