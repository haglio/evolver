from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from pathlib import Path

from app_support.video_names import could_be_finished, is_partial

import config

_BROWSERS_UNFINISHED_DOWNLOAD_SUFFIXES = frozenset({".part", ".crdownload"})
_LONGEST_A_DOWNLOAD_GOES_UNWRITTEN_S = 60 * 60


def is_partial_path(path: Path) -> bool:
    return is_partial(path.name)


def is_a_download_still_being_written(path: Path) -> bool:
    if path.suffix.lower() not in _BROWSERS_UNFINISHED_DOWNLOAD_SUFFIXES:
        return False
    try:
        return time.time() - path.stat().st_mtime < _LONGEST_A_DOWNLOAD_GOES_UNWRITTEN_S
    except OSError:
        return False


def is_finished_video_name(path: Path) -> bool:
    return path.suffix.lower() in config.VIDEO_EXTENSIONS and could_be_finished(path.name)


def _walked(root: Path):
    folders = [root]
    while folders:
        folder = folders.pop()
        try:
            with os.scandir(folder) as listing:
                entries = list(listing)
        except OSError:
            continue
        for entry in entries:
            path = folder / entry.name
            if entry.is_dir(follow_symlinks=False):
                folders.append(path)
            elif entry.is_file():
                yield path


def library_videos(root: Path):
    for path in _walked(root):
        if is_finished_video_name(path):
            yield path


def library_files(root: Path):
    yield from _walked(root)


def reachable(folder: Path) -> bool:
    try:
        with os.scandir(folder.anchor):
            return True
    except OSError:
        return False


def listed_videos(root: Path):
    # On pCloud, asking about one file can block for good, while listing its
    # folder answers at once.
    try:
        entries = list(os.scandir(root))
    except OSError:
        return
    for entry in entries:
        if entry.is_dir(follow_symlinks=False):
            yield from listed_videos(Path(entry.path))
        elif entry.is_file(follow_symlinks=False) and is_finished_video_name(Path(entry.name)):
            yield Path(entry.path)


def path_key(path: str | Path) -> str:
    return str(path).strip().lower()


def remove_partial_files(root: Path, logger: logging.Logger, *, keep: Path | None = None,
                         spent: Callable[[Path], bool] = is_partial_path) -> int:
    if not root.is_dir():
        return 0

    removed = 0
    for path in root.rglob("*"):
        if path == keep or not (spent(path) and path.is_file()):
            continue
        try:
            path.unlink()
        except OSError:
            logger.exception("Failed to delete stale file: %s", path)
            continue
        removed += 1
    return removed
