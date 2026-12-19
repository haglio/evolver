from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType

from app_support import library_layout, topaz
from app_support.subprocess_utils import hidden_subprocess_kwargs

import check_correspondence
import check_duplicate_sizes
import config
from tasks import (
    arrivals,
    bookmarks_sync,
    clip_scripts,
    fit_videos,
    funscript_drafts,
    nonai_queue,
    nonai_request,
    nonai_upscale,
    nonai_upscale_queue,
    origenerator_commands,
    pcloud_stuck,
    prompt_scrape,
    provenance_sweep,
    scene_scripts,
    scripts_sync,
    sort,
    stray_files,
    video_kinds,
    watch_weights,
)
from tasks.origenerator_commands import DowntimeResult
from tasks.scripts_sync import ScriptsSyncResult
from tasks.sort import SortResult
from util import (
    alert,
    origenerator_gallery,
    out_of_time,
    run_lock,
    run_log,
    run_reads,
    system_resources,
)
from util import upscale_queue as upscale_queue_shape
from util.stage_result import StageResult

COMPLETED = "completed"
WARNING = "warning"
ERROR = "error"
SKIPPED = "skipped"

FLICK_WORDS = config.GENAU_FLICK_WORDS
_FLICK = FLICK_WORDS[0]
_ORIGENERATOR_TRAINING = "origenerator_training"


@dataclass(frozen=True)
class Skipped(StageResult):
    skip_reason: str


@dataclass
class ThisRun:
    nonai_enabled: bool | None = None
    outcomes: dict[str, StageResult | Skipped] = field(default_factory=dict)
    reads: run_reads.RunReads = field(default_factory=run_reads.RunReads)

    def outcome_of(self, key: str) -> StageResult | Skipped | None:
        return self.outcomes.get(key)


@dataclass(frozen=True)
class Stage:
    key: str
    label: str
    tooltip: str
    color: tuple[int, int, int]
    run: Callable[[ThisRun], StageResult | Skipped]
    moves_no_videos: bool = False


@dataclass(frozen=True)
class Section:
    heading: str
    stages: tuple[Stage, ...]


def _upscale_non_ai(this_run: ThisRun) -> StageResult:
    nonai_enabled = this_run.nonai_enabled
    allow_start = bool(nonai_enabled and not _should_skip_upscale_due_to_cpu(logging.getLogger(__name__)))
    return nonai_upscale.run(mode=nonai_upscale.RunMode(
        allow_start=allow_start, stop=nonai_enabled is False,
        presence_managed=nonai_enabled is True,
        take_requests=nonai_enabled is not None))


def _make_funscripts(this_run: ThisRun) -> StageResult | Skipped:
    installed_in = config.GOBLINSCRIPT_DIR
    goblin = None if installed_in is None else funscript_drafts.Goblin(installed_in)
    drafting = funscript_drafts.Drafting.kept_in(config.LOCAL_STATE_DIR)
    reason = funscript_drafts.hold_off_reason(goblin=goblin, drafting=drafting)
    if reason:
        return Skipped(reason)
    if _origenerator_holds_the_graphics_card(this_run):
        return Skipped(_ORIGENERATOR_TRAINING)
    library = funscript_drafts.Library(
        videos=config.VIDEO_LIBRARY_DIR, sorted_videos=config.SORTED_DIR, gallery=config.ORIGENERATOR_DB_PATH,
        origenerator_videos=config.ORIGENERATOR_VIDEOS_DIR, origenerator_scripts=config.ORIGENERATOR_SCRIPTS_DIR,
        actions_given_no_funscript=config.VIDEO_ACTIONS_GIVEN_NO_FUNSCRIPT,
        flick_workflows=origenerator_gallery.flick_workflows(origenerator_gallery.origenerators_checkout()))
    return funscript_drafts.run(library=library, goblin=goblin, drafting=drafting)


def _origenerator_holds_the_graphics_card(this_run: ThisRun) -> bool:
    downtime = this_run.outcome_of("origenerator_downtime")
    return isinstance(downtime, DowntimeResult) and downtime.holds_the_graphics_card


def _verify(_this_run: ThisRun) -> StageResult:
    return check_correspondence.run(show_popup=True, reorganized_items=_reorganized_items())


def _filing() -> library_layout.Filing:
    return config.FILING


def _reorganized_items() -> Path | None:
    return _filing().reorganized_items


def _sort_inbox() -> SortResult:
    return sort.run() if _reorganized_items() is None else arrivals.run(_reorganized_items())


def _only_until_the_library_is_reorganized(work: Callable[[], StageResult],
                                           nothing_done: Callable[[], StageResult]) -> StageResult:
    return nothing_done() if _filing().reorganized else work()


