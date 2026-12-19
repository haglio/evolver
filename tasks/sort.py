from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import config
from util import geometries, script_library
from util.ffprobe import geometry_of
from util.media_files import child_dirs, library_videos, remove_empty_dirs
from util.stage_result import StageResult

log = logging.getLogger(__name__)


@dataclass
class SortResult(StageResult):
    moved: int = 0
    deleted_collisions: int = 0
    skipped_unknown: int = 0
    moved_files: list[Path] = field(default_factory=list)


def run(*, inbox_dir: Path | None = None, sorted_dir: Path | None = None) -> SortResult:
    inbox_dir = config.INBOX_DIR if inbox_dir is None else inbox_dir
    sorted_dir = config.SORTED_DIR if sorted_dir is None else sorted_dir

    result = SortResult()
    sorted_dir.mkdir(parents=True, exist_ok=True)

    log.info("=== Stage: 0_inbox -> 1_sorted (move) ===")
    log.info("INBOX:  %s", inbox_dir)
    log.info("SORTED: %s", sorted_dir)

    sources = list(child_dirs(inbox_dir))
    if not sources:
        log.info("No source directories found in inbox: %s", inbox_dir)

    for src_root in sources:
        source = src_root.name

        log.info("--- Sorting source: %s ---", source)

        for src in library_videos(src_root):
            geometry = geometry_of(src)

            if geometry not in geometries.SORTED:
                log.info("UNKNOWN (leaving in inbox): %s", src)
                result.skipped_unknown += 1
                continue

            rel = src.relative_to(src_root)
            dest = sorted_dir / source / geometry / rel
            dest.parent.mkdir(parents=True, exist_ok=True)

            log.info("MOVE  [%s/%s] %s", source, geometry, rel)
            if _move_unique(src, dest):
                _carry_its_script(src, dest)
                result.moved += 1
                result.moved_files.append(dest)
            else:
                result.deleted_collisions += 1

        remove_empty_dirs(src_root)

    log.info(
        "Sort done. Moved: %d, Deleted collisions: %d, Unknown skipped: %d",
        result.moved, result.deleted_collisions, result.skipped_unknown,
    )
    return result


def _carry_its_script(handed_over: Path, moved_to: Path) -> None:
    beside = handed_over.with_suffix(config.FUNSCRIPT_EXTENSION)
    for script in (beside, *script_library.scripts_held_for(handed_over)):
        if script.is_file():
            script_library.copy_script(script, script_library.script_path_for_video(moved_to))
            script_library.delete_script(script)
            return


def _move_unique(src: Path, dest: Path) -> bool:
    if not dest.exists():
        src.rename(dest)
        return True
    log.info("COLLISION (deleting inbox file): %s  ->  %s", src, dest)
    src.unlink()
    return False
