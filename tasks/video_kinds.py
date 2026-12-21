from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from app_support import library_layout
from app_support.kino_folder import is_ai_video
from app_support.video_kind import classify, free_kind

import config
from util import geometries, lanes, sidecar, video_kind
from util.ffprobe import duration_seconds, geometry_of
from util.stage_result import StageResult

log = logging.getLogger(__name__)

_NEITHER_PORTRAIT_NOR_LANDSCAPE = None


@dataclass(frozen=True)
class _Listed:
    video: Path
    sidecar: Path
    payload: dict
    genau: bool = False
    clip: bool = False
    geometry: str | None = ""
    on_the_cloud_drive: bool = False


@dataclass
class _Measurements:
    left: int
    left_on_the_cloud_drive: int

    def spent_on(self, listed: _Listed) -> bool:
        if self.left <= 0 or (listed.on_the_cloud_drive and self.left_on_the_cloud_drive <= 0):
            return False
        self.left -= 1
        if listed.on_the_cloud_drive:
            self.left_on_the_cloud_drive -= 1
        return True

    def none_more_from_the_cloud_drive(self) -> None:
        self.left_on_the_cloud_drive = 0


@dataclass
class VideoKindsResult(StageResult):
    recorded: int = 0
    already: int = 0
    skipped: int = 0
    deferred: int = 0


def run(probe=duration_seconds, geometry_probe=geometry_of) -> VideoKindsResult:
    log.info("=== Stage: record video kinds ===")
    result = VideoKindsResult()
    measurements = _Measurements(config.VIDEO_KIND_PROBES_PER_RUN, config.CLOUD_DRIVE_PROBES_PER_RUN)
    for listed in _library_videos():
        free = free_kind(genau=listed.genau, excerpt=listed.clip)
        seconds = video_kind.duration_of(listed.payload)
        unmeasurable = False
        if seconds is None and measurements.spent_on(listed):
            seconds = probe(listed.video)
            unmeasurable = seconds is None
            if unmeasurable:
                log.info("Could not measure %s; leaving it for the next run", listed.video)
                if listed.on_the_cloud_drive:
                    measurements.none_more_from_the_cloud_drive()
        if seconds is None and not free:
            if unmeasurable:
                result.skipped += 1
            else:
                result.deferred += 1
            continue

        with_geometry = listed.geometry is not _NEITHER_PORTRAIT_NOR_LANDSCAPE
        geometry = (listed.geometry or video_kind.geometry_of(listed.payload)) if with_geometry else ""
        if with_geometry and not geometry and measurements.spent_on(listed):
            geometry = _geometry_measured(listed.video, geometry_probe)

        def record_what_is_known(
            current: dict, genau=listed.genau, clip=listed.clip, seconds=seconds,
            geometry=geometry,
        ) -> dict | None:
            written = video_kind.stamped(
                current, classify(genau=genau, excerpt=clip, duration_seconds=seconds))
            if seconds is not None:
                written = video_kind.timed(written, seconds)
            if geometry:
                written = video_kind.with_geometry(written, geometry)
            return written if written != current else None

        if sidecar.update(listed.sidecar, record_what_is_known) is not None:
            result.recorded += 1
        elif seconds is None or (with_geometry and not geometry):
            result.deferred += 1
        else:
            result.already += 1
    log.info(
        "Video kinds: recorded %d, already known %d, skipped %d, deferred %d.",
        result.recorded, result.already, result.skipped, result.deferred,
    )
    return result


def _geometry_measured(video: Path, geometry_probe) -> str:
    measured = geometry_probe(video)
    if measured == geometries.UNKNOWN:
        log.info("Could not tell whether %s is portrait or landscape; leaving it "
                 "for the next run", video)
        return ""
    return measured


def _library_videos():
    yield from _genau_flicks_genaumacher_cut()
    yield from _non_ai_videos()
    yield from _vr_videos()


def _genau_flicks_genaumacher_cut():
    for video in lanes.genau_flicks():
        if not is_ai_video(video):
            path = sidecar.sidecar_path(video)
            yield _Listed(video, path, sidecar.read(path), genau=True)


def _non_ai_videos():
    for video in lanes.non_ai_videos():
        place = library_layout.place_filed_at(video)
        path = sidecar.sidecar_path(video)
        yield _Listed(video, path, sidecar.read(path),
                      clip=place.category == library_layout.CLIPS, geometry=place.geometry)


def _vr_videos():
    for vr in lanes.vr_videos():
        path = sidecar.sidecar_path(vr.in_library)
        yield _Listed(vr.video, path, sidecar.read(path),
                      geometry=_NEITHER_PORTRAIT_NOR_LANDSCAPE, on_the_cloud_drive=True)
