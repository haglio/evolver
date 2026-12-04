from __future__ import annotations

import filecmp
import json
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from app_support import library_layout
from app_support.file_channel import write_whole

TWO_WANT_ONE_HOME = "another file wants the same home"
NOT_IN_ITS_HOME = "not in its home"
NOT_THE_SIZE_IT_WAS = "not the size it was"


class HomeIsTaken(Exception):
    pass


class SomethingIsLeft(Exception):
    def __init__(self, counts: dict[str, int]):
        super().__init__(counts)
        self.counts = counts


@dataclass(frozen=True)
class Move:
    source: Path
    home: Path
    kind: str
    size: int


@dataclass(frozen=True)
class Left:
    path: Path
    why: str


@dataclass(frozen=True)
class Plan:
    moves: tuple[Move, ...]
    left: tuple[Left, ...]
    wanting_one_home: tuple[Move, ...] = ()

    def counts(self) -> dict[str, dict[str, int]]:
        return {"to move": dict(Counter(move.kind for move in self.moves)),
                "left where it is": dict(Counter(stays.why for stays in self.left))}


def planned(wanted: Iterable[Move], left: Iterable[Left] = ()) -> Plan:
    wanted = tuple(wanted)
    wanting = Counter(move.home for move in wanted)
    contested = tuple(move for move in wanted if wanting[move.home] > 1)
    return Plan(moves=tuple(move for move in wanted if wanting[move.home] == 1),
                left=(*left, *(Left(move.source, TWO_WANT_ONE_HOME) for move in contested)),
                wanting_one_home=contested)


def wanting_one_home(plan: Plan, library: Path, *, folders_deep: int) -> dict[str, dict]:
    wanted_by = defaultdict(list)
    for move in plan.wanting_one_home:
        wanted_by[move.home].append(move)
    told: dict[str, dict] = {}
    for contenders in wanted_by.values():
        first, *others = contenders
        of_its_kind = told.setdefault(first.kind, {"homes": 0, "holding the same": 0, "from": Counter()})
        of_its_kind["homes"] += 1
        of_its_kind["holding the same"] += all(
            filecmp.cmp(first.source, other.source, shallow=False) for other in others)
        of_its_kind["from"][" + ".join(sorted(
            "/".join(move.source.relative_to(library).parts[:folders_deep]) for move in contenders))] += 1
    return {kind: {**counted, "from": dict(counted["from"])} for kind, counted in told.items()}


def keep(plan: Plan, file: Path) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    write_whole(file, json.dumps({
        "moves": [[str(move.source), str(move.home), move.kind, move.size] for move in plan.moves],
        "left": [[str(stays.path), stays.why] for stays in plan.left]}))


def kept(file: Path) -> Plan:
    held = json.loads(file.read_text(encoding="utf-8"))
    return Plan(moves=tuple(Move(Path(source), Path(home), kind, size) for source, home, kind, size in held["moves"]),
                left=tuple(Left(Path(path), why) for path, why in held["left"]))


def carry_out(plan: Plan, *, rename: Callable[[Path, Path], None] = Path.rename) -> None:
    for move in plan.moves:
        if _already_home(move):
            continue
        if move.home.exists():
            raise HomeIsTaken(move.home)
        move.home.parent.mkdir(parents=True, exist_ok=True)
        rename(move.source, move.home)


def _already_home(move: Move) -> bool:
    return move.home.exists() and not move.source.exists()


def unproved(plan: Plan) -> list[Left]:
    return [Left(move.home, wrong) for move in plan.moves if (wrong := _wrong_with(move)) is not None]


def _wrong_with(move: Move) -> str | None:
    if move.source.exists() or not move.home.is_file():
        return NOT_IN_ITS_HOME
    return None if move.home.stat().st_size == move.size else NOT_THE_SIZE_IT_WAS


def moved_and_proved(plan_file: Path, plan_anew: Callable[[], Plan]) -> list[Left]:
    if not plan_file.exists():
        _keep_if_it_leaves_nothing(plan_anew(), plan_file)
    plan = kept(plan_file)
    carry_out(plan)
    return unproved(plan)


def _keep_if_it_leaves_nothing(plan: Plan, plan_file: Path) -> None:
    if plan.left:
        raise SomethingIsLeft(plan.counts()["left where it is"])
    keep(plan, plan_file)


def make_every_folder(plan: Plan, library: Path, *, projections: Iterable[str], flicks: str) -> None:
    filed_into = defaultdict(set)
    for move in plan.moves:
        filed = library_layout.place_filed_at(move.home)
        if filed is not None:
            filed_into[filed.category].add(filed.subcategory)
    for folder in library_layout.every_folder(subcategories=filed_into, projections=projections, flicks=flicks):
        (library / folder).mkdir(parents=True, exist_ok=True)
