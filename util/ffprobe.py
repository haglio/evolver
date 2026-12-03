from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from app_support import video_probe
from app_support.video_probe import duration_seconds
from shared_ui.orientation import orientation_of_size

from util import orientation

__all__ = ["duration_seconds", "frame_rate", "has_sound", "orientation_of", "video_dimensions", "videoai_tag"]


def video_dimensions(file: Path) -> tuple[int, int] | None:
    geometry = video_probe.geometry(file)
    return None if geometry is None else (geometry.width, geometry.height)


def orientation_of(file: Path) -> str:
    geometry = video_probe.geometry(file)
    if geometry is None:
        return orientation.UNKNOWN
    width, height, rotation = geometry
    if rotation % 180 != 0:
        width, height = height, width
    return orientation_of_size(width, height)


def frame_rate(file: Path) -> Fraction | None:
    try:
        return Fraction(video_probe.stream_entries(file, "stream=r_frame_rate"))
    except (ValueError, ZeroDivisionError):
        return None


def videoai_tag(file: Path) -> str:
    return video_probe.format_entries(file, "format_tags=videoai")


def has_sound(file: Path) -> bool:
    return "audio" in video_probe.ffprobe(["-select_streams", "a", "-show_entries", "stream=codec_type", str(file)])
