from __future__ import annotations

import filecmp
import json
import os
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from itertools import chain
from pathlib import Path
from types import MappingProxyType

from app_support import library_layout
from app_support.file_channel import write_whole
from app_support.free_names import first_free_path
from app_support.json_store import locked_update, read_json_or_empty

TWO_WANT_ONE_HOME = "another file wants the same home"
NOT_IN_ITS_HOME = "not in its home"
NOT_THE_SIZE_IT_WAS = "not the size it was"
A_SPARE_COPY_IS_STILL_THERE = "a spare copy is still there"
A_MARK_IS_STILL_THERE = "a mark is still there"
ITS_RECORD_DOES_NOT_SAY_SO = "its record does not say what its mark said"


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
class Mark:
    source: Path
    record: Path
    says: str


@dataclass(frozen=True)
class Plan:
    moves: tuple[Move, ...]
    left: tuple[Left, ...]
    wanting_one_home: tuple[Move, ...] = ()
    spares: tuple[Spare, ...] = ()
    marks: tuple[Mark, ...] = ()
    ties: tuple[str, ...] = ()
    staying: tuple[Left, ...] = ()

    def counts(self) -> dict[str, dict[str, int]]:
        return {"to move": dict(Counter(move.kind for move in self.moves)),
                "cuts tied to the video they were cut from": dict(Counter(self.ties)),
                "spare copies to delete": dict(Counter(spare.kind for spare in self.spares)),
                "marks to write into records": dict(Counter(mark.says for mark in self.marks)),
                "left where it is": dict(Counter(stays.why for stays in self.left)),
                "staying where it is": dict(Counter(stays.why for stays in self.staying))}


KIND_KEPT_IN_A_TREE = MappingProxyType({
    library_layout.METADATA: "records", library_layout.FUNSCRIPTS: "funscripts", library_layout.AUDIO: "sounds"})


def kind_filed_at(home: Path, library: Path) -> str:
    tree = home.relative_to(library).parts[0]
    if tree != library_layout.ITEMS:
        return KIND_KEPT_IN_A_TREE.get(tree, f"kept in {tree}")
    return _kind_of_an_item_filed_in(library_layout.place_filed_at(home))


def _kind_of_an_item_filed_in(place: library_layout.Place) -> str:
    return f"{place.stage} {place.intelligence} {place.item_type}"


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


def with_one_file_in_each_home(plan: Plan) -> Plan:
    homes = _Homes({move.home: move for move in plan.moves})
    spares = list(plan.spares)
    for contenders in _wanting_each_home(plan):
        placed = [homes.taken.get(contenders[0].home) or homes.take(contenders[0])]
        for other in (move for move in contenders if move is not placed[0]):
            holding_the_same = next((move for move in placed if _hold_the_same([move, other])), None)
            if holding_the_same is None:
                placed.append(homes.take(homes.set_apart_in_the_trash(other)))
            else:
                spares.append(Spare(other.source, holding_the_same.home, other.kind))
    wanted = {move.source for move in plan.wanting_one_home}
    return replace(plan, moves=tuple(homes.taken.values()), spares=tuple(spares), wanting_one_home=(),
                   left=tuple(stays for stays in plan.left if stays.path not in wanted))


@dataclass
class _Homes:
    taken: dict[Path, Move]

    def take(self, move: Move) -> Move:
        self.taken[move.home] = move
        return move

    def set_apart_in_the_trash(self, move: Move) -> Move:
        trashed = library_layout.filed_again(move.home, stage=library_layout.TRASH) or move.home
        free = first_free_path(trashed, taken=self.taken.__contains__)
        return replace(move, home=free, kind=_kind_once_filed_again(move, free))


def _kind_once_filed_again(move: Move, home: Path) -> str:
    was_filed_in = library_layout.place_filed_at(move.home)
    if was_filed_in is None or move.kind != _kind_of_an_item_filed_in(was_filed_in):
        return move.kind
    return _kind_of_an_item_filed_in(library_layout.place_filed_at(home))


def keep(plan: Plan, file: Path) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    write_whole(file, json.dumps({
        "moves": [[str(move.source), str(move.home), move.kind, move.size] for move in plan.moves],
        "spares": [[str(spare.source), str(spare.same_as), spare.kind] for spare in plan.spares],
        "marks": [[str(mark.source), str(mark.record), mark.says] for mark in plan.marks],
        "left": [[str(stays.path), stays.why] for stays in plan.left]}))


