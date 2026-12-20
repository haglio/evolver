from __future__ import annotations

from pathlib import Path

from app_support import video_probe
from shared_ui.geometry import geometry_of_size

from util import geometries

__all__ = ["ANSWERING", "duration_seconds", "geometry_of", "video_dimensions", "videoai_tag"]


ANSWERING = video_probe.BEHIND_HIM.saying_no_answer()


def duration_seconds(file: Path, prober: video_probe.Prober = video_probe.BEHIND_HIM) -> float | None:
    return prober.duration_seconds(file)


def video_dimensions(file: Path) -> tuple[int, int] | None:
    geometry = video_probe.geometry(file)
    return None if geometry is None else (geometry.width, geometry.height)


def geometry_of(file: Path, prober: video_probe.Prober = video_probe.BEHIND_HIM) -> str:
    geometry = prober.geometry(file)
    if geometry is None:
        return geometries.UNKNOWN
    width, height, rotation = geometry
    if rotation % 180 != 0:
        width, height = height, width
    return geometry_of_size(width, height)


def videoai_tag(file: Path, prober: video_probe.Prober = video_probe.BEHIND_HIM) -> str:
    return prober.format_tag(file, "videoai")