SECTIONS: tuple[Section, ...] = (
    Section("Housekeeping", (
        Stage("pcloud_stuck", "Clear stuck pCloud changes",
              "Start pCloud if it is not running, since every later stage needs its drive, then finish or clear each change pCloud gave up syncing after six tries -- a deletion it never made "
              "in the cloud, an upload it never finished -- so no new file saved under that name becomes a "
              "conflicted copy; pCloud stops for a few seconds while its list is cleared, and only when it "
              "has nothing else to sync",
              (0xFF, 0x77, 0x00), run=lambda _: pcloud_stuck.run(items=_filing().items),
              moves_no_videos=True),
        Stage("strays", "Handle stray files",
              "Fix a video whose file name has no dot before its extension, move a funscript found among the videos to its place in the scripts folder -- marking one Origenerator handed over as a script no person wrote -- and report any other file there that is not a video",
              (0x0A, 0x12, 0x2C), run=lambda _: stray_files.run()),
        Stage("watch_weights", "Update weights",
              "Add up the completions, skips and locks Fun Time and Warm Gun recorded for each library video and save the total, as the weight both apps shuffle by, in Origenerator's gallery for an AI video and on its sidecar for any other, and mark the phone's favorites in the same places",
              (0xB5, 0xE6, 0x1D),
              run=lambda _: watch_weights.run(
                  tell_the_gallery=origenerator_commands.write_gallery_entries),
              moves_no_videos=True),
    )),
    Section("AI videos", (
        Stage("metadata", "Transfer prompts",
              "Read the prompt each AI video in `1_sorted` was made from and hand it to Origenerator's gallery",
              (0x14, 0x7D, 0x3C), run=lambda _: prompt_scrape.run(reorganized_items=_reorganized_items())),
        Stage("sort", "Sort inbox",
              "Move AI videos from `0_inbox` into `1_sorted`, filed by where they came from and by portrait or landscape",
              (0x38, 0x6A, 0x9C), run=lambda _: _sort_inbox()),
        Stage("origenerator_downtime", "Origenerator downtime tasks",
              "While Origenerator is closed, put its library right (files that moved, new files, "
              "records missing something) and start the work it leaves for then: the experiments "
              "and other runs it used to hand ComfyUI as it closed. Making funscripts waits while a LoRA "
              "started with Origenerator's Train button is still training, since the training needs "
              "the graphics card",
              (0x30, 0xD0, 0x40), run=lambda _: origenerator_commands.run_downtime()),
        Stage("verify", "Correspondence check",
              f"Verify every enhanced video and {_FLICK} has the video it was made from, and no enhanced name is in more than one place",
              (0xFF, 0x9D, 0x83), run=_verify),
        Stage("bookmarks", "Bookmarks sync",
              "Copy the web page of each favorite AI video from another site into a folder on Chrome's "
          "bookmarks bar",
              (0x4B, 0x96, 0x88), run=lambda _: bookmarks_sync.run(),
              moves_no_videos=True),
    )),
    Section("Non-AI videos", (
        Stage("upscale_non_ai", "Enhance non-AI videos",
              "Enhance one `2D/non_AI` video at a time with Topaz, to 60fps and toward 4K, while you are away from the computer, and pause it when you come back",
              (0x76, 0x67, 0x47), run=_upscale_non_ai),
        Stage("video_types", "Set video kinds",
              f"Record on each non-AI video's sidecar whether it is a Genau {_FLICK}, a clip or a full video "
              "-- a clip being one cut from a scene, one in a folder of clips, or one of ten seconds or less -- "
              "with how long it runs and whether it is portrait or landscape",
              (0x2B, 0x2B, 0xE8), run=lambda _: video_kinds.run(),
              moves_no_videos=True),
        Stage("provenance", "Set video sources",
              "Record on each non-AI video's sidecar what made it -- which app, which version of its code, which Topaz settings -- reading the note Topaz wrote into each enhanced video, and marking unknown whatever it cannot say",
              (0xEE, 0x00, 0xBB), run=lambda _: provenance_sweep.run(),
              moves_no_videos=True),
        Stage("fit_videos", "Fit videos to Funestras",
              f"Measure any black margins drawn into each non-AI video and Genau {_FLICK}, so Fun Time "
              "can zoom past them the first time the video plays; VR videos are left alone",
              (0x00, 0xC8, 0xC8), run=lambda _: fit_videos.run(),
              moves_no_videos=True),
        Stage("dupes", "Duplicate check",
              "Find likely duplicate videos in the `non_AI` folder by their exact file size",
              (0xCA, 0x94, 0xDB), run=lambda _: check_duplicate_sizes.run(show_popup=True),
              moves_no_videos=True),
    )),
    Section("Funscripts", (
        Stage("funscript_drafts", "Make funscripts",
              "Have GoblinScript draft a funscript for each video in the library that has none, newest first, "
              "marked as a script no person wrote; a Kino video and the `1_sorted` video it was made from "
              "get one funscript between them through Scripts sync, so the two are never drafted twice, "
              f"and a Genau {_FLICK} gets none",
              (0x00, 0x9E, 0xD8), run=_make_funscripts),
        Stage("clip_scripts", "Transfer scene funscripts to clips",
              "Cut each clip's funscript out of its scene's, from the point where the clip was found in the scene",
              (0xF6, 0x70, 0x99), run=lambda _: clip_scripts.run(),
              moves_no_videos=True),
        Stage("scene_scripts", "Transfer clip funscripts to scenes",
              "Give a scene with no funscript one that is mostly blank, holding the funscript of the clip cut from it, placed where the clip sits in the scene",
              (0xDE, 0xB8, 0xC6), run=lambda _: scene_scripts.run(),
              moves_no_videos=True),
        Stage("scripts", "Scripts sync",
              "Move funscripts so their folders match the video folders",
              (0xAD, 0x40, 0x35), run=lambda _: _only_until_the_library_is_reorganized(
                  lambda: scripts_sync.run(show_popup=True), ScriptsSyncResult),
              moves_no_videos=True),
    )),
)

