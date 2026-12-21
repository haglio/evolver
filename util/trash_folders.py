from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from app_support import library_layout, library_trash
from app_support.whole_files import retry_while_in_use

from util import lanes, run_reads
from util.media_files import library_videos

log = logging.getLogger(__name__)


def videos_in_trash() -> list[Path]:
    return [video for folder in trash_folders() for video in _videos_in(folder)]


def trash_folders() -> tuple[Path, ...]:
    return library_layout.everywhere_filed(lanes.library_items() / library_layout.TRASH)


def _videos_in(folder: Path) -> list[Path]:
    return sorted(library_videos(folder), key=lambda video: (video.name.lower(), video))


@dataclass(frozen=True)
class InTrash:
    video: Path
    restores_to: Path | None


def non_ai_videos_in_trash() -> list[Path]:
    return [video for video in videos_in_trash() if not library_layout.place_filed_at(video).made_by_a_model]


def non_ai_in_trash() -> list[InTrash]:
    with run_reads.one_look():
        return _marked(non_ai_videos_in_trash())


def marked_as(videos) -> list[InTrash]:
    held = set(videos_in_trash())
    return _marked([video for video in map(Path, videos) if video in held])


def _marked(videos: list[Path]) -> list[InTrash]:
    return [InTrash(video, library_trash.where_it_was(video)) for video in videos]


def restore(marked: InTrash) -> None:
    if marked.restores_to is None:
        raise ValueError(f"Nothing says where {marked.video.name} was sent to Trash from")
    library_trash.restore(marked.video)
    log.info("Restored %s  ->  %s", marked.video, marked.restores_to)


def delete_permanently(marked: InTrash) -> None:
    retry_while_in_use(lambda: library_trash.delete_for_good(marked.video))
    log.info("Deleted permanently with all that was kept for it: %s", marked.video)
