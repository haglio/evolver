from __future__ import annotations

import json
import logging
import sqlite3
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from enum import Enum, auto
from functools import partial
from pathlib import Path

from app_support import library_layout, live_session
from app_support.bell import ListeningBell
from app_support.gallery_rows import VideoRows

import config
from tasks import originals_to_enhance, prompt_scrape
from tasks.origenerator_commands import GalleryRecords
from util import (
    ffprobe,
    genau_flicks,
    geometries,
    lanes,
    mp4_index,
    origenerator_gallery,
    provenance,
    system_resources,
    topaz,
)
from util.alert import show_error
from util.media_files import (
    ListedSizes,
    child_dirs,
    is_finalized_video_file,
    library_videos,
    partial_path,
    remove_partial_files,
    retry_while_in_use,
    take_its_place,
)
from util.origenerator_gallery import EVOLVER_UPSCALE, UPSCALE_PROVENANCE
from util.stage_result import StageResult

log = logging.getLogger(__name__)



class SessionBegan(Exception):
    pass

_SORTED_DEPTH = 3


@dataclass
class UpscaleResult(StageResult):
    processed: int = 0
    failed: int = 0
    stopped_at_budget: int = 0
    deferred_low_disk: bool = False
    pending_after_run: int = 0

    @property
    def ok(self) -> bool:
        return not self.failed

    @property
    def needs_an_eye(self) -> bool:
        return self.deferred_low_disk


@dataclass(frozen=True)
class UpscaleFolders:
    sorted: Path
    origenerator: Path
    unfinished: Path
    reorganized_items: Path | None = None

    @classmethod
    def configured(cls, **given: Path | None) -> UpscaleFolders:
        defaults = {
            "sorted": config.SORTED_DIR,
            "origenerator": config.ORIGENERATOR_PROJECT_DIR,
            "unfinished": config.AI_UNFINISHED_ENCODES_DIR,
            "reorganized_items": lanes.reorganized_items(),
        }
        return cls(**_given_or_configured(given, defaults))

    @property
    def enhanced(self) -> tuple[Path, ...]:
        if self.reorganized_items is None:
            return lanes.upscale_folders()
        return (self.reorganized_items / library_layout.ENHANCED,)

    @property
    def disk_filled(self) -> Path:
        return lanes.kino_upscales_dir() if self.reorganized_items is None else self.reorganized_items


@dataclass(frozen=True)
class LowDiskWarning:
    floor_gb: float
    dismissed_file: Path

    @classmethod
    def configured(cls, **given: float | Path | None) -> LowDiskWarning:
        defaults = {
            "floor_gb": config.LOW_DISK_WARNING_GB,
            "dismissed_file": config.LOW_DISK_WARNING_DISMISSED_FILE,
        }
        return cls(**_given_or_configured(given, defaults))


@dataclass(frozen=True)
class Listeners:
    on_progress: Callable[[int, int], None] = lambda done, queued: None
    on_filed: Callable[[str, Path], None] = lambda source, upscale: None


def _given_or_configured(given: dict, defaults: dict) -> dict:
    unknown = given.keys() - defaults.keys()
    if unknown:
        raise TypeError(f"unknown setting: {', '.join(sorted(unknown))}")
    return {name: default if given.get(name) is None else given[name]
            for name, default in defaults.items()}


class _Outcome(Enum):
    UPSCALED = auto()
    FAILED = auto()
    BUDGET_SPENT = auto()
    SESSION_BEGAN = auto()


@dataclass(frozen=True)
class _Budget:
    run_seconds: float
    min_start_remaining_seconds: float
    started_at: float

    @classmethod
    def starting_now(cls) -> _Budget:
        return cls(max(config.UPSCALE_RUN_BUDGET_SECONDS, 0),
                   max(config.UPSCALE_MIN_START_REMAINING_SECONDS, 0), time.monotonic())

    def elapsed(self) -> float:
        return time.monotonic() - self.started_at

    def remaining(self) -> float:
        return self.run_seconds - self.elapsed()

    def too_little_left_for_another(self, already_worked: bool) -> bool:
        return bool(self.run_seconds and already_worked
                    and self.remaining() < self.min_start_remaining_seconds)

    def encode_timeout(self) -> float | None:
        return max(self.remaining(), 1) if self.run_seconds else None