def kept(file: Path) -> Plan:
    held = json.loads(file.read_text(encoding="utf-8"))
    return Plan(moves=tuple(Move(Path(source), Path(home), kind, size) for source, home, kind, size in held["moves"]),
                spares=tuple(Spare(Path(source), Path(same_as), kind) for source, same_as, kind in held["spares"]),
                marks=tuple(Mark(Path(source), Path(record), says) for source, record, says in held["marks"]),
                left=tuple(Left(Path(path), why) for path, why in held["left"]))


@dataclass(frozen=True)
class Batches:
    of: int
    then: Callable[[Plan], object]


WITHOUT_STOPPING = Batches(of=sys.maxsize, then=lambda _plan: None)


def carry_out(plan: Plan, *, rename: Callable[[Path, Path], None] = Path.rename,
              batches: Batches = WITHOUT_STOPPING, way_out: Path | None = None) -> None:
    _in_batches(chain((_moved(move, rename) for move in plan.moves),
                      (_deleted_through(way_out, spare) for spare in plan.spares),
                      (_written_into_its_record(mark, way_out) for mark in plan.marks)), batches, plan)


def _in_batches(each_did: Iterable[bool], batches: Batches, plan: Plan) -> int:
    done = 0
    for did in each_did:
        done += did
        if did and done % batches.of == 0:
            batches.then(plan)
    if done % batches.of:
        batches.then(plan)
    return done


def stage(plan: Plan, staged_file: Path, *, can_be_staged: Callable[[Move], bool] = lambda _move: True,
          batches: Batches = WITHOUT_STOPPING) -> int:
    to_stage = [move for move in plan.moves if can_be_staged(move) and not move.home.exists()]
    _write_down_as_staged(staged_file, dict.fromkeys(
        (*staged(staged_file), *((move.source, move.home) for move in to_stage))))
    return _in_batches((_linked_into_its_home(move) for move in to_stage), batches, plan)


def staged(staged_file: Path) -> list[tuple[Path, Path]]:
    if not staged_file.exists():
        return []
    return [(Path(source), Path(home)) for source, home in json.loads(staged_file.read_text(encoding="utf-8"))]


def _write_down_as_staged(staged_file: Path, pairs: Iterable[tuple[Path, Path]]) -> None:
    staged_file.parent.mkdir(parents=True, exist_ok=True)
    write_whole(staged_file, json.dumps([[str(source), str(home)] for source, home in pairs]))


def _linked_into_its_home(move: Move) -> bool:
    move.home.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(move.source, move.home)
    except FileNotFoundError:
        return False
    return True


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
    _leaves_the_library_and_is_deleted(spare.source, way_out)
    return True


def _leaves_the_library_and_is_deleted(file: Path, way_out: Path) -> None:
    way_out.mkdir(parents=True, exist_ok=True)
    file.replace(way_out / file.name).unlink()


def _written_into_its_record(mark: Mark, way_out: Path) -> bool:
    if not mark.source.exists():
        return False
    locked_update(mark.record, lambda recorded: {**recorded, mark.says: True})
    _leaves_the_library_and_is_deleted(mark.source, way_out)
    return True


def in_neither_place(plan: Plan) -> list[Move]:
    return [move for move in plan.moves if not move.source.exists() and not move.home.exists()]


def _already_home(move: Move) -> bool:
    return move.home.exists() and not move.source.exists()


def unproved(plan: Plan) -> list[Left]:
    a_mark_is_written_into = {mark.record for mark in plan.marks}
    return [*(Left(move.home, wrong) for move in plan.moves
              if (wrong := _wrong_with(move, has_grown=move.home in a_mark_is_written_into)) is not None),
            *(Left(spare.source, A_SPARE_COPY_IS_STILL_THERE) for spare in plan.spares if spare.source.exists()),
            *(_unproved_of(mark) for mark in plan.marks if _unproved_of(mark) is not None)]


def _unproved_of(mark: Mark) -> Left | None:
    if mark.source.exists():
        return Left(mark.source, A_MARK_IS_STILL_THERE)
    if read_json_or_empty(mark.record).get(mark.says) is not True:
        return Left(mark.record, ITS_RECORD_DOES_NOT_SAY_SO)
    return None


def _wrong_with(move: Move, *, has_grown: bool) -> str | None:
    if move.source.exists() or not move.home.is_file():
        return NOT_IN_ITS_HOME
    return None if has_grown or move.home.stat().st_size == move.size else NOT_THE_SIZE_IT_WAS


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
