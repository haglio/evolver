from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from app_support import video_probe
from app_support.black_margins import ShownPart, shown_part_of
from app_support.measured_margins import MeasuredMargins, measured_margins_in

import config
from util import ffprobe, lanes
from util.stage_result import StageResult

log = logging.getLogger(__name__)

MEASUREMENTS_PER_RUN = 30


@dataclass
class FitVideosResult(StageResult):
    measured: int = 0
    with_margins: int = 0
    already: int = 0
    deferred: int = 0
    unrecorded: int = 0

    @property
    def needs_an_eye(self) -> bool:
        return self.unrecorded > 0


def _measured_or_said_unanswered(video: Path) -> ShownPart | None:
    return shown_part_of(video, prober=ffprobe.ANSWERING)


def run(measure: Callable[[Path], ShownPart | None] = _measured_or_said_unanswered,
        measurements_per_run: int = MEASUREMENTS_PER_RUN) -> FitVideosResult:
    log.info("=== Stage: measure black margins ===")
    result = FitVideosResult()
    margins = measured_margins_in(config.LIBRARY_ROOT, measure=measure)
    for video in _videos_a_funestra_plays_flat():
        if margins.known(video)[0]:
            result.already += 1
        elif result.measured >= measurements_per_run:
            result.deferred += 1
        else:
            try:
                recorded, with_margins = _measured_into_the_record(margins, video)
            except video_probe.NoAnswer:
                result.deferred += 1
                continue
            result.measured += 1
            result.unrecorded += not recorded
            result.with_margins += with_margins
    log.info("Fit videos: measured %d (%d with black margins), already measured %d, "
             "left for a later run %d, could not be saved %d.",
             result.measured, result.with_margins, result.already, result.deferred,
             result.unrecorded)
    return result


def _measured_into_the_record(margins: MeasuredMargins, video: Path) -> tuple[bool, bool]:
    try:
        return True, margins.measure(video) is not None
    except OSError:
        log.warning("Could not record the black margins of %s; a later run measures it again", video,
                    exc_info=True)
        return False, False


def _videos_a_funestra_plays_flat() -> Iterator[Path]:
    yield from lanes.genau_flicks()
    yield from lanes.non_ai_videos()
