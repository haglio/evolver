from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app_support import file_held_alone, library_layout, library_moves, vr_projection
from app_support.json_store import read_json_or_empty
from app_support.whole_files import retry_while_in_use

from tasks.origenerator_commands import write_gallery_entries
from util import ffprobe, genau_flicks, geometries, provenance
from util.media_files import library_videos
from util.stage_result import StageResult

log = logging.getLogger(__name__)

QUIET_SECONDS = 10 * 60


@dataclass
class SortResult(StageResult):
    moved: int = 0
    skipped_unknown: int = 0


def _held_by_another(waiting: Path) -> bool:
    try:
        file_held_alone.let_go_of(file_held_alone.held_alone(waiting))
    except OSError:
        return True
    return False


def _is_still_arriving(waiting: Path, now: Callable[[], float]) -> bool:
    if _held_by_another(waiting):
        return True
    return not _is_a_cut_genaumacher_finished(waiting) and now() - waiting.stat().st_mtime < QUIET_SECONDS


def _is_a_cut_genaumacher_finished(waiting: Path) -> bool:
    if library_layout.place_filed_at(waiting).category != library_layout.GENAUMACHER:
        return False
    record, _funscript, sound = library_layout.kept_for(waiting)
    return (provenance.CUT_BY_GENAUMACHER in provenance.stamps_of(read_json_or_empty(record))
            and sound.is_file() and not _held_by_another(sound))


def run(items: Path, *, geometry_of: Callable[[Path], str] = ffprobe.geometry_of,
        now: Callable[[], float] = time.time,
        tell_the_gallery: Callable[[], object] = write_gallery_entries) -> SortResult:
    result = SortResult()
    for waiting in library_videos(Path(items) / library_layout.INBOX):
        if _is_filed_already(waiting):
            continue
        if _is_still_arriving(waiting, now):
            log.info("Still arriving (leaving in the inbox): %s", waiting.name)
            continue
        geometry = _geometry_of(waiting, geometry_of)
        if geometry is None:
            result.skipped_unknown += 1
            continue
        filed = library_layout.filed_again(waiting, stage=library_layout.ORIGINALS, geometry=geometry)
        library_moves.move_with_what_is_kept_for_it(waiting, filed, move=_move)
        genau_flicks.save_the_sound_it_lacks(filed)
        result.moved += 1
    if result.moved:
        tell_the_gallery()
    log.info("Arrivals filed among the originals: %d, left unmeasured in the inbox: %d",
             result.moved, result.skipped_unknown)
    return result


def _geometry_of(waiting: Path, geometry_of: Callable[[Path], str]) -> str | None:
    if library_layout.place_filed_at(waiting).presentation == library_layout.VR:
        return vr_projection.of_a_vr_video(waiting.name)
    measured = geometry_of(waiting)
    return measured if measured in geometries.SORTED else None


def _move(kept: Path, home: Path) -> None:
    home.parent.mkdir(parents=True, exist_ok=True)
    retry_while_in_use(lambda: kept.replace(home))


def _is_filed_already(waiting: Path) -> bool:
    return any(library_layout.filed_again(waiting, stage=library_layout.ORIGINALS, geometry=measured).is_file()
               for measured in geometries.SORTED)