def run(
    *,
    priority_files: list[Path] | None = None,
    max_items: int | None = None,
    listeners: Listeners | None = None,
    folders: UpscaleFolders | None = None,
    low_disk: LowDiskWarning | None = None,
    gallery: GalleryRecords | None = None,
    session_is_live: Callable[[], bool] = live_session.is_live,
) -> UpscaleResult:
    listeners = Listeners() if listeners is None else listeners
    gallery = GalleryRecords() if gallery is None else gallery
    folders = UpscaleFolders.configured() if folders is None else folders
    low_disk = LowDiskWarning.configured() if low_disk is None else low_disk
    result = UpscaleResult()
    budget = _Budget.starting_now()

    _prepare_the_lane_folders(folders, low_disk)

    env = topaz.environment()
    candidates = collect_queued_videos(folders, priority_files=priority_files)
    total_pending = len(candidates)
    if max_items is not None:
        candidates = candidates[:max_items]
    log.info(
        "Queued %d pending video(s); processing up to %d this run (budget %.1f min, keep %.1f min buffer)",
        total_pending,
        len(candidates),
        budget.run_seconds / 60 if budget.run_seconds else 0,
        budget.min_start_remaining_seconds / 60 if budget.min_start_remaining_seconds else 0,
    )

    for candidate in candidates:
        stopping = _why_stop_before_another(bool(result.processed or result.failed), budget, low_disk,
                                            session_is_live, folders.disk_filled)
        if stopping == _LOW_DISK:
            result.deferred_low_disk = True
            result.pending_after_run = total_pending - result.processed - result.failed
        if stopping:
            break

        def filed(out: Path, settings: topaz.Settings, source: str = candidate[1],
                  in_file: Path = candidate[0]) -> None:
            listeners.on_filed(source, out)
            if source != lanes.GENAUMACHER_SOURCE:
                _record_the_upscale(out, settings, gallery)
            if in_file.parent == out.parent:
                genau_flicks.take_the_place_of(in_file, out)
            _take_the_sent_copy_out_of_the_inbox(in_file)
            genau_flicks.save_the_sound_it_lacks(out)

        outcome = _upscale_one(candidate, env, folders, budget, filed, session_is_live)
        if outcome is _Outcome.SESSION_BEGAN:
            break
        if outcome is _Outcome.UPSCALED:
            result.processed += 1
        elif outcome is _Outcome.FAILED:
            result.failed += 1
        else:
            result.stopped_at_budget += 1
        listeners.on_progress(result.processed + result.failed, len(candidates))
        if outcome is _Outcome.BUDGET_SPENT:
            break

    if not result.deferred_low_disk:
        result.pending_after_run = max(total_pending - result.processed - result.failed, 0)

    log.info("")
    log.info("Done.")
    log.info("Enhanced: %d", result.processed)
    log.info("Failed: %d", result.failed)
    if result.pending_after_run:
        log.info("Pending after this run: %d", result.pending_after_run)
    return result


_LOW_DISK = "low_disk"


def _take_the_sent_copy_out_of_the_inbox(original: Path) -> None:
    sent = library_layout.sent_copy_of(original)
    if sent is None:
        return
    sent.unlink(missing_ok=True)
    lanes.delete_the_record_of(sent)


def _why_stop_before_another(already_worked: bool, budget: _Budget, low_disk: LowDiskWarning,
                             session_is_live: Callable[[], bool], disk_filled: Path) -> str:
    if session_is_live():
        log.info("Stopping enhancing before starting another video: a Funestra is playing.")
        return "session_live"
    if budget.too_little_left_for_another(already_worked):
        log.info(
            "Stopping enhancing before starting another video to stay under the run budget "
            "(elapsed %.1f min, remaining %.1f min).",
            budget.elapsed() / 60,
            max(budget.remaining(), 0) / 60,
        )
        return "budget"
    if system_resources.free_gb(disk_filled) < low_disk.floor_gb:
        _show_low_disk_warning(disk_filled, low_disk.floor_gb, low_disk.dismissed_file)
        log.warning("Stopping enhancing early due to low free disk space.")
        return _LOW_DISK
    return ""


