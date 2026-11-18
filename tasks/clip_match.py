from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from app_support.video_names import stable_title

from util import lanes, scene_links, sidecar
from util.frame_hashes import SAMPLE_FPS, Alignment, align, cut_from, frame_hashes, sample_frames
from util.library_records import (
    CLIP_BLOCK,
    CLIP_PERFORMER_FIELD,
    CLIP_SCENE_ID_FIELD,
    CLIP_SCENE_OFFSET_FIELD,
    VERSION_BLOCK,
    VERSION_GROUP_FIELD,
)
from util.media_files import file_size

log = logging.getLogger(__name__)

_TOKEN = re.compile(r"[a-z0-9]+")
_REPEATED_CHARACTER = re.compile(r"(.)\1+")


@dataclass
class ClipMatchResult:
    scenes: int = 0
    clips: int = 0
    matched: int = 0


def could_be_cut_from(clip_record: dict, scene: Path) -> bool:
    performer = _undoubled_tokens(str(clip_record.get(CLIP_PERFORMER_FIELD, "")))
    return bool(performer) and performer <= _undoubled_tokens(scene.stem)


def record(clip: Path, scene: Path, *, offset: float) -> None:
    def record_the_scene(payload: dict) -> dict:
        payload[CLIP_BLOCK] = {**scene_links.without_a_scene(payload.get(CLIP_BLOCK, {})),
                             **scene_links.link_to(scene), CLIP_SCENE_OFFSET_FIELD: offset}
        return payload

    sidecar.update(sidecar.sidecar_path(clip), record_the_scene)


def forget(clip: Path, scene: Path) -> None:
    def drop_the_match(payload: dict) -> dict | None:
        recorded = payload.get(CLIP_BLOCK)
        if not isinstance(recorded, dict) or not scene_links.names(recorded, scene):
            return None
        recorded.pop(CLIP_SCENE_ID_FIELD, None)
        recorded.pop(CLIP_SCENE_OFFSET_FIELD, None)
        return payload

    sidecar.update(sidecar.sidecar_path(clip), drop_the_match)


def run(
    *,
    videos: Iterable[Path] | None = None,
    fps: float = SAMPLE_FPS,
    sampler: Callable[[Path, float], np.ndarray] = sample_frames,
) -> ClipMatchResult:
    log.info("=== Batch: match carved clips to their scenes ===")
    videos = lanes.non_ai_videos() if videos is None else list(videos)
    payloads = {video: sidecar.read(sidecar.sidecar_path(video)) for video in videos}
    clips = [video for video in videos if isinstance(payloads[video].get(CLIP_BLOCK), dict)]
    scenes = _scene_cuts([video for video in videos if video not in set(clips)])
    families = _clip_families(clips, payloads)

    result = ClipMatchResult(scenes=len(scenes), clips=len(clips))
    hashed = _hashed_once(sampler, fps)
    matched = _best_scene_of_each_clip(scenes, clips, payloads, hashed, fps)
    for clip, found in matched.items():
        record(clip, found.scene, offset=found.alignment.offset)
    for clip, found in matched.items():
        _measure_the_rest_of_its_family(
            found.scene, [entry for entry in families[clip] if entry not in matched], hashed, fps)
    result.matched = len(matched)

    log.info("Clip match done. Scenes: %d, clips: %d, matched: %d",
             result.scenes, result.clips, result.matched)
    return result


def _hashed_once(
    sampler: Callable[[Path, float], np.ndarray], fps: float,
) -> Callable[[Path], np.ndarray]:
    hashes: dict[Path, np.ndarray] = {}

    def hashed(video: Path) -> np.ndarray:
        if video not in hashes:
            hashes[video] = frame_hashes(sampler(video, fps))
        return hashes[video]

    return hashed


@dataclass(frozen=True)
class _Found:
    scene: Path
    alignment: Alignment


def _best_scene_of_each_clip(
    scenes: list[_SceneCut], clips: list[Path], payloads: dict[Path, dict],
    hashed: Callable[[Path], np.ndarray], fps: float,
) -> dict[Path, _Found]:
    matched: dict[Path, _Found] = {}
    for cut in scenes:
        candidates = [
            clip for clip in clips
            if could_be_cut_from(payloads[clip][CLIP_BLOCK], cut.best_named)
        ]
        if not candidates:
            continue
        found = cut_from(hashed(cut.cheapest), {c: hashed(c) for c in candidates}, fps=fps)
        for clip, alignment in found.items():
            log.info("%4.0f%% %s @%.1fs <- %s",
                     alignment.score * 100, cut.cheapest.name, alignment.offset, clip.name)
            held = matched.get(clip)
            if held is None or held.alignment.score < alignment.score:
                matched[clip] = _Found(cut.cheapest, alignment)
    return matched


def _measure_the_rest_of_its_family(
    scene: Path, family: list[Path], hashed: Callable[[Path], np.ndarray], fps: float,
) -> None:
    for entry in family:
        own = align(hashed(entry), hashed(scene), fps=fps)
        if own is None:
            forget(entry, scene)
        else:
            record(entry, scene, offset=own.offset)


@dataclass(frozen=True)
class _SceneCut:
    best_named: Path
    cheapest: Path


def _scene_cuts(scenes: list[Path]) -> list[_SceneCut]:
    families: dict[str, list[Path]] = {}
    for scene in scenes:
        title = stable_title(scene.stem)
        families.setdefault(title or f"\0{scene}", []).append(scene)
    return [
        _SceneCut(best_named=ordered[0], cheapest=ordered[-1])
        for ordered in (_largest_first(family) for family in families.values())
    ]


def _clip_families(clips: list[Path], payloads: dict[Path, dict]) -> dict[Path, tuple[Path, ...]]:
    grouped: dict[str, list[Path]] = {}
    for clip in clips:
        version = payloads[clip].get(VERSION_BLOCK)
        group = version.get(VERSION_GROUP_FIELD) if isinstance(version, dict) else None
        grouped.setdefault(str(group) if group else f"\0{clip}", []).append(clip)
    return {clip: tuple(family) for family in grouped.values() for clip in family}


def _largest_first(videos: list[Path]) -> list[Path]:
    return sorted(videos, key=lambda video: (-file_size(video), str(video)))


def _undoubled_tokens(text: str) -> set[str]:
    return {_REPEATED_CHARACTER.sub(r"\1", token) for token in _TOKEN.findall(text.lower())}
