from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from app_support.file_channel import write_whole
from app_support.json_store import read_json_or_empty
from app_support.video_names import is_processed_stem, strip_processing_suffixes

from util import nonai_library, origenerator_gallery, script_library
from util.media_files import ListedSizes

log = logging.getLogger(__name__)

@dataclass(frozen=True)
class QueuedVideo:
    path: Path
    bucket: Path
    triage_digit: int
    has_funscript: bool
    watch_score: float


def collect_queued_videos(*, skip_list: Path, pin_list: Path, watch_stats_file: Path,
                          by_bucket: dict[Path, list[Path]] | None = None) -> list[QueuedVideo]:
    queued_videos: list[QueuedVideo] = []
    skipped = set(listed_videos(skip_list))
    pinned = listed_videos(pin_list)
    watch_scores = _watch_scores(watch_stats_file)
    keys = origenerator_gallery.item_keys()
    scripts = ListedSizes()
    library = nonai_library.filed()
    trashed = library.enhanced_then_trashed()
    for bucket, videos in (library.videos_by_bucket() if by_bucket is None else by_bucket).items():
        processed_stems = enhanced_copies_of(videos).keys() | trashed
        for triage_digit, video in library.waiting(bucket, videos):
            rel = queue_key(video)
            if is_processed_stem(video.stem):
                continue
            if video.stem in processed_stems and rel not in pinned:
                continue
            if rel in skipped:
                continue
            queued_videos.append(QueuedVideo(
                video, bucket, triage_digit, _has_funscript(video, scripts),
                watch_scores.get(keys.key_of(video), 0.0),
            ))
    queued_videos.sort(key=lambda c: (
        _pin_rank(pinned, c.path),
        c.triage_digit != 1, -c.watch_score, not c.has_funscript, str(c.path).lower(),
    ))
    return queued_videos


def queue_key(video: Path) -> str:
    return video.relative_to(nonai_library.filed().root).as_posix()


def add_to_skip_list(skip_list: Path, source: Path, reason: str) -> None:
    log.warning("Skipping %s permanently: %s", source, reason)
    with open(skip_list, "a", encoding="utf-8") as handle:
        handle.write(f"{queue_key(source)}\t{reason}\n")


def pin_ahead(pin_list: Path, videos: list[str]) -> None:
    lines = _list_lines(pin_list)
    line_of = dict(reversed(lines))
    ahead = [line_of.get(video, video) for video in videos]
    rest = [line for video, line in lines
            if video not in videos and (nonai_library.filed().root / video).is_file()]
    _write_lines(pin_list, ahead + rest)


def unpin(pin_list: Path, video: str) -> None:
    lines = _list_lines(pin_list)
    if any(listed == video for listed, _line in lines):
        _write_lines(pin_list, [line for listed, line in lines if listed != video])


def _write_lines(pin_list: Path, lines: list[str]) -> None:
    write_whole(pin_list, "".join(f"{line}\n" for line in lines))


def listed_videos(path: Path) -> list[str]:
    return [video for video, _line in _list_lines(path)]


def _list_lines(path: Path) -> list[tuple[str, str]]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [(line.split("\t", 1)[0].strip(), line) for line in lines if line.strip()]


def enhanced_copies_of(videos: list[Path]) -> dict[str, list[Path]]:
    copies: dict[str, list[Path]] = {}
    for video in videos:
        if is_processed_stem(video.stem):
            copies.setdefault(strip_processing_suffixes(video.stem), []).append(video)
    return copies


def _watch_scores(path: Path) -> dict[str, float]:
    return {
        key: entry.get("completions", 0) + 3 * entry.get("locks", 0) - entry.get("skips", 0)
        for key, entry in read_json_or_empty(path).items()
        if isinstance(entry, dict)
    }


def _has_funscript(video: Path, scripts: ListedSizes) -> bool:
    return scripts.size(script_library.script_path_for_video(video)) is not None


def _pin_rank(pinned: list[str], video: Path) -> int:
    try:
        return pinned.index(queue_key(video))
    except ValueError:
        return len(pinned)
