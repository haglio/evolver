from __future__ import annotations

from pathlib import Path

from app_support import video_ids

from util import sidecar

BLOCK = "clip"
SCENE_ID = "full_video_id"
_SCENE_PATH = "full_video"


def link_to(scene: Path) -> dict[str, str]:
    record = sidecar.sidecar_path(scene)
    sidecar.forget(record)
    return {SCENE_ID: video_ids.id_of(record)}


def scene_id(clip: dict) -> str | None:
    given = clip.get(SCENE_ID)
    return given if isinstance(given, str) and given else None


def names(clip: dict, scene: Path) -> bool:
    given = scene_id(clip)
    return given is not None and given == video_ids.recorded_id(
        sidecar.read(sidecar.sidecar_path(scene)))


def without_a_scene(clip: dict) -> dict:
    return {key: value for key, value in clip.items() if key not in (SCENE_ID, _SCENE_PATH)}