STAGES: tuple[Stage, ...] = tuple(stage for section in SECTIONS for stage in section.stages)

ALL_STAGES = tuple(stage.key for stage in STAGES)
TAKEN_OUT_STAGE_LABELS = MappingProxyType({
    "labels": "Transfer actions",
    "purge": "Purge Trash",
    "references": "Follow moved videos",
    "group_non_ai": "Group non-AI video versions",
    "title_non_ai": "Title non-AI videos",
    "withdrawn": "Delete unsent videos",
    "upscale": "Enhance AI videos",
    "genau_deliver": "Genau delivery",
})
STAGE_LABELS = MappingProxyType({stage.key: stage.label for stage in STAGES})
STAGE_TOOLTIPS = MappingProxyType({stage.key: stage.tooltip for stage in STAGES})
STAGE_SECTION = MappingProxyType({stage.key: section.heading for section in SECTIONS for stage in section.stages})
STAGE_NUMBER = MappingProxyType({stage.key: number for number, stage in enumerate(STAGES, start=1)})


def stage_label(stage_key: str) -> str:
    return STAGE_LABELS.get(stage_key) or TAKEN_OUT_STAGE_LABELS.get(stage_key, stage_key)


@dataclass
class StageRecord:
    name: str
    status: str
    duration_seconds: float
    result: object | None = None
    skip_reason: str | None = None
    ran_out_of_time: bool = False


@dataclass
class PipelineResult:
    stages: list[StageRecord] = field(default_factory=list)
    has_errors: bool = False
    duration_seconds: float = 0.0
    started_at: datetime = field(
        default_factory=lambda: datetime.now(UTC))
    log_start: int | None = None
    log_end: int | None = None


class _StopRequested(Exception):
    pass


