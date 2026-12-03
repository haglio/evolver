from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

from app_support import library_layout
from app_support.video_names import strip_processing_suffixes

import config
from util import run_reads, script_library
from util.media_files import library_videos

log = logging.getLogger(__name__)

_STAGE_DIGITS = "0123"


def is_stage_dir(path: Path) -> bool:
    return path.is_dir() and path.name[:1] in _STAGE_DIGITS


def holds_stages(folder: Path) -> bool:
    try:
        return any(is_stage_dir(child) for child in folder.iterdir())
    except OSError:
        return False


def _sub_libraries(folder: Path) -> list[Path]:
    try:
        children = sorted(folder.iterdir())
    except OSError:
        return []
    return [
        child
        for child in children
        if child.is_dir() and not is_stage_dir(child) and holds_stages(child)
    ]


def _non_ai() -> Path:
    return config.NON_AI_DIR


def buckets() -> list[Path]:
    non_ai = _non_ai()
    return run_reads.until_files_move(f"buckets {non_ai}", lambda: _buckets_in(non_ai))


def _buckets_in(non_ai: Path) -> list[Path]:
    if not non_ai.is_dir():
        return []
    found: list[Path] = []
    for child in sorted(non_ai.iterdir()):
        if not child.is_dir():
            continue
        split = _sub_libraries(child)
        if split:
            found.extend(split)
        elif holds_stages(child):
            found.append(child)
    return found


def videos_by_bucket() -> dict[Path, list[Path]]:
    return filed().videos_by_bucket()


def _videos_by_numbered_bucket() -> dict[Path, list[Path]]:
    found: dict[Path, list[Path]] = {bucket: [] for bucket in buckets()}
    for video in run_reads.videos_in(_non_ai(), library_videos):
        bucket = next((bucket for bucket in found if video.is_relative_to(bucket)), None)
        if bucket is not None:
            found[bucket].append(video)
    return found


def stage_dirs(parent: Path, digits: tuple[int, ...]) -> list[tuple[int, Path]]:
    return [(int(child.name[:1]), child) for child in sorted(parent.iterdir())
            if child.is_dir() and child.name[:1].isdigit() and int(child.name[:1]) in digits]


def bucket_of(video: Path) -> Path | None:
    folder = _non_ai()
    try:
        relative = video.relative_to(folder)
    except ValueError:
        return None
    for part in relative.parts[:-1]:
        folder = folder / part
        if _sub_libraries(folder):
            continue
        if holds_stages(folder):
            return folder
    return None


_ALREADY_TRIMMED = (2, 3)


class _NumberedFolders:
    @property
    def root(self) -> Path:
        return _non_ai()

    def videos_by_bucket(self) -> dict[Path, list[Path]]:
        return _videos_by_numbered_bucket()

    def waiting(self, bucket: Path, videos: list[Path]) -> Iterator[tuple[int, Path]]:
        in_folder: dict[Path, list[Path]] = {}
        for video in videos:
            in_folder.setdefault(video.parent, []).append(video)
        for triage_digit, triage_dir in stage_dirs(bucket, digits=(0, 1)):
            for ready in (triage_dir, *(folder for _, folder in stage_dirs(triage_dir, digits=_ALREADY_TRIMMED))):
                for video in sorted(in_folder.get(ready, ())):
                    yield triage_digit, video

    def enhanced_then_trashed(self) -> set[str]:
        return set()

    def folder_for_the_enhanced_version_of(self, video: Path, bucket: Path) -> Path:
        done_dirs = stage_dirs(bucket, digits=(3,))
        done_dir = done_dirs[0][1] if done_dirs else bucket / config.NONAI_FALLBACK_DONE_DIR_NAME
        return done_dir / config.NONAI_PROCESSED_DIR_NAME

    def folders_of_enhanced_versions(self) -> list[Path]:
        return [done_dir for bucket in buckets() for _, done_dir in stage_dirs(bucket, digits=(3,))]

    def funscript_archived_with(self, original: Path) -> Path | None:
        return script_library.script_path_for_video(original)

    def retired_beside_the_enhanced(self, original: Path) -> Path | None:
        bucket = bucket_of(original)
        retire_dirs = stage_dirs(bucket, digits=(2,)) if bucket else []
        if not retire_dirs:
            log.warning("No '2*' folder in %s; leaving the original at %s.", bucket, original)
            return None
        return retire_dirs[0][1] / original.name


class _Reorganized:
    def __init__(self, items: Path):
        self.root = items

    def _flat_videos(self, stage: str) -> list[Path]:
        flat = self.root / stage / library_layout.VIDEOS / library_layout.FLAT
        return [video for video in run_reads.videos_in(flat, library_videos)
                if not library_layout.place_filed_at(video).made_by_a_model]

    def videos_by_bucket(self) -> dict[Path, list[Path]]:
        found: dict[Path, list[Path]] = {}
        for video in self._flat_videos(library_layout.ORIGINALS) + self._flat_videos(library_layout.ENHANCED):
            filed = library_layout.place_filed_at(video)
            found.setdefault(self.root / filed.category / filed.subcategory, []).append(video)
        return found

    def waiting(self, bucket: Path, videos: list[Path]) -> Iterator[tuple[int, Path]]:
        return ((0, video) for video in sorted(videos)
                if library_layout.place_filed_at(video).stage == library_layout.ORIGINALS)

    def enhanced_then_trashed(self) -> set[str]:
        return {strip_processing_suffixes(video.stem) for video in self._flat_videos(library_layout.TRASH)}

    def folder_for_the_enhanced_version_of(self, video: Path, bucket: Path) -> Path:
        return library_layout.filed_again(video, stage=library_layout.ENHANCED).parent

    def folders_of_enhanced_versions(self) -> list[Path]:
        flat = self.root / library_layout.ENHANCED / library_layout.VIDEOS / library_layout.FLAT
        return sorted(flat.glob(f"*/{library_layout.NON_AI}"))

    def funscript_archived_with(self, original: Path) -> Path | None:
        return None

    def retired_beside_the_enhanced(self, original: Path) -> Path | None:
        return None


def filed() -> _NumberedFolders | _Reorganized:
    filing = config.FILING
    return _Reorganized(filing.items) if filing.reorganized else _NumberedFolders()
