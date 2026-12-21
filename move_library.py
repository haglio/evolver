from __future__ import annotations

import json
import sys
import time
from collections import Counter
from pathlib import Path

from app_support import production_update

import config
from tasks import pcloud_stuck
from util import batch_moves, run_lock

CARRY_OUT = "--carry-out"
HOW_TO_ASK = f"ask {CARRY_OUT} <a JSON list of [from, to] pairs> <files> [<batches to stop after>]"
NO_BATCH_SIZE = "say how many files go between waits for pCloud: <files> [<batches to stop after>]"
A_NEW_PLACE_IS_TAKEN = "another file is already where a file would move to"
AN_APP_THAT_USES_THE_LIBRARY_IS_RUNNING = "an app that uses the library is running"
IN_NEITHER_PLACE = "neither where it was nor in its new place"
_APPS_THAT_USE_THE_LIBRARY = ("fun_time", "origenerator", "genaumacher", "scripture")


def apps_that_use_the_library_running() -> list[str]:
    return sorted({process.exe for process in production_update.running_from(
        [_where_the_apps_are_kept() / app / ".venv" for app in _APPS_THAT_USE_THE_LIBRARY])})


def _where_the_apps_are_kept() -> Path:
    return Path(sys.prefix).parent.parent


def main(argv: list[str] | None = None, *, out=None, pcloud=None, now=time.monotonic,
         apps_running=apps_that_use_the_library_running) -> int:
    asked = sys.argv[1:] if argv is None else argv
    if asked[:1] != [CARRY_OUT] or len(asked) < 2:
        failed, told = True, {"refused": HOW_TO_ASK}
    else:
        failed, told = _carried_out_in_batches(
            batch_moves.listed_in(Path(asked[1])), asked[2:], pcloud or pcloud_stuck.Pcloud(), now, apps_running)
    print(json.dumps(told), file=out or sys.stdout)
    return 1 if failed else 0


class _Stopped(Exception):
    pass


class _BatchByBatch:
    def __init__(self, moves: list[batch_moves.Move], pcloud, now, *, stop_after: int | None):
        self._moves, self._pcloud, self._now, self._stop_after = moves, pcloud, now, stop_after
        self._began = now()
        self.seconds_each_took: list[float] = []

    def after_a_batch(self) -> None:
        self._pcloud.wait_until_caught_up()
        self.seconds_each_took.append(round(self._now() - self._began, 1))
        self._began = self._now()
        if missing := batch_moves.in_neither_place(self._moves):
            raise _Stopped({IN_NEITHER_PLACE: len(missing)})
        if len(self.seconds_each_took) == self._stop_after:
            raise _Stopped(f"{self._stop_after} batches")


def _carried_out_in_batches(moves: list[batch_moves.Move], sizes: list[str], pcloud, now,
                            apps_running) -> tuple[bool, dict]:
    if len(sizes) not in (1, 2) or not all(number.isdigit() and int(number) for number in sizes):
        return True, {"refused": NO_BATCH_SIZE}
    if taken := batch_moves.taken(moves):
        return True, {"refused": A_NEW_PLACE_IS_TAKEN, "taken": len(taken)}
    files, *stop_after = map(int, sizes)
    batch_by_batch = _BatchByBatch(moves, pcloud, now, stop_after=next(iter(stop_after), None))
    try:
        failed, told = _carried_out_with_the_apps_closed(moves, files, batch_by_batch.after_a_batch, apps_running)
    except _Stopped as stopped:
        failed, told = True, {"stopped after": stopped.args[0]}
    return failed, {**told, "seconds each batch took": batch_by_batch.seconds_each_took}


def _carried_out_with_the_apps_closed(moves: list[batch_moves.Move], files: int, after_a_batch,
                                      apps_running) -> tuple[bool, dict]:
    try:
        with run_lock.the_pipelines_turn_held_in(config.LOCAL_STATE_DIR):
            if running := apps_running():
                return True, {"refused": AN_APP_THAT_USES_THE_LIBRARY_IS_RUNNING, "running": running}
            moved = batch_moves.carry_out(moves, of=files, then=after_a_batch)
    except run_lock.Busy:
        return True, {"refused": AN_APP_THAT_USES_THE_LIBRARY_IS_RUNNING, "running": ["Evolver's pipeline"]}
    unproved = batch_moves.unproved(moves)
    return bool(unproved), {"moved": moved, "not proved": dict(Counter(unproved))}


if __name__ == "__main__":
    sys.exit(main())