def _prepare_the_lane_folders(folders: UpscaleFolders, low_disk: LowDiskWarning):
    if folders.reorganized_items is None:
        kino = lanes.kino_upscales_dir()
        for geometry in geometries.SORTED:
            (kino / geometry).mkdir(parents=True, exist_ok=True)
        lanes.kino_lane().trash.mkdir(parents=True, exist_ok=True)
    removed_partial_outputs = remove_partial_files(folders.unfinished, log)
    if system_resources.free_gb(folders.disk_filled) >= low_disk.floor_gb:
        _bring_back_the_low_disk_warning(low_disk.dismissed_file)

    log.info("=== Stage: enhance ===")
    log.info("OUT: %s", ", ".join(str(folder) for folder in folders.enhanced))
    if removed_partial_outputs:
        log.info("Removed %d stale partial output file(s)", removed_partial_outputs)


def _upscale_one(candidate: tuple[Path, str, str], env: dict, folders: UpscaleFolders,
                 budget: _Budget, filed: Callable[[Path, topaz.Settings], None],
                 session_is_live: Callable[[], bool] = live_session.is_live) -> _Outcome:
    in_file, source, geometry = candidate
    out = _enhanced_version_of(in_file, source, geometry)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = partial_path(folders.unfinished, in_file.stem)
    tmp.parent.mkdir(parents=True, exist_ok=True)

    log.info("Process: %s -> %s  [%s/%s]", in_file.name, out.name, geometry, source)

    settings = _settings_for(in_file, source, geometry, folders.origenerator)

    ffmpeg_ok = False
    try:
        ffmpeg_ok = _run_ffmpeg(in_file, tmp, env, settings, timeout=budget.encode_timeout(),
                                session_is_live=session_is_live)
    except SessionBegan:
        log.info("A Funestra started playing; stopped this encode and left the video queued: %s", in_file)
        tmp.unlink(missing_ok=True)
        return _Outcome.SESSION_BEGAN
    except subprocess.TimeoutExpired:
        log.info(
            "Run budget spent after %.1fs; stopped this encode and left the video queued: %s",
            budget.elapsed(), in_file,
        )
        tmp.unlink(missing_ok=True)
        return _Outcome.BUDGET_SPENT
    except OSError:
        log.exception("FAILED (ffmpeg launch error): %s", in_file)
    except ValueError:
        log.exception("FAILED (its size could not be read): %s", in_file)

    if not ffmpeg_ok:
        tmp.unlink(missing_ok=True)
        log.info("FAILED (ffmpeg error): %s", in_file)
        return _Outcome.FAILED
    return _promote_the_output(in_file, tmp, out, lambda: filed(out, settings))


def _promote_the_output(in_file: Path, tmp: Path, out: Path,
                        filed: Callable[[], None]) -> _Outcome:
    if not (tmp.exists() and tmp.stat().st_size > 0):
        tmp.unlink(missing_ok=True)
        log.info("FAILED (empty output): %s", in_file)
        return _Outcome.FAILED
    mp4_index.put_the_index_in_front(tmp)
    try:
        retry_while_in_use(partial(take_its_place, tmp, out))
    except OSError as refused:
        log.info("FAILED (it could not be put in place, %s): %s", refused, out)
        return _Outcome.FAILED
    else:
        log.info("Wrote: %s", out)
        filed()
        return _Outcome.UPSCALED
    finally:
        tmp.unlink(missing_ok=True)


def has_pending_work(priority_files: list[Path] | None = None) -> bool:
    return bool(collect_queued_videos(UpscaleFolders.configured(),
                                      priority_files=priority_files, limit=1))


def collect_queued_videos(
    folders: UpscaleFolders,
    priority_files: list[Path] | None = None,
    limit: int | None = None,
) -> list[tuple[Path, str, str]]:
    candidates: list[tuple[Path, str, str]] = []
    remakes: list[tuple[Path, str, str]] = []
    seen: set[Path] = set()
    made_by = _WhatMadeTheUpscales()
    listed = ListedSizes()

    waiting = (_waiting_in_todays_library(folders.sorted, priority_files or [])
               if folders.reorganized_items is None else
               ((*original, True) for original in originals_to_enhance.queued(
                   folders.reorganized_items, genau_source=lanes.genau_source(),
                   still_sent=originals_to_enhance.still_sent())))
    for in_file, source, geometry, listed_there in waiting:
        if in_file in seen or not (listed_there or in_file.exists()):
            continue
        seen.add(in_file)
        due = _due(in_file, source, geometry, made_by, listed)
        if due is _Due.REMADE:
            remakes.append((in_file, source, geometry))
        elif due is _Due.MADE:
            candidates.append((in_file, source, geometry))
            if limit is not None and len(candidates) >= limit:
                return candidates

    pending = candidates + remakes
    return pending if limit is None else pending[:limit]


