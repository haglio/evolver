from __future__ import annotations

import filecmp
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from itertools import chain
from pathlib import Path

from app_support import library_layout
from app_support.file_channel import write_whole

TWO_WANT_ONE_HOME = "another file wants the same home"
NOT_IN_ITS_HOME = "not in its home"
NOT_THE_SIZE_IT_WAS = "not the size it was"
A_SPARE_COPY_IS_STILL_THERE = "a spare copy is still there"


class HomeIsTaken(Exception):
    pass


class ASpareCopyDiffers(Exception):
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
class Spare:
    source: Path
    same_as: Path
    kind: str


@dataclass(frozen=True)
class Plan:
    moves: tuple[Move, ...]
    left: tuple[Left, ...]
    wanting_one_home: tuple[Move, ...] = ()
    spares: tuple[Spare, ...] = ()

    def counts(self) -> dict[str, dict[str, int]]:
        return {"to move": dict(Counter(move.kind for move in self.moves)),
                "spare copies to delete": dict(Counter(spare.kind for spare in self.spares)),
                "left where it is": dict(Counter(stays.why for stays in self.left))}


def planned(wanted: Iterable[Move], left: Iterable[Left] = ()) -> Plan:
    wanted = tuple(wanted)
    wanting = Counter(move.home for move in wanted)
    contested = tuple(move for move in wanted if wanting[move.home] > 1)
    return Plan(moves=tuple(move for move in wanted if wanting[move.home] == 1),
                left=(*left, *(Left(move.source, TWO_WANT_ONE_HOME) for move in contested)),
                wanting_one_home=contested)


def _wanting_each_home(plan: Plan) -> list[list[Move]]:
    wanted_by = defaultdict(list)
    for move in plan.wanting_one_home:
        wanted_by[move.home].append(move)
    return list(wanted_by.values())


def _hold_the_same(contenders: list[Move]) -> bool:
    first, *others = contenders
    return all(filecmp.cmp(first.source, other.source, shallow=False) for other in others)


def with_spare_copies_to_delete(plan: Plan) -> Plan:
    moves, spares, settled = list(plan.moves), [], set()
    for kept, *others in filter(_hold_the_same, _wanting_each_home(plan)):
        moves.append(kept)
        spares.extend(Spare(other.source, kept.home, other.kind) for other in others)
        settled.update({kept.source, *(other.source for other in others)})
    return Plan(moves=tuple(moves), spares=tuple(spares),
                left=tuple(stays for stays in plan.left if stays.path not in settled),
                wanting_one_home=tuple(move for move in plan.wanting_one_home if move.source not in settled))


def wanting_one_home(plan: Plan, library: Path, *, folders_deep: int) -> dict[str, dict]:
    told: dict[str, dict] = {}
    for contenders in _wanting_each_home(plan):
        first = contenders[0]
        of_its_kind = told.setdefault(first.kind, {"homes": 0, "holding the same": 0, "from": Counter()})
        of_its_kind["homes"] += 1
        of_its_kind["holding the same"] += _hold_the_same(contenders)
        of_its_kind["from"][" + ".join(sorted(
            "/".join(move.source.relative_to(library).parts[:folders_deep]) for move in contenders))] += 1
    return {kind: {**counted, "from": dict(counted["from"])} for kind, counted in told.items()}


def keep(plan: Plan, file: Path) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    write_whole(file, json.dumps({
        "moves": [[str(move.source), str(move.home), move.kind, move.size] for move in plan.moves],
        "spares": [[str(spare.source), str(spare.same_as), spare.kind] for spare in plan.spares],
        "left": [[str(stays.path), stays.why] for stays in plan.left]}))


def kept(file: Path) -> Plan:
    held = json.loads(file.read_text(encoding="utf-8"))
    return Plan(moves=tuple(Move(Path(source), Path(home), kind, size) for source, home, kind, size in held["moves"]),
                spares=tuple(Spare(Path(source), Path(same_as), kind) for source, same_as, kind in held["spares"]),
                left=tuple(Left(Path(path), why) for path, why in held["left"]))


@dataclass(frozen=True)
class Batches:
    of: int
    then: Callable[[Plan], object]


WITHOUT_STOPPING = Batches(of=sys.maxsize, then=lambda _plan: None)


def carry_out(plan: Plan, *, rename: Callable[[Path, Path], None] = Path.rename,
              batches: Batches = WITHOUT_STOPPING, way_out: Path | None = None) -> None:
    done = 0
    for did in chain((_moved(move, rename) for move in plan.moves),
                     (_deleted_through(way_out, spare) for spare in plan.spares)):
        done += did
        if did and done % batches.of == 0:
            batches.then(plan)
    if done % batches.of:
        batches.then(plan)


def _moved(move: Move, rename: Callable[[Path, Path], None]) -> bool:
    if _already_home(move):
        return False
    if move.home.exists():
        raise HomeIsTaken(move.home)
    move.home.parent.mkdir(parents=True, exist_ok=True)
    rename(move.source, move.home)
    return True


def _deleted_through(way_out: Path, spare: Spare) -> bool:
    if not spare.source.exists():
        return False
    if not filecmp.cmp(spare.source, spare.same_as, shallow=False):
        raise ASpareCopyDiffers(spare.kind)
    way_out.mkdir(parents=True, exist_ok=True)
    spare.source.replace(way_out / spare.source.name).unlink()
    return True


def in_neither_place(plan: Plan) -> list[Move]:
    return [move for move in plan.moves if not move.source.exists() and not move.home.exists()]


def _already_home(move: Move) -> bool:
    return move.home.exists() and not move.source.exists()


def unproved(plan: Plan) -> list[Left]:
    return [*(Left(move.home, wrong) for move in plan.moves if (wrong := _wrong_with(move)) is not None),
            *(Left(spare.source, A_SPARE_COPY_IS_STILL_THERE) for spare in plan.spares if spare.source.exists())]


def _wrong_with(move: Move) -> str | None:
    if move.source.exists() or not move.home.is_file():
        return NOT_IN_ITS_HOME
    return None if move.home.stat().st_size == move.size else NOT_THE_SIZE_IT_WAS


def moved_and_proved(plan_file: Path, plan_anew: Callable[[], Plan], *, batches: Batches = WITHOUT_STOPPING,
                     way_out: Path | None = None) -> list[Left]:
    if not plan_file.exists():
        _keep_if_it_leaves_nothing(plan_anew(), plan_file)
    plan = kept(plan_file)
    carry_out(plan, batches=batches, way_out=way_out)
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
