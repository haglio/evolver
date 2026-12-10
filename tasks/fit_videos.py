from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from app_support.black_margins import ShownPart, shown_part_of
from app_support.flick_folder import vr_flicks_in
from app_support.measured_margins import MeasuredMargins, measured_margins_in
from app_support.vr_videos import is_vr_video

import config
from util import lanes
from util.stage_result import StageResult

log = logging.getLogger(__name__)

MEASUREMENTS_PER_RUN = 30


@dataclass
class FitVideosResult(StageResult):
    measured: int = 0
    with_margins: int = 0
    already: int = 0
    vr: int = 0
    deferred: int = 0
    unrecorded: int = 0

    @property
    def needs_an_eye(self) -> bool:
        return self.unrecorded > 0


def run(measure: Callable[[Path], ShownPart | None] = shown_part_of,
        measurements_per_run: int = MEASUREMENTS_PER_RUN) -> FitVideosResult:
    log.info("=== Stage: measure black margins ===")
    result = FitVideosResult()
    margins = measured_margins_in(config.LIBRARY_ROOT, measure=measure)
    vr_folders = _vr_folders()
    for video in _videos_a_funestra_plays_flat():
        if is_vr_video(video, vr_folders):
            result.vr += 1
        elif margins.known(video)[0]:
            result.already += 1
        elif result.measured >= measurements_per_run:
            result.deferred += 1
        else:
            result.measured += 1
            recorded, with_margins = _measured_into_the_record(margins, video)
            result.unrecorded += not recorded
            result.with_margins += with_margins
    log.info("Fit videos: measured %d (%d with black margins), already measured %d, "
             "VR left alone %d, left for a later run %d, could not be saved %d.",
             result.measured, result.with_margins, result.already, result.vr, result.deferred,
             result.unrecorded)
    return result


def _measured_into_the_record(margins: MeasuredMargins, video: Path) -> tuple[bool, bool]:
    try:
        return True, margins.measure(video) is not None
    except OSError:
        log.warning("Could not record the black margins of %s; a later run measures it again", video,
                    exc_info=True)
        return False, False


def _vr_folders() -> list[Path]:
    flicks = lanes.genau_flicks_dir()
    folders = [config.VR_VIDEO_DIR, None if flicks is None else vr_flicks_in(flicks)]
    return [folder for folder in folders if folder is not None]


def _videos_a_funestra_plays_flat() -> Iterator[Path]:
    yield from lanes.genau_flicks()
    yield from lanes.non_ai_videos()