def _waiting_in_todays_library(sorted_dir: Path,
                               priority_files: list[Path]) -> Iterator[tuple[Path, str, str, bool]]:
    for in_file in priority_files:
        try:
            rel = in_file.relative_to(sorted_dir)
        except ValueError:
            continue
        if len(rel.parts) < _SORTED_DEPTH:
            continue
        source, geometry = rel.parts[0], rel.parts[1]
        if geometry in geometries.SORTED and is_finalized_video_file(in_file):
            yield in_file, source, geometry, False

    for source_dir in child_dirs(sorted_dir):
        source = source_dir.name
        for geometry in geometries.SORTED:
            in_root = sorted_dir / source / geometry
            if in_root.is_dir():
                for in_file in library_videos(in_root):
                    yield in_file, source, geometry, True

    for flick in lanes.flicks_never_upscaled():
        yield flick.video, flick.source, ffprobe.geometry_of(flick.video), True


def _run_ffmpeg(in_file: Path, tmp: Path, env: dict, settings: topaz.Settings,
                timeout: float | None = None, *, popen=subprocess.Popen,
                session_is_live: Callable[[], bool] = live_session.is_live,
                when_one_begins: Callable[[Callable[[], None]], ListeningBell] = live_session.when_one_begins) -> bool:
    encode = popen(
        topaz.command(in_file, tmp, settings), env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS,
    )
    began = threading.Event()

    def make_way() -> None:
        began.set()
        encode.kill()

    listening = when_one_begins(make_way)
    try:
        if session_is_live():
            make_way()
        try:
            code = encode.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            _end(encode)
            raise
    finally:
        listening.close()
    if began.is_set():
        raise SessionBegan
    return code == 0


def _end(encode) -> None:
    encode.kill()
    encode.wait()


_MadeBy = Callable[[Path], "dict | None"]


class _WhatMadeTheUpscales:
    def __init__(self) -> None:
        self._read: _MadeBy | None = None

    def __call__(self, upscaled: Path) -> dict | None:
        if self._read is None:
            self._read = _what_the_gallery_says_made_each_upscale()
        return self._read(upscaled)


def _what_the_gallery_says_made_each_upscale() -> _MadeBy:
    try:
        rows = origenerator_gallery.rows(("prompt_id", "output_files"),
                                         optional=(EVOLVER_UPSCALE, UPSCALE_PROVENANCE))
    except FileNotFoundError:
        return lambda _upscaled: None
    except sqlite3.Error:
        log.warning("Could not read Origenerator's gallery; no video is enhanced again this run "
                    "for newer settings.", exc_info=True)
        return lambda _upscaled: None
    row_of, by_id = VideoRows(rows), {row["prompt_id"]: row for row in rows}

    def made_by(upscaled: Path) -> dict | None:
        row = by_id.get(row_of(upscaled))
        if row is None:
            return None
        try:
            stamp = json.loads(row.get(UPSCALE_PROVENANCE) or "{}")
        except ValueError:
            return {}
        return stamp if isinstance(stamp, dict) else {}

    return made_by


def _made_by_superseded_settings(source: str, upscaled: Path, made_by: _MadeBy) -> bool:
    if not lanes.sent_by_origenerator(source):
        return False
    stamp = made_by(upscaled)
    if stamp is None:
        return False
    current = topaz.AI_UPSCALE_ORIGENERATOR
    return (stamp.get(provenance.METHOD), stamp.get(provenance.METHOD_VERSION)) != (current.name, current.version)


def _settings_for(in_file: Path, source: str, geometry: str,
                  origenerator_dir: Path) -> topaz.Settings:
    if source == lanes.GENAUMACHER_SOURCE:
        return topaz.framed(topaz.GENAU_FLICK_UPSCALE, geometry,
                            video_size=ffprobe.video_dimensions(in_file))
    if lanes.sent_by_origenerator(source):
        return topaz.framed(topaz.AI_UPSCALE_ORIGENERATOR, geometry,
                            video_fps=ffprobe.frame_rate(in_file),
                            generated_fps=origenerator_gallery.generated_fps(origenerator_dir, in_file))
    if _is_t2v_provider(source, geometry, in_file.stem, _enhanced_version_of(in_file, source, geometry)):
        return topaz.AI_UPSCALE_T2V
    return topaz.AI_UPSCALE


