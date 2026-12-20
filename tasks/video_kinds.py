from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from app_support import library_layout
from app_support.kino_folder import is_ai_video
from app_support.mirrored_tree import records_under
from app_support.recorded_geometry import said_with_the_word_geometry
from app_support.video_kind import classify, free_kind

import config
from util import geometries, lanes, orphaned_records, sidecar, video_kind
from util.ffprobe import duration_seconds, geometry_of
from util.library_records import CLIP_BLOCK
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
    pruned: int = 0
    said_with_the_word_geometry: int = 0


def run(probe=duration_seconds, geometry_probe=geometry_of) -> VideoKindsResult:
    log.info("=== Stage: record video kinds ===")
    result = VideoKindsResult()
    result.said_with_the_word_geometry = _say_geometry_in_every_record()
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
    result.pruned = orphaned_records.prune()
    log.info(
        "Video kinds: recorded %d, already known %d, skipped %d, deferred %d, pruned %d, "
        "said with the word geometry %d.",
        result.recorded, result.already, result.skipped, result.deferred, result.pruned,
        result.said_with_the_word_geometry,
    )
    return result


def _say_geometry_in_every_record() -> int:
    root = Path(config.METADATA_DIR)
    if not root.is_dir():
        return 0
    return sum(sidecar.update(record, _with_the_word_geometry) is not None for record in records_under(root))


def _with_the_word_geometry(current: dict) -> dict | None:
    renamed = said_with_the_word_geometry(current)
    return renamed if renamed is not current else None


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
    videos = lanes.non_ai_videos()
    payloads = {video: sidecar.read(sidecar.sidecar_path(video)) for video in videos}
    filed = {video: library_layout.place_filed_at(video) for video in videos}
    if all(filed.values()):
        for video, place in filed.items():
            yield _Listed(video, sidecar.sidecar_path(video), payloads[video],
                          clip=place.category == library_layout.CLIPS, geometry=place.geometry)
        return
    carved = {video for video, payload in payloads.items() if _was_carved(video, payload)}
    cuts = _cut_folders(
        [_below_the_library(video) for video in videos if video in carved],
        [_below_the_library(video) for video in videos if video not in carved],
    )
    for video in videos:
        clip = video in carved or _in_a_cut_folder(_below_the_library(video), cuts)
        yield _Listed(video, sidecar.sidecar_path(video), payloads[video], clip=clip)


def _vr_videos():
    for vr in lanes.vr_videos():
        path = sidecar.sidecar_path(vr.in_library)
        yield _Listed(vr.video, path, sidecar.read(path),
                      geometry=_NEITHER_PORTRAIT_NOR_LANDSCAPE, on_the_cloud_drive=True)


def _was_carved(video: Path, payload: dict) -> bool:
    return isinstance(payload.get(CLIP_BLOCK), dict) or _in_a_clip_folder(video)


def _below_the_library(video: Path) -> tuple[str, ...]:
    return video.relative_to(config.NON_AI_DIR).parts[:-1]


def _in_a_clip_folder(video: Path) -> bool:
    relative = video.relative_to(config.VIDEO_LIBRARY_DIR).as_posix()
    return any(relative.startswith(folder) for folder in config.CLIP_FOLDERS)


def _in_a_cut_folder(folders: tuple[str, ...], cuts: dict[str, str]) -> bool:
    return len(folders) > 1 and cuts.get(folders[0]) == folders[1]


def _cut_folders(
    carved: list[tuple[str, ...]], others: list[tuple[str, ...]]
) -> dict[str, str]:
    def by_batch(folders: list[tuple[str, ...]]) -> dict[str, list[tuple[str, ...]]]:
        grouped: dict[str, list[tuple[str, ...]]] = {}
        for path in folders:
            if path:
                grouped.setdefault(path[0], []).append(path)
        return grouped

    cuts, rest = by_batch(carved), by_batch(others)
    found = {}
    for batch, folders in cuts.items():
        mine = _own_second(folders, rest.get(batch, []))
        if mine:
            found[batch] = mine
    return found


def _own_second(band: list[tuple[str, ...]], mate: list[tuple[str, ...]]) -> str:
    mine, theirs = _dominant_second(band), _dominant_second(mate)
    if not mine or not theirs or mine == theirs:
        return ""
    return mine if _holds_mostly(mine, band, mate) and _holds_mostly(theirs, mate, band) else ""


def _holds_mostly(second: str, band: list[tuple[str, ...]], mate: list[tuple[str, ...]]) -> bool:
    return _count_under(second, band) > _count_under(second, mate)


def _count_under(second: str, folders: list[tuple[str, ...]]) -> int:
    return sum(1 for path in folders if len(path) > 1 and path[1] == second)


def _dominant_second(folders: list[tuple[str, ...]]) -> str:
    seconds = Counter(path[1] for path in folders if len(path) > 1)
    if not seconds:
        return ""
    name, count = seconds.most_common(1)[0]
    return name if count * 2 > sum(seconds.values()) else ""
