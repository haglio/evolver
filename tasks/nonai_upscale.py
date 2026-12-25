from __future__ import annotations

import dataclasses
import logging
import time
from dataclasses import dataclass
from pathlib import Path

from app_support import video_probe
from app_support.mp4_index import put_the_index_in_front
from app_support.whole_files import date_as_made, move_a_whole_file

import config
from tasks import nonai_encode, nonai_progress, nonai_request, pcloud_place, pcloud_stuck
from tasks.nonai_encode import EncodeSettings, StartAttempt
from tasks.nonai_files import StageFiles, run_poll_and_window_lock
from tasks.nonai_left_behind import file_away_originals_left_beside_their_enhanced_copies
from tasks.nonai_queue import QueuedVideo, add_to_skip_list, listed_videos, queue_key
from tasks.pcloud_place import Upload
from util import (
    computer,
    ffprobe,
    nonai_job,
    provenance,
    sidecar,
)
from util.media_files import reachable
from util.nonai_library import videos_by_bucket
from util.nonai_retire import hand_over, retire_original
from util.stage_result import StageResult

log = logging.getLogger(__name__)

_LISTED_LONG_ENOUGH_TO_STAY_S = 15 * 60
_USER_IS_BACK = "the user is back at the computer"
_COMPUTER_IS_IDLE = "the computer is idle again"


@dataclass
class NonAiUpscaleResult(StageResult):
    started: str = ""
    in_flight: str = ""
    in_flight_percent: int | None = None
    suspended: bool = False
    promoted: str = ""
    stopped: str = ""
    start_deferred: str = ""
    failed: str = ""
    pending: int = 0
    percent_complete: int | None = None
    remaining_seconds: float = 0.0
    unmeasured_videos: int = 0
    deferred_low_disk: bool = False
    on_request: bool = False
    unreachable_archive: str = ""
    no_answer: bool = False
    waiting_for_upload: bool = False

    @property
    def ok(self) -> bool:
        return not self.failed

    @property
    def needs_an_eye(self) -> bool:
        return self.deferred_low_disk or bool(self.unreachable_archive)


@dataclass(frozen=True)
class Supervision:
    in_flight: str = ""
    in_flight_percent: int | None = None
    suspended: bool = False
    stopped: str = ""
    promoted: str = ""
    failed: str = ""
    deferred_low_disk: bool = False
    unreachable_archive: str = ""
    no_answer: bool = False
    waiting_for_upload: bool = False


@dataclass(frozen=True)
class Conclusion:
    promoted: str = ""
    failed: str = ""
    unreachable_archive: str = ""
    no_answer: bool = False
    waiting_for_upload: bool = False


@dataclass(frozen=True)
class RunMode:
    allow_start: bool = True
    stop: bool = False
    presence_managed: bool = False
    take_requests: bool = False


def run(mode: RunMode | None = None, files: StageFiles | None = None,
        settings: EncodeSettings | None = None) -> NonAiUpscaleResult:
    mode = RunMode() if mode is None else mode
    files = StageFiles.configured() if files is None else files
    settings = EncodeSettings() if settings is None else settings
    result = NonAiUpscaleResult()
    log.info("=== Stage: enhance non-AI library ===")

    with run_poll_and_window_lock:
        job = nonai_job.load_job(files.job)
        if job is None:
            job = nonai_encode.adopt_orphan(files.job)
        nonai_encode.sweep_what_encodes_left(but=job)
        request = nonai_job.load_request(files.request) if mode.take_requests else None
        if job is not None and request is not None:
            job, result.stopped = nonai_request.make_way_for(request.video, job, files)
        if job is not None:
            supervised = _supervise(job, files, settings, stop=mode.stop,
                                    presence_managed=mode.presence_managed)
            result = dataclasses.replace(result, **_what_supervision_found(
                supervised, stopped_for_a_request=result.stopped))
            result.on_request = bool(result.in_flight and job.on_request)

        by_bucket = videos_by_bucket()
        file_away_originals_left_beside_their_enhanced_copies(
            by_bucket, pin_list=files.pin_list, in_hand=result.in_flight, archive=_archive())
        queued = files.queued_videos(by_bucket)
        attempt = None
        if not result.in_flight and request is not None:
            attempt = nonai_request.start_requested(request, files, settings, queued)
            result.on_request = bool(attempt.started)
        elif not result.in_flight and mode.allow_start and not mode.stop:
            attempt = _start_next_queued_video(files, settings, queued)
        if attempt is not None:
            result.started = attempt.started
            result.start_deferred = attempt.deferred
            result.deferred_low_disk |= attempt.deferred_low_disk

    skipped = set(listed_videos(files.skip_list))
    queued = [queued_video for queued_video in queued if queue_key(queued_video.path) not in skipped]
    result.pending = len(queued)
    progress = nonai_progress.so_far((queued_video.path for queued_video in queued), by_bucket)
    result.percent_complete = progress.percent
    result.remaining_seconds = progress.remaining_seconds
    result.unmeasured_videos = progress.unmeasured
    in_flight = result.in_flight or "-"
    if result.in_flight and result.in_flight_percent is not None:
        in_flight = f"{result.in_flight} ({result.in_flight_percent}% encoded)"
    if result.in_flight and result.suspended:
        in_flight = f"{in_flight} [suspended: user present]"
    log.info(
        "Non-AI enhancement: started=%s in_flight=%s promoted=%s stopped=%s deferred=%s "
        "failed=%s pending=%d left=%.1fh done=%s unmeasured=%d",
        result.started or "-", in_flight, result.promoted or "-",
        result.stopped or "-", result.start_deferred or "-",
        result.failed or "-", result.pending, result.remaining_seconds / 3600,
        "-" if result.percent_complete is None else f"{result.percent_complete}%",
        result.unmeasured_videos,
    )
    return result