def _record_the_upscale(out: Path, settings: topaz.Settings, gallery: GalleryRecords) -> None:
    stamp = provenance.by_evolver(method=settings.name, method_version=settings.version)
    answer = gallery.upscaled(out, stamp)
    if answer is None or not answer.done:
        log.warning("Origenerator's gallery did not record what made %s", out)


def _is_t2v_provider(source: str, geometry: str, stem: str, upscaled: Path | None = None) -> bool:
    if source != config.PROVIDER_SOURCE:
        return False
    upscaled = lanes.upscale_of(source, geometry, stem) if upscaled is None else upscaled
    for told in (prompt_scrape.made_from_words_alone, origenerator_gallery.made_from_words_alone):
        said = told(upscaled)
        if said is not None:
            return said
    return False


class _Due(Enum):
    NOTHING = auto()
    MADE = auto()
    REMADE = auto()


def _enhanced_version_of(in_file: Path, source: str, geometry: str) -> Path | None:
    return lanes.enhanced_of(in_file) or lanes.upscale_of(source, geometry, in_file.stem)


def _due(in_file: Path, source: str, geometry: str, made_by: _MadeBy, listed: ListedSizes) -> _Due:
    out = _enhanced_version_of(in_file, source, geometry)
    if out is None:
        return _Due.NOTHING
    if not (_already_made(source, in_file.stem, listed) or _among_the_enhanced_or_the_trash(in_file, listed)):
        return _Due.MADE
    if listed.size(out) is not None and _made_by_superseded_settings(source, out, made_by):
        return _Due.REMADE
    return _Due.NOTHING


def _among_the_enhanced_or_the_trash(original: Path, listed: ListedSizes) -> bool:
    enhanced = lanes.enhanced_of(original)
    return enhanced is not None and any(listed.size(spot) for spot in (
        enhanced, *library_layout.everywhere_filed(library_layout.filed_again(enhanced, stage=library_layout.TRASH))))


class UpscalesLookedAt:
    def __init__(self) -> None:
        self._made_by = _WhatMadeTheUpscales()
        self._listed = ListedSizes()

    def awaits_its_upscale(self, sorted_copy: Path, source: str, geometry: str) -> bool:
        return _due(sorted_copy, source, geometry, self._made_by, self._listed) is not _Due.NOTHING


def awaits_its_upscale(sorted_copy: Path, source: str, geometry: str) -> bool:
    return UpscalesLookedAt().awaits_its_upscale(sorted_copy, source, geometry)


def _already_made(source: str, sorted_stem: str, listed: ListedSizes | None = None) -> bool:
    listed = ListedSizes() if listed is None else listed
    made = {lanes.upscale_of(source, geometry, sorted_stem) for geometry in geometries.SORTED} - {None}
    return any(listed.size(spot) for upscale in made for spot in (upscale, lanes.in_trash(upscale)))


def _show_low_disk_warning(upscales_dir: Path, floor_gb: float, dismissed: Path) -> None:
    if dismissed.exists():
        return
    free_gb = system_resources.free_gb(upscales_dir)
    clicked_dismiss = show_error(
        "Evolver - Low disk space",
        (
            "Evolver paused enhancing because free disk space is below the configured safety floor.\n\n"
            f"Enhanced videos folder: {upscales_dir}\n"
            f"Free space: {free_gb:.1f} GiB\n"
            f"Required floor: {floor_gb:.1f} GiB\n\n"
            f"Check the log for details:\n{config.LOG_FILE}"
        ),
        dismissible=True,
    )
    if clicked_dismiss:
        dismissed.parent.mkdir(parents=True, exist_ok=True)
        dismissed.touch()
        log.info("The low-disk warning was dismissed until a run finds room on the drive again.")


def _bring_back_the_low_disk_warning(dismissed: Path) -> None:
    try:
        dismissed.unlink()
    except FileNotFoundError:
        return
    log.info("The drive has room again, so the low-disk warning will show the next time it runs low.")
