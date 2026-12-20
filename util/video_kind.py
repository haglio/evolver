from __future__ import annotations

from app_support.recorded_geometry import (
    geometry_entries,
    geometry_recorded_in,
    said_with_the_word_geometry,
)
from app_support.video_kind import TYPES
from shared_ui.geometry import GEOMETRIES

BLOCK = "video"
FIELD = "type"

DURATION_FIELD = "duration_seconds"


def kind_of(payload: dict) -> str:
    recorded = str(_block(payload).get(FIELD) or "")
    return recorded if recorded in TYPES else ""


geometry_of = geometry_recorded_in


def duration_of(payload: dict) -> float | None:
    seconds = _block(payload).get(DURATION_FIELD)
    return float(seconds) if isinstance(seconds, (int, float)) else None


def _block(payload: dict) -> dict:
    block = payload.get(BLOCK)
    return block if isinstance(block, dict) else {}


def stamped(payload: dict, video_kind: str) -> dict:
    return _recorded(payload, {FIELD: _one_of(TYPES, video_kind, "a video type")})


def timed(payload: dict, duration_seconds: float) -> dict:
    if duration_seconds < 0:
        raise ValueError(f"not a running time: {duration_seconds!r}")
    return _recorded(payload, {DURATION_FIELD: float(duration_seconds)})


def with_geometry(payload: dict, geometry: str) -> dict:
    return _recorded(said_with_the_word_geometry(payload),
                     geometry_entries(_one_of(GEOMETRIES, geometry, "a geometry")))


def _one_of(words: tuple[str, ...], word: str, what: str) -> str:
    if word not in words:
        raise ValueError(f"not {what}: {word!r}")
    return word


def _recorded(payload: dict, fields: dict) -> dict:
    return {**payload, BLOCK: {**_block(payload), **fields}}
