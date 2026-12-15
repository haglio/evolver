from __future__ import annotations

from pathlib import Path

from tasks import nonai_encode
from tasks.nonai_files import StageFiles
from tasks.nonai_queue import collect_queued_videos, listed_videos, queue_key
from util import nonai_job, origenerator_gallery, sidecar, video_kind
from util.upscale_queue import (
    ASKED_FOR,
    FINISHING,
    NEXT,
    PAUSED,
    STARTING,
    UPSCALING,
    Entry,
    Head,
    UpscaleQueue,
)


def current() -> UpscaleQueue:
    files = StageFiles.configured()
    pinned = set(listed_videos(files.pin_list))
    titles = origenerator_gallery.titles()
    entries = [_entry(queued_video.path, pinned, titles) for queued_video in collect_queued_videos(
        skip_list=files.skip_list, pin_list=files.pin_list,
        watch_stats_file=files.watch_stats)]
    return _headed(files, entries, pinned)


def again(queue: UpscaleQueue) -> UpscaleQueue:
    entries = list(queue.listed)
    return _headed(StageFiles.configured(), entries, {entry.video for entry in entries if entry.pinned})


def _headed(files: StageFiles, entries: list[Entry], pinned: set[str]) -> UpscaleQueue:
    first, head = _first(files, entries, pinned)
    if first is None:
        return UpscaleQueue(rows=tuple(entries), head=Head(NEXT) if entries else None,
                            listed=tuple(entries))
    rest = tuple(entry for entry in entries if entry.video != first.video)
    return UpscaleQueue(rows=(first, *rest), head=head, listed=tuple(entries))


def _first(files: StageFiles, entries: list[Entry],
           pinned: set[str]) -> tuple[Entry | None, Head | None]:
    job = nonai_job.load_job(files.job)
    request = nonai_job.load_request(files.request)
    if job is not None:
        entry = _known(entries, queue_key(job.source)) or _entry(job.source, pinned, origenerator_gallery.titles())
        if job.is_running():
            return entry, Head(_state(job), nonai_encode.percent_encoded(job))
        if request is None:
            return entry, Head(FINISHING)
    if request is not None:
        entry = _known(entries, request.video) or Entry(
            request.video, Path(request.video).stem, None, request.video in pinned)
        return entry, Head(STARTING, held_back=request.held_back)
    return None, None


def _state(job: nonai_job.Job) -> str:
    if job.on_request:
        return ASKED_FOR
    return PAUSED if job.suspended else UPSCALING


def _known(entries: list[Entry], video: str) -> Entry | None:
    return next((entry for entry in entries if entry.video == video), None)


def _entry(video: Path, pinned: set[str], titles: dict[Path, str]) -> Entry:
    payload = sidecar.read(sidecar.sidecar_path(video))
    return Entry(
        video=queue_key(video),
        name=titles.get(video, video.stem),
        seconds=video_kind.duration_of(payload),
        pinned=queue_key(video) in pinned,
    )
