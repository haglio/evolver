from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from app_support import library_layout
from app_support.video_names import strip_processing_suffixes

import config
from util import lanes


def videos_by_bucket() -> dict[Path, list[Path]]:
    return filed().videos_by_bucket()


class Filed:
    def __init__(self, items: Path):
        self.root = items

    def _flat_videos(self, stage: str) -> list[Path]:
        return lanes.flat_videos_no_model_made(self.root, stage)

    def videos_by_bucket(self) -> dict[Path, list[Path]]:
        found: dict[Path, list[Path]] = {}
        for video in self._flat_videos(library_layout.ORIGINALS) + self._flat_videos(library_layout.ENHANCED):
            filed = library_layout.place_filed_at(video)
            found.setdefault(self.root / filed.category / filed.subcategory, []).append(video)
        return found

    def waiting(self, videos: list[Path]) -> Iterator[Path]:
        return (video for video in sorted(videos)
                if library_layout.place_filed_at(video).stage == library_layout.ORIGINALS)

    def enhanced_then_trashed(self) -> set[str]:
        return {strip_processing_suffixes(video.stem) for video in self._flat_videos(library_layout.TRASH)}

    @staticmethod
    def folder_for_the_enhanced_version_of(video: Path) -> Path:
        return library_layout.filed_again(video, stage=library_layout.ENHANCED).parent


def filed() -> Filed:
    return Filed(config.FILING.items)
