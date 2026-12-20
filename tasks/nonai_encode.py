from __future__ import annotations

import logging
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app_support import live_session, processes
from app_support.subprocess_utils import hidden_subprocess_kwargs
from app_support.win32 import seconds_since_input

import config
from tasks.nonai_files import StageFiles
from tasks.nonai_queue import QueuedVideo, add_to_skip_list, queue_key
from util import ffprobe, geometries, nonai_job, nonai_library, provenance, system_resources, topaz
from util.media_files import partial_path, remove_partial_files

log = logging.getLogger(__name__)

_LOG_WARNINGS_AND_PROGRESS_ONLY = ("-loglevel", "warning", "-stats")

LOW_DISK = "low_disk"
NO_ANSWER = "no_answer"
ASKED_FOR = "it is the video asked for now"


@dataclass(frozen=True)
class EncodeSettings:
    max_runtime_hours: float = 24
    max_attempts: int = 2
    died_partway_below: float = 0.98
    min_available_ram_gb: float = 8.0
    min_free_disk_gb: float = 250.0
    cooldown_minutes: int = 30
    reading_pause_seconds: float = 300.0


@dataclass(frozen=True)
class StartAttempt:
    started: str = ""
    deferred: str = ""
    deferred_low_disk: bool = False


def unrecorded_start() -> dict:
    return provenance.reconstructed("evolver", method=topaz.NON_AI_UPSCALE.name)


def topaz_pids() -> list[int]:
    return [encode.pid for encode in _topaz_encodes()]


def _topaz_encodes() -> list[processes.Process]:
    topaz_ffmpeg = topaz.ffmpeg().lower()
    return [process for process in processes.running() if process.exe.lower() == topaz_ffmpeg]


def _unfinished_encodes() -> Path:
    return config.NONAI_UNFINISHED_ENCODES_DIR


def sweep_unfinished_encodes(*, keep: Path | None) -> None:
    removed = remove_partial_files(_unfinished_encodes(), log, keep=keep)
    if removed:
        log.info("Removed %d stale partial output file(s)", removed)


def adopt_orphan(job_file: Path) -> nonai_job.Job | None:
    encodes = _topaz_encodes()
    if len(encodes) != 1:
        return None
    pid = encodes[0].pid
    source, tmp = _parse_topaz_arguments(encodes[0].arguments)
    if source is None or tmp is None or tmp.parent != _unfinished_encodes():
        return None
    adopted_at = time.time()
    job = nonai_job.Job.adopted(
        pid=pid, source=source, tmp=tmp,
        out=_output_path(source, nonai_library.bucket_of(source)),
        expected_duration=ffprobe.duration_seconds(source) or 0.0,
        started_at=adopted_at, provenance=unrecorded_start())
    processes.resume(pid)
    nonai_job.save_job(job_file, job)
    log.warning(
        "Adopted an orphaned non-AI encode (pid %d) of %s; its job state had gone missing.",
        pid, source,
    )
    return job


def _parse_topaz_arguments(arguments: tuple[str, ...]) -> tuple[Path | None, Path | None]:
    try:
        source = arguments[arguments.index("-i") + 1]
    except (ValueError, IndexError):
        return None, None
    return Path(source), Path(arguments[-1])


def suspend_job(job: nonai_job.Job, job_file: Path, *, because: str) -> None:
    if job.suspended:
        return
    processes.suspend(job.pid)
    job.suspend(now=time.time())
    nonai_job.save_job(job_file, job)
    log.info("Suspended the non-AI encode of %s; %s.", job.source, because)


def resume_job(job: nonai_job.Job, job_file: Path, *, because: str) -> None:
    if not job.suspended:
        return
    processes.resume(job.pid)
    job.resume(now=time.time())
    nonai_job.save_job(job_file, job)
    log.info("Resumed the non-AI encode of %s; %s.", job.source, because)


def overran(job: nonai_job.Job, settings: EncodeSettings, *, now: float | None = None) -> bool:
    runtime = job.active_runtime(now=time.time() if now is None else now)
    return runtime > settings.max_runtime_hours * 3600


def percent_encoded(job: nonai_job.Job) -> int | None:
    tmp = job.tmp
    expected = job.expected_duration
    # ffmpeg writes fragmented mp4 (topaz.command's -movflags), so the partial probes mid-write.
    encoded = ffprobe.duration_seconds(tmp) if tmp.is_file() else None
    if not encoded or not expected:
        return None
    return min(100, round(encoded / expected * 100))


def terminate_ffmpeg(pid: int, reason: str) -> None:
    image = processes.exe_of(pid)
    if image and Path(image).name.lower() == Path(topaz.ffmpeg()).name.lower():
        log.warning("Killing non-AI enhancement ffmpeg (pid %d): %s.", pid, reason)
        processes.terminate(pid)
    else:
        log.warning("Job pid %d is no longer ffmpeg; treating the encode as ended.", pid)


def report_died_partway(source: Path, actual: float | None, expected: float | None) -> None:
    log.error("Non-AI enhancement did not complete (%s): output covers %s of expected %.1fs. "
              "Its ffmpeg last wrote: %s",
              source, f"{actual:.1f}s" if actual else "none", expected or 0.0,
              _last_words())


def _ffmpeg_log() -> Path:
    return config.NONAI_FFMPEG_LOG