def setup_logging():
    log_file = config.LOG_FILE
    log_file.parent.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    if any(isinstance(handler, logging.FileHandler)
           and handler.baseFilename == os.path.abspath(log_file)
           for handler in root.handlers):
        return

    handler = logging.FileHandler(log_file, encoding="utf-8")
    handler.setFormatter(logging.Formatter(
        "[%(asctime)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))
    root.addHandler(handler)


def check_dependencies():
    topaz_ffmpeg = Path(topaz.ffmpeg())
    if not topaz_ffmpeg.is_file():
        raise RuntimeError(f"Topaz ffmpeg not found: {topaz_ffmpeg}")
    probe = subprocess.run(["ffprobe", "-version"], capture_output=True, check=False,
                           **hidden_subprocess_kwargs())
    if probe.returncode != 0:
        raise RuntimeError("ffprobe not found in PATH")


def throttle_nonai_to_presence() -> str:
    return nonai_upscale.throttle_to_presence()


def upscale_queue() -> upscale_queue_shape.UpscaleQueue:
    return nonai_upscale_queue.current()


def upscale_queue_again(queue: upscale_queue_shape.UpscaleQueue) -> upscale_queue_shape.UpscaleQueue:
    return nonai_upscale_queue.again(queue)


def arrange_upscale_queue(videos: list[str]) -> None:
    nonai_queue.pin_ahead(config.NONAI_PIN_LIST, videos)


def upscale_now(video: str) -> None:
    nonai_request.request_now(video)


def upscale_next(video: str) -> None:
    nonai_request.put_first(video)


def withdraw_upscale_now() -> None:
    nonai_request.withdraw_request()


@dataclass(frozen=True)
class _Watchers:
    on_start: Callable[[str], None] | None
    on_complete: Callable[[StageRecord], None] | None
    should_stop: Callable[[], bool] | None
    tell_of_changes: Callable[[str], None]
    on_begin: Callable[[datetime, int | None], None] | None = None


def run_pipeline(
    on_stage_start: Callable[[str], None] | None = None,
    on_stage_complete: Callable[[StageRecord], None] | None = None,
    nonai_enabled: bool | None = None,
    should_stop: Callable[[], bool] | None = None,
    *,
    stages: Sequence[Stage] = STAGES,
    tell_of_changes: Callable[[str], None] | None = None,
    on_run_start: Callable[[datetime, int | None], None] | None = None,
) -> PipelineResult:
    this_run = ThisRun(nonai_enabled=nonai_enabled)
    watchers = _Watchers(on_stage_start, on_stage_complete, should_stop,
                         tell_of_changes or _show_the_unmeant_changes, on_run_start)
    with run_lock.held(config.PIPELINE_LOCK_FILE):
        return _run_stages(stages, this_run, watchers)


def _run_stages(stages: Sequence[Stage], this_run: ThisRun, watchers: _Watchers) -> PipelineResult:
    log = logging.getLogger(__name__)
    pipeline_t0 = time.monotonic()
    started_at = datetime.now(UTC)
    log_path = config.LOG_FILE
    log_start = run_log.size(log_path)
    log.info(run_log.banner(run_log.run_id(started_at)))
    if watchers.on_begin:
        watchers.on_begin(started_at, log_start)

    records: list[StageRecord] = []
    try:
        with origenerator_commands.one_rewrite_of_the_phones_file():
            records.extend(_run_stage(stage, this_run, watchers) for stage in stages)
    except _StopRequested:
        log.warning("Stop requested; dropping the remaining stages after %d ran.", len(records))

    return PipelineResult(
        stages=records,
        has_errors=any(record.status == ERROR for record in records),
        duration_seconds=time.monotonic() - pipeline_t0,
        started_at=started_at,
        log_start=log_start,
        log_end=run_log.size(log_path),
    )


def _run_stage(stage: Stage, this_run: ThisRun, watchers: _Watchers) -> StageRecord:
    if watchers.should_stop is not None and watchers.should_stop():
        raise _StopRequested
    if watchers.on_start:
        watchers.on_start(stage.key)
    t0 = time.monotonic()
    this_run.reads.files_may_move(not stage.moves_no_videos)
    with run_reads.kept(this_run.reads), out_of_time.watched() as ran_out_of_time:
        outcome = stage.run(this_run)
    this_run.outcomes[stage.key] = outcome
    if outcome.skip_reason:
        return _told(watchers, StageRecord(stage.key, SKIPPED, 0.0, skip_reason=outcome.skip_reason))
    for message in outcome.unexpected_library_changes:
        watchers.tell_of_changes(message)

    record = StageRecord(stage.key, _status_of(outcome), time.monotonic() - t0, outcome,
                         ran_out_of_time=ran_out_of_time())
    _told(watchers, record)
    logging.getLogger(__name__).info("")
    return record


def _told(watchers: _Watchers, record: StageRecord) -> StageRecord:
    if watchers.on_complete:
        watchers.on_complete(record)
    return record


UNMEANT_CHANGES_TITLE = "Evolver - Unexpected library changes"


def _show_the_unmeant_changes(message: str) -> None:
    alert.show_error(UNMEANT_CHANGES_TITLE, message)


def _status_of(result: StageResult) -> str:
    if not result.ok:
        return ERROR
    return WARNING if result.needs_an_eye else COMPLETED


def main(*, stages: Sequence[Stage] = STAGES):
    setup_logging()
    log = logging.getLogger(__name__)

    try:
        check_dependencies()
    except RuntimeError as e:
        log.exception("Dependency check failed: %s", e)
        sys.exit(1)

    try:
        result = run_pipeline(stages=stages)
    except run_lock.Busy as busy:
        log.warning("Did not run: %s.", busy)
        sys.exit(1)
    sys.exit(1 if result.has_errors else 0)


def _should_skip_upscale_due_to_cpu(log: logging.Logger) -> bool:
    try:
        busy_percent = system_resources.measure_cpu_busy_percent(
            config.CPU_BUSY_SKIP_SAMPLE_SECONDS)
    except Exception:
        log.exception("CPU usage probe failed; proceeding with enhancing.")
        return False

    threshold = config.CPU_BUSY_SKIP_THRESHOLD_PCT
    log.info("CPU busy sample: %.1f%% (threshold %.1f%%)", busy_percent, threshold)
    return busy_percent >= threshold


if __name__ == "__main__":
    main()