def _what_supervision_found(supervised: Supervision, *, stopped_for_a_request: str) -> dict:
    found = dataclasses.asdict(supervised)
    found["stopped"] = stopped_for_a_request or supervised.stopped
    return found


def throttle_to_presence(*, job_file: Path | None = None,
                         settings: EncodeSettings | None = None) -> str:
    files = StageFiles.configured(job=job_file)
    settings = EncodeSettings() if settings is None else settings
    if not run_poll_and_window_lock.acquire(blocking=False):
        return ""
    try:
        return _match_presence(files, settings)
    finally:
        run_poll_and_window_lock.release()


def _match_presence(files: StageFiles, settings: EncodeSettings) -> str:
    job = nonai_job.load_job(files.job)
    if job is not None and nonai_encode.is_copied(job):
        nonai_encode.encode_the_copy_once_free(job, files, settings)
        return ""
    if job is None or not job.is_running() or job.on_request:
        return ""
    present = nonai_encode.user_present(settings)
    if present and not job.suspended:
        nonai_encode.suspend_job(job, files.job, because=_USER_IS_BACK)
        return "suspended"
    if not present and job.suspended:
        nonai_encode.resume_job(job, files.job, because=_COMPUTER_IS_IDLE)
        return "resumed"
    return ""


def _supervise(job: nonai_job.Job, files: StageFiles, settings: EncodeSettings, *,
               stop: bool = False, presence_managed: bool = False) -> Supervision:
    source = job.source
    copied = nonai_encode.is_copied(job)
    if stop and not job.on_request and (copied or job.is_running()):
        return Supervision(stopped=nonai_encode.stop_in_flight(
            job, "Enhance non-AI when idle is off", files))
    if copied:
        nonai_encode.encode_the_copy_once_free(job, files, settings)
        return Supervision(in_flight=queue_key(source))
    if job.is_running():
        goes_on = _supervise_running(job, files, settings, presence_managed=presence_managed)
        if goes_on is not None:
            return goes_on
        nonai_encode.end_the_process_of(
            job, f"it exceeded the {settings.max_runtime_hours}h runtime cap")
    conclusion = _conclude(job, files, settings)
    if conclusion.unreachable_archive or conclusion.no_answer or conclusion.waiting_for_upload:
        return Supervision(in_flight=queue_key(source),
                           unreachable_archive=conclusion.unreachable_archive,
                           no_answer=conclusion.no_answer,
                           waiting_for_upload=conclusion.waiting_for_upload)
    nonai_job.clear_job(files.job)
    return Supervision(promoted=conclusion.promoted, failed=conclusion.failed)


def _supervise_running(job: nonai_job.Job, files: StageFiles, settings: EncodeSettings, *,
                       presence_managed: bool) -> Supervision | None:
    if nonai_encode.is_low_disk(settings):
        return Supervision(
            deferred_low_disk=True,
            stopped=nonai_encode.stop_in_flight(
                job, "free disk fell below the safety floor mid-encode", files),
        )
    if presence_managed and not job.on_request and nonai_encode.user_present(settings):
        nonai_encode.suspend_job(job, files.job, because=_USER_IS_BACK)
        return Supervision(in_flight=queue_key(job.source), suspended=True,
                           in_flight_percent=nonai_encode.percent_encoded(job))
    if presence_managed or job.on_request:
        nonai_encode.resume_job(job, files.job,
                                because=nonai_encode.ASKED_FOR if job.on_request else _COMPUTER_IS_IDLE)
    if nonai_encode.overran(job, settings):
        return None
    return Supervision(in_flight=queue_key(job.source),
                       in_flight_percent=nonai_encode.percent_encoded(job))


