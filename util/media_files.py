from __future__ import annotations

import contextlib
import errno
import logging
import os
import shutil
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

from app_support.file_channel import retried_while_held
from app_support.video_names import PARTIAL_MARK as PARTIAL_MARKER
from app_support.video_names import could_be_finished, is_partial

import config

_PASSED_OVER_BY_PCLOUDS_SYNC = ".part"
_BROWSERS_UNFINISHED_DOWNLOAD_SUFFIXES = frozenset({".part", ".crdownload"})
_LONGEST_A_DOWNLOAD_GOES_UNWRITTEN_S = 60 * 60


def partial_path(folder: Path, stem: str) -> Path:
    return folder / f"{stem}{PARTIAL_MARKER}{uuid.uuid4().hex}"


def partial_stem(partial: Path) -> str:
    return partial.name.split(PARTIAL_MARKER)[0]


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


def is_finalized_video_file(path: Path) -> bool:
    return is_finished_video_name(path) and path.is_file()


def kept_by_another_app(path: Path) -> bool:
    return any(path.is_relative_to(folder) for folder in config.kept_by_other_apps())


def _walked(root: Path):
    left_out = config.kept_by_other_apps()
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
                if path not in left_out:
                    folders.append(path)
            elif entry.is_file():
                yield path


def library_videos(root: Path):
    for path in _walked(root):
        if is_finished_video_name(path):
            yield path


def library_files(root: Path):
    yield from _walked(root)


class ListedSizes:
    def __init__(self) -> None:
        self._sizes: dict[Path, dict[str, int]] = {}

    def size(self, path: Path) -> int | None:
        folder = path.parent
        if folder not in self._sizes:
            self._sizes[folder] = _file_sizes_in(folder)
        return self._sizes[folder].get(os.path.normcase(path.name))


def _file_sizes_in(folder: Path) -> dict[str, int]:
    try:
        with os.scandir(folder) as listing:
            return {os.path.normcase(entry.name): entry.stat().st_size
                    for entry in listing if entry.is_file()}
    except OSError:
        return {}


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


_IN_USE_TRIES = 10
_IN_USE_WAIT_SECONDS = 0.2


def retry_while_in_use[T](action: Callable[[], T]) -> T:
    # Windows refuses to move or delete a file a player still has open, and a
    # player told to let go of one closes it a moment later, on a thread of its own.
    return retried_while_held(action, attempts=_IN_USE_TRIES, delay_s=_IN_USE_WAIT_SECONDS)


def take_its_place(new: Path, old: Path) -> None:
    try:
        dated = old.stat().st_mtime
    except FileNotFoundError:
        dated = None
    move_a_whole_file(new, old)
    if dated is not None:
        date_as_made(old, dated + 1)


def move_a_whole_file(whole: Path, final: Path) -> None:
    try:
        whole.replace(final)
    except OSError as refused:
        if refused.errno != errno.EXDEV:
            raise
        _copy_then_rename(whole, final)
        whole.unlink()


def _copy_then_rename(whole: Path, final: Path) -> None:
    arriving = final.parent / f"{whole.name}{_PASSED_OVER_BY_PCLOUDS_SYNC}"
    try:
        shutil.copyfile(whole, arriving)
        arriving.replace(final)
    finally:
        arriving.unlink(missing_ok=True)


def date_as_made(video: Path, made: float) -> None:
    os.utime(video, (time.time(), made))


def file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def path_key(path: str | Path) -> str:
    return str(path).strip().lower()


def child_dirs(root: Path):
    if not root.is_dir():
        return
    for child in sorted(root.iterdir()):
        if child.is_dir():
            yield child


def remove_empty_dirs(root: Path) -> None:
    for folder in sorted(_folders_inside(root), reverse=True):
        with contextlib.suppress(OSError):
            folder.rmdir()


def _folders_inside(root: Path) -> Iterator[Path]:
    for parent, folders, _links in _walk_stopping_at_links(root):
        yield from (Path(parent, name) for name in folders)


def folders_linked_inside(root: Path) -> list[Path]:
    return [Path(parent, name) for parent, _folders, links in _walk_stopping_at_links(root) for name in links]


def _walk_stopping_at_links(root: Path) -> Iterator[tuple[str, list[str], list[str]]]:
    for parent, folders, _names in os.walk(root):
        links = sorted(name for name in folders if _leads_elsewhere(Path(parent, name)))
        folders[:] = sorted(name for name in folders if name not in links)
        yield parent, folders, links


def _leads_elsewhere(folder: Path) -> bool:
    return folder.is_junction() or folder.is_symlink()


def remove_partial_files(root: Path, logger: logging.Logger, *, keep: Path | None = None) -> int:
    if not root.is_dir():
        return 0

    removed = 0
    for path in root.rglob("*"):
        if path == keep or not (is_partial_path(path) and path.is_file()):
            continue
        try:
            path.unlink()
        except OSError:
            logger.exception("Failed to delete stale partial output: %s", path)
            continue
        removed += 1
    return removed
