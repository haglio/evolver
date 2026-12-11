from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from app_support import library_layout

import config
from util import lanes, script_library
from util.media_files import is_a_download_still_being_written, is_partial_path, library_files
from util.stage_result import StageResult

log = logging.getLogger(__name__)

_EXTENSION_SEPARATORS = (" ", "_", "-")

_OS_WRITTEN_FILES = frozenset({"desktop.ini", "thumbs.db", ".ds_store"})


@dataclass
class StrayFilesResult(StageResult):
    renamed: int = 0
    rehomed_scripts: int = 0
    reported: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.reported


@dataclass(frozen=True)
class _Handled:
    renamed: bool = False
    rehomed: bool = False
    reported: str = ""


def run(*, filing: library_layout.Filing | None = None) -> StrayFilesResult:
    result = StrayFilesResult()
    library_and_never_the_archive = config.VIDEO_LIBRARY_DIR
    if not library_and_never_the_archive.is_dir():
        return result

    log.info("=== Stray files: non-videos in the video tree ===")
    log.info("VIDEOS: %s", library_and_never_the_archive)

    for path in sorted(library_files(library_and_never_the_archive)):
        handled = _handle(path)
        if handled.renamed:
            result.renamed += 1
        if handled.rehomed:
            result.rehomed_scripts += 1
        if handled.reported:
            result.reported.append(handled.reported)

    log.info(
        "Stray files done. Renamed: %d, Rehomed scripts: %d, Reported: %d",
        result.renamed, result.rehomed_scripts, len(result.reported),
    )
    if filing is not None and filing.reorganized:
        log.info("Funscript marks moved out of records of no video into their video's record: %d",
                 script_library.move_marks_out_of_records_of_no_item(filing))
    return result


def _handle(path: Path) -> _Handled:
    if (_is_video(path) or is_partial_path(path) or is_a_download_still_being_written(path)
            or path.name.lower() in _OS_WRITTEN_FILES or _is_left_to_origenerator_or_filed_among_the_images(path)):
        return _Handled()

    repaired, renamed = _repair_extension(path)
    if repaired is None:
        return _Handled(reported=_reportable(path))
    if _is_video(repaired):
        return _Handled(renamed=renamed)
    if repaired.suffix.lower() == config.FUNSCRIPT_EXTENSION:
        blocked = _rehome_script(repaired)
        return _Handled(renamed=renamed, rehomed=not blocked, reported=blocked)
    return _Handled(renamed=renamed, reported=_reportable(repaired))


def _is_video(path: Path) -> bool:
    return path.suffix.lower() in config.VIDEO_EXTENSIONS


def _repair_extension(path: Path) -> tuple[Path | None, bool]:
    repaired = _repaired_name(path.name)
    if repaired is None:
        return path, False

    dest = path.with_name(repaired)
    if dest.exists():
        log.warning("MALFORMED NAME (repaired name is taken, leaving it): %s", path)
        return None, False

    log.info("REPAIR NAME  %s  ->  %s", path.name, dest.name)
    path.rename(dest)
    return dest, True


def _repaired_name(name: str) -> str | None:
    for separator in _EXTENSION_SEPARATORS:
        head, found, token = name.rpartition(separator)
        if not (found and head):
            continue
        if f".{token.lower()}" in _known_extensions():
            return f"{head}.{token}"
    return None


def _is_left_to_origenerator_or_filed_among_the_images(path: Path) -> bool:
    filed = library_layout.place_filed_at(path)
    return filed is not None and (filed.item_type == library_layout.IMAGES
                                  or filed.category == library_layout.ORIGENERATOR)


def _known_extensions() -> set[str]:
    return config.VIDEO_EXTENSIONS | {config.FUNSCRIPT_EXTENSION}


def _rehome_script(path: Path) -> str:
    dest = config.script_of(path)
    if dest.exists():
        log.warning("STRAY SCRIPT (mirror path is taken, leaving it): %s -> %s", path, dest)
        return _reportable(path)

    dest.parent.mkdir(parents=True, exist_ok=True)
    log.info("REHOME SCRIPT  %s  ->  %s", path, dest)
    path.rename(dest)
    if _handed_over_by_origenerator(path):
        script_library.mark_generated(dest)
    return ""


def _handed_over_by_origenerator(path: Path) -> bool:
    return path.is_relative_to(config.INBOX_DIR / lanes.ORIGENERATOR_SOURCE)


def _reportable(path: Path) -> str:
    return str(path.relative_to(config.VIDEO_LIBRARY_DIR))