def _conclude(job: nonai_job.Job, files: StageFiles, settings: EncodeSettings) -> Conclusion:
    if job.written:
        return _file_away_once_uploaded(job, files)
    source = job.source
    tmp = job.tmp
    out = job.out
    try:
        expected = job.expected_duration or ffprobe.duration_seconds(source, ffprobe.ANSWERING)
        actual = ffprobe.duration_seconds(tmp, ffprobe.ANSWERING) if tmp.is_file() else None
    except video_probe.NoAnswer as unanswered:
        log.warning("pCloud gave no answer about the length of %s, so Evolver's next run checks "
                    "it again.", unanswered)
        return Conclusion(no_answer=True)
    finished = actual and expected and actual >= expected - settings.whole_within_seconds

    nonai_job.stamp_encode_ended(files.cooldown)
    if finished:
        put_the_index_in_front(tmp)
        made = source.stat().st_mtime
        out.parent.mkdir(parents=True, exist_ok=True)
        move_a_whole_file(tmp, out)
        date_as_made(out, made)
        job.mark_written()
        nonai_job.save_job(files.job, job)
        return _file_away_once_uploaded(job, files)

    if job.started_before(computer.started_at()) or (
            job.copying and job.started_before(pcloud_stuck.Pcloud().started_at())):
        log.info("The computer started again partway through enhancing %s, or pCloud partway through "
                 "copying it, so it starts again.", source)
        nonai_encode.delete_spent(tmp)
        nonai_job.take_back_attempt(files.attempts, queue_key(source))
        return Conclusion()
    nonai_encode.report_died_partway(source, actual, expected)
    nonai_encode.delete_spent(tmp)
    if nonai_job.attempts_of(files.attempts, queue_key(source)) < settings.max_attempts:
        log.info("Evolver will enhance %s again from its start.", source)
        return Conclusion()
    add_to_skip_list(files.skip_list, source, f"failed {settings.max_attempts} attempts")
    nonai_job.clear_attempts(files.attempts, queue_key(source))
    return Conclusion(failed=queue_key(source))


def _file_away_once_uploaded(job: nonai_job.Job, files: StageFiles) -> Conclusion:
    source = job.source
    out = job.out
    if not out.is_file():
        if not out.parent.is_dir():
            return Conclusion(waiting_for_upload=True)
        log.warning("pCloud lost the enhanced video %s before uploading it, so %s waits to be "
                    "enhanced again.", out, source)
        nonai_job.take_back_attempt(files.attempts, queue_key(source))
        return Conclusion()
    if _is_still_uploading(job, files):
        return Conclusion(waiting_for_upload=True)
    archive = _archive()
    if archive is not None and not reachable(archive):
        log.warning("The enhancement of %s is finished and waits until %s can be reached to take "
                    "the original.", source, archive)
        return Conclusion(unreachable_archive=str(archive))
    hand_over(source, out)
    stamp = job.provenance or nonai_encode.unrecorded_start()
    sidecar.update(sidecar.sidecar_path(out), lambda current: provenance.recorded(
        current, provenance.UPSCALE_NON_AI, stamp))
    retire_original(source, archive_root=archive)
    files.done_with(queue_key(source))
    log.info("Promoted finished non-AI enhancement: %s", out)
    return Conclusion(promoted=queue_key(source))


def _is_still_uploading(job: nonai_job.Job, files: StageFiles) -> bool:
    upload = pcloud_place.upload_of(job.out)
    if upload is Upload.NOT_PCLOUDS:
        return False
    if upload is Upload.UNFINISHED:
        job.out_of_the_cloud()
        log.info("The enhanced video %s waits for pCloud to upload it before %s is filed away.",
                 job.out, job.source)
    elif job.seconds_in_the_cloud(now=time.time()) >= _LISTED_LONG_ENOUGH_TO_STAY_S:
        return False
    else:
        log.info("pCloud lists the enhanced video %s as uploaded, and %s is filed away once it has "
                 "stayed listed for %d minutes.", job.out, job.source, _LISTED_LONG_ENOUGH_TO_STAY_S // 60)
    nonai_job.save_job(files.job, job)
    return True


def _archive() -> Path | None:
    return config.NONAI_RETIRED_ROOT


def _start_next_queued_video(files: StageFiles, settings: EncodeSettings,
                             queued: list[QueuedVideo]) -> StartAttempt:
    if nonai_encode.is_low_disk(settings):
        log.warning("Deferring non-AI enhancement start: free disk is below the safety floor.")
        return StartAttempt(deferred_low_disk=True)
    busy = nonai_encode.computer_busy_reason(files.cooldown, settings)
    if busy:
        log.info("Deferring non-AI enhancement start: %s.", busy)
        return StartAttempt(deferred=busy)

    for queued_video in queued:
        try:
            if nonai_encode.start(queued_video, files):
                return StartAttempt(started=queue_key(queued_video.path))
        except video_probe.NoAnswer:
            return nonai_encode.waits_for_pcloud(queued_video.path)
    return StartAttempt()
