from __future__ import annotations

import logging
from dataclasses import dataclass

from app_support import funscript

import config
from util import ffprobe, origenerator_gallery, provenance, run_reads, script_library, sidecar
from util.library_records import CLIP_BLOCK
from util.media_files import library_videos
from util.stage_result import StageResult

log = logging.getLogger(__name__)


@dataclass
class ClipScriptsResult(StageResult):
    written: int = 0
    already_scripted: int = 0
    no_scene_script: int = 0
    no_motion_in_window: int = 0
    unprobeable: int = 0
    unmatched_clip: int = 0


def run() -> ClipScriptsResult:
    result = ClipScriptsResult()

    log.info("=== Stage: scene funscripts -> carved clips ===")
    cut_from = origenerator_gallery.full_videos_cut_from()
    for video in run_reads.videos_in(config.VIDEO_LIBRARY_DIR, library_videos):
        if not isinstance(sidecar.read(sidecar.sidecar_path(video)).get(CLIP_BLOCK), dict):
            continue

        link = cut_from.get(video)
        if link is None:
            result.unmatched_clip += 1
            continue
        scene, offset = link.full_video, link.seconds_in

        destination = script_library.script_path_for_video(video)
        if destination.exists():
            result.already_scripted += 1
            continue

        scene_script = script_library.script_path_for_video(scene)
        if not scene_script.is_file():
            result.no_scene_script += 1
            continue

        clips_own_length = ffprobe.duration_seconds(video)
        if clips_own_length is None:
            result.unprobeable += 1
            log.warning("UNPROBEABLE clip, cannot size its script window: %s", video)
            continue

        trimmed = script_library.trim(funscript.read(scene_script), offset, clips_own_length)
        if _drives_nothing(trimmed):
            result.no_motion_in_window += 1
            log.info("NO MOTION for clip window, leaving unscripted: %s", video)
            continue

        funscript.write(destination, script_library.stamped_in_its_own_metadata(trimmed, provenance.CLIP_SCRIPTS))
        result.written += 1
        log.info("TRIM SCRIPT  %s  ->  %s", scene_script, destination)

    log.info(
        "Clip scripts done. Written: %d, Already scripted: %d, Scene unscripted: %d, "
        "No motion in window: %d, Unprobeable: %d, Clip unmatched: %d",
        result.written,
        result.already_scripted,
        result.no_scene_script,
        result.no_motion_in_window,
        result.unprobeable,
        result.unmatched_clip,
    )
    return result


def _drives_nothing(script: dict) -> bool:
    return len(funscript.actions_of(script)) <= 1
