from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

NOT_IN_ITS_NEW_PLACE = "not in its new place"
STILL_WHERE_IT_WAS = "still where it was"


@dataclass(frozen=True)
class Move:
    source: Path
    home: Path


def listed_in(file: Path) -> list[Move]:
    return [Move(Path(source), Path(home)) for source, home in json.loads(file.read_text(encoding="utf-8"))]


def _done(move: Move) -> bool:
    return not move.source.exists() and move.home.exists()


def taken(moves: list[Move]) -> list[Move]:
    return [move for move in moves if move.source.exists() and move.home.exists()]


def carry_out(moves: list[Move], *, of: int, then: Callable[[], object],
              rename: Callable[[Path, Path], object] = Path.rename) -> int:
    moved = 0
    for move in moves:
        if _done(move):
            continue
        move.home.parent.mkdir(parents=True, exist_ok=True)
        rename(move.source, move.home)
        moved += 1
        if moved % of == 0:
            then()
    if moved % of:
        then()
    return moved


def in_neither_place(moves: list[Move]) -> list[Move]:
    return [move for move in moves if not move.source.exists() and not move.home.exists()]


def unproved(moves: list[Move]) -> list[str]:
    return [STILL_WHERE_IT_WAS if move.source.exists() else NOT_IN_ITS_NEW_PLACE
            for move in moves if not _done(move)]
