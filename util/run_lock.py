from __future__ import annotations

import os
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

from app_support import processes
from app_support.file_channel import retried_while_held

import local_state

LONGEST_RUN_SECONDS = 60 * 60
GIVING_BACK_SECONDS = 5.0
_WAIT_WHILE_IN_USE_SECONDS = 0.05
THE_PIPELINES_LOCK = local_state.pipeline_lock_in(local_state.LOCAL_STATE_DIR)


class Busy(RuntimeError):
    pass


@dataclass(frozen=True)
class Holder:
    key: str
    name: str
    doing: str


ANOTHER_EVOLVER = Holder("evolver", "another Evolver", "Another Evolver is running")
A_LIBRARY_MOVE = Holder("library-move", "a library move", "A library move is going on")
_HOLDERS = {holder.key: holder for holder in (ANOTHER_EVOLVER, A_LIBRARY_MOVE)}
_HELD_HERE: set[Path] = set()


@contextmanager
def held(lock: Path, holder: Holder = ANOTHER_EVOLVER) -> Iterator[None]:
    lock.parent.mkdir(parents=True, exist_ok=True)
    if not _claim(lock):
        if _still_held(lock) and not _left_behind_here(lock):
            raise Busy(f"{_named_holder(lock).name} (process {_holder(lock)}) holds the pipeline's turn")
        _removed(lock)
        if not _claim(lock):
            raise Busy("another Evolver took the pipeline's turn at the same moment")
    holder_note(lock).write_text(f"{os.getpid()} {holder.key}", encoding="utf-8")
    _HELD_HERE.add(lock.absolute())
    try:
        yield
    finally:
        _HELD_HERE.discard(lock.absolute())
        _removed(holder_note(lock))
        _removed(lock)


def the_pipelines_turn_held_in(state: Path):
    return held(local_state.pipeline_lock_in(state), A_LIBRARY_MOVE)


def held_by_another(lock: Path, mine: int) -> Holder | None:
    if not lock.exists() or _holder(lock) == mine or not _still_held(lock):
        return None
    return _named_holder(lock)


def holder_note(lock: Path) -> Path:
    return lock.with_name(f"{lock.name}.holder")


def _named_holder(lock: Path) -> Holder:
    try:
        pid, key = holder_note(lock).read_text(encoding="utf-8").split()
    except (OSError, ValueError):
        return ANOTHER_EVOLVER
    return _HOLDERS.get(key, ANOTHER_EVOLVER) if int(pid) == _holder(lock) else ANOTHER_EVOLVER


# Windows refuses to delete a file while anyone has it open, and the tray reads the turn whenever its folder changes.
# A turn still there after that names this process, which takes it back on its next run.
def _removed(path: Path) -> None:
    with suppress(PermissionError):
        retried_while_held(lambda: path.unlink(missing_ok=True),
                           attempts=max(1, round(GIVING_BACK_SECONDS / _WAIT_WHILE_IN_USE_SECONDS)),
                           delay_s=_WAIT_WHILE_IN_USE_SECONDS)


def _left_behind_here(lock: Path) -> bool:
    return _holder(lock) == os.getpid() and lock.absolute() not in _HELD_HERE


def _claim(lock: Path) -> bool:
    try:
        handle = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    try:
        os.write(handle, str(os.getpid()).encode("ascii"))
    finally:
        os.close(handle)
    return True


def _holder(lock: Path) -> int:
    try:
        return int(lock.read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return 0


# Windows gives a dead process's number to the next process it starts, so past this age a live number names somebody else.
def _still_held(lock: Path) -> bool:
    try:
        age = time.time() - lock.stat().st_mtime
    except OSError:
        return False
    holder = _holder(lock)
    return bool(holder) and age < LONGEST_RUN_SECONDS and processes.is_running(holder)
