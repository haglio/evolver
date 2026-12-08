from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from app_support import video_probe
from shared_ui.orientation import orientation_of_size

from util import orientation

__all__ = ["ANSWERING", "duration_seconds", "frame_rate", "has_sound", "orientation_of", "video_dimensions", "videoai_tag"]


ANSWERING = video_probe.BEHIND_HIM.saying_no_answer()


def duration_seconds(file: Path, prober: video_probe.Prober = video_probe.BEHIND_HIM) -> float | None:
    return prober.duration_seconds(file)


def video_dimensions(file: Path) -> tuple[int, int] | None:
    geometry = video_probe.geometry(file)
    return None if geometry is None else (geometry.width, geometry.height)


def orientation_of(file: Path, prober: video_probe.Prober = video_probe.BEHIND_HIM) -> str:
    geometry = prober.geometry(file)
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


def videoai_tag(file: Path, prober: video_probe.Prober = video_probe.BEHIND_HIM) -> str:
    return prober.format_entries(file, "format_tags=videoai")


def has_sound(file: Path) -> bool:
    return "audio" in video_probe.ffprobe(["-select_streams", "a", "-show_entries", "stream=codec_type", str(file)])