def _last_words(lines: int = 3) -> str:
    try:
        written = _ffmpeg_log().read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "none"
    said = [line.strip() for line in written.replace("\r", "\n").splitlines() if line.strip()]
    return " | ".join(said[-lines:]) or "none"


def delete_tmp(tmp: Path) -> None:
    try:
        tmp.unlink(missing_ok=True)
    except OSError:
        # Windows refuses while a just-ended ffmpeg still holds the file; a later sweep takes it.
        log.exception("Could not delete partial output %s yet.", tmp)


def launch(source: Path, tmp: Path, geometry: str) -> int:
    ffmpeg, *arguments = topaz.command(source, tmp, topaz.framed(topaz.NON_AI_UPSCALE, geometry))
    with open(_ffmpeg_log(), "w", encoding="utf-8") as ffmpeg_log:
        proc = subprocess.Popen(
            [ffmpeg, *_LOG_WARNINGS_AND_PROGRESS_ONLY, *arguments],
            env=topaz.environment(),
            stdout=subprocess.DEVNULL,
            stderr=ffmpeg_log,
            **hidden_subprocess_kwargs(creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS),
        )
    return proc.pid


def waits_for_pcloud(source: Path) -> StartAttempt:
    log.warning("pCloud gave no answer about %s, so Evolver's next run tries it again.", source)
    return StartAttempt(deferred=NO_ANSWER)


def start(queued_video: QueuedVideo, files: StageFiles, *, on_request: bool = False) -> bool:
    source = queued_video.path
    expected_duration = ffprobe.duration_seconds(source, ffprobe.ANSWERING)
    geometry = ffprobe.geometry_of(source, ffprobe.ANSWERING)
    if ffprobe.videoai_tag(source, ffprobe.ANSWERING):
        add_to_skip_list(files.skip_list, source,
                             "already carries a Topaz videoai tag")
        return False
    if expected_duration is None or geometry == geometries.UNKNOWN:
        add_to_skip_list(files.skip_list, source,
                             "ffprobe could not read duration or geometry")
        return False

    out = _output_path(source, queued_video.bucket)
    tmp = partial_path(_unfinished_encodes(), source.stem)
    tmp.parent.mkdir(parents=True, exist_ok=True)
    nonai_job.bump_attempts(files.attempts, queue_key(source))
    pid = launch(source, tmp, geometry)
    job = nonai_job.Job.started(
        pid=pid, source=source, tmp=tmp, out=out, expected_duration=expected_duration,
        started_at=time.time(),
        provenance=provenance.by_evolver(method=topaz.NON_AI_UPSCALE.name,
                                         method_version=topaz.NON_AI_UPSCALE.version),
        on_request=on_request)
    nonai_job.save_job(files.job, job)
    log.info("Started detached non-AI enhancement (pid %d%s): %s -> %s",
             pid, ", asked for" if on_request else "", source, out)
    return True


def _output_path(source: Path, bucket: Path | None) -> Path:
    folder = nonai_library.filed().folder_for_the_enhanced_version_of(source, bucket)
    return folder / f"{source.stem}{config.NONAI_OUTPUT_SUFFIX}.mp4"


def stop_in_flight(job: nonai_job.Job, reason: str, files: StageFiles) -> str:
    source = job.source
    terminate_ffmpeg(job.pid, reason)
    delete_tmp(job.tmp)
    nonai_job.clear_attempts(files.attempts, queue_key(source))
    nonai_job.clear_job(files.job)
    log.info("Stopped the in-flight non-AI enhancement of %s; it stays queued.", source)
    return queue_key(source)


def is_low_disk(settings: EncodeSettings) -> bool:
    return system_resources.free_gb(nonai_library.filed().root) < settings.min_free_disk_gb


def computer_busy_reason(cooldown_file: Path, settings: EncodeSettings, *,
                        asked_for: bool = False, ai_waiting: bool = False) -> str:
    checks = busy_checks(cooldown_file, settings, asked_for=asked_for, ai_waiting=ai_waiting)
    return next((reason for reason, applies in checks if applies()), "")


def busy_checks(cooldown_file: Path, settings: EncodeSettings, *, asked_for: bool,
                ai_waiting: bool) -> tuple[tuple[str, Callable[[], object]], ...]:
    return (
        ("user_present", lambda: not asked_for and user_present(settings)),
        # A live Topaz ffmpeg owns the graphics card, which the CPU reading never sees.
        ("topaz_busy", topaz_pids),
        ("low_ram", lambda: system_resources.available_ram_gb() < settings.min_available_ram_gb),
        ("ai_clips_waiting", lambda: ai_waiting),
        ("cooldown", lambda: not asked_for and _cooling_down(cooldown_file, settings)),
        (topaz.SIGN_IN_EXPIRED, topaz.sign_in_expired),
    )


def _cooling_down(cooldown_file: Path, settings: EncodeSettings) -> bool:
    since_last_encode = time.time() - nonai_job.last_encode_ended_at(cooldown_file)
    return since_last_encode < settings.cooldown_minutes * 60


def user_present(settings: EncodeSettings, *, idle_seconds=None,
                 session_is_live: Callable[[], bool] = live_session.is_live) -> bool:
    if session_is_live():
        return True
    try:
        idle = (idle_seconds or seconds_since_input)()
    except OSError:
        return True
    return idle < settings.reading_pause_seconds
