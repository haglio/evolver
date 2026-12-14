from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import chain
from pathlib import Path

from app_support import (
    cut_sessions,
    flick_folder,
    funscript,
    library_layout,
    video_ids,
    video_kind,
    vr_projection,
)
from app_support.json_store import read_json_or_empty
from app_support.library_layout import Place
from app_support.pcloud.places import library_in_pcloud
from app_support.video_names import is_processed_stem

from util import ffprobe, lanes, script_library
from util import video_kind as recorded
from util.library_reorganization import (
    KIND_KEPT_IN_A_TREE,
    Left,
    Mark,
    Move,
    Plan,
    kind_filed_at,
    planned,
)
from util.media_files import is_finished_video_name
from util.versions import sorted_stem_of

NOTHING_PLANS_IT = "nothing plans a home for it"
IN_NO_FOLDER = "other"

_CATEGORY_OF_A_KIND = {video_kind.FULL_LENGTH: library_layout.FULL, video_kind.EXCERPT: library_layout.CLIPS}


@dataclass(frozen=True)
class GenauAsItWas:
    flicks: Path | None
    sounds: Path
    sessions: Path
    kept_among: str


@dataclass(frozen=True)
class AsItWas:
    library: Path
    non_ai_videos: Path
    ai_originals: Path
    ai_enhanced: Path
    made_by_origenerator: str
    made_for_genau: str | None = None
    ai_enhanced_trash: Path | None = None
    vr_videos: Path | None = None
    pcloud_drives: Sequence[Path] = ()
    genau: GenauAsItWas | None = None
    kept_only_in_pcloud: Mapping[Path, Path] = field(default_factory=dict)

    @property
    def filing(self) -> library_layout.Filing:
        return library_layout.Filing(self.library, reorganized=False)

    @property
    def scripts_tree(self) -> Path:
        return funscript.scripts_tree_in(self.filing.records.parent)

    @property
    def generated_marks_tree(self) -> Path:
        return funscript.generated_marks_tree_in(self.filing.records.parent)

    @property
    def folders_kept_elsewhere(self) -> dict[Path, Path]:
        vr = {} if self.vr_videos is None else {self.filing.items / lanes.VR_FOLDER: self.vr_videos}
        return {**self.kept_only_in_pcloud, **vr}

    def moved_where_it_is_kept(self, move: Move) -> Move:
        for named, kept_in in self.folders_kept_elsewhere.items():
            if move.source.is_relative_to(named):
                its_library = library_as_shown_on_the_drive_of(
                    kept_in, self.library, pcloud_drives=self.pcloud_drives) or self.library
                return replace(move, source=kept_in / move.source.relative_to(named),
                               home=its_library / move.home.relative_to(self.library))
        return move

    def where_it_is_kept(self, file: Path) -> Path:
        return self.moved_where_it_is_kept(Move(file, self.library, "", 0)).source

    def as_the_library_names(self, file: Path) -> Path:
        for named, kept_in in self.folders_kept_elsewhere.items():
            if file.is_relative_to(kept_in):
                return named / file.relative_to(kept_in)
        shown_in = library_as_shown_on_the_drive_of(file, self.library, pcloud_drives=self.pcloud_drives)
        return file if shown_in is None else self.library / file.relative_to(shown_in)


def homes_of_the_videos_moved(moves: Iterable[Move], *,
                              from_folder: Path | None = None) -> dict[str, list[Path]]:
    homes = {}
    for move in moves:
        if is_finished_video_name(move.source) and (from_folder is None or move.source.is_relative_to(from_folder)):
            homes.setdefault(move.source.stem, []).append(move.home)
    return homes


def in_the_trash_beside(home: Path, name: str) -> Path:
    return library_layout.filed_again(home, stage=library_layout.TRASH).with_name(name)


def shown_on_a_pcloud_drive(drive: Path, in_pcloud: str) -> Path:
    return drive.joinpath(*in_pcloud.strip("/").split("/"))


def library_as_shown_on_the_drive_of(folder: Path | None, library: Path, *,
                                     pcloud_drives: Sequence[Path]) -> Path | None:
    for drive in pcloud_drives:
        if folder is not None and folder.is_relative_to(drive):
            return shown_on_a_pcloud_drive(drive, library_in_pcloud(library, pcloud_drives=pcloud_drives))
    return None


def folders_kept_only_in_pcloud_once_moved(plan: Plan, was: AsItWas) -> dict[Path, Path]:
    filed_under_here = {folder for move in plan.moves if move.home.is_relative_to(was.library)
                        for folder in move.home.relative_to(was.library).parents}
    folders = {}
    for move in plan.moves:
        shown_in = library_as_shown_on_the_drive_of(move.home, was.library, pcloud_drives=was.pcloud_drives)
        if shown_in is None:
            continue
        folder = move.home.relative_to(shown_in).parent
        while len(folder.parts) > 1 and folder.parent not in filed_under_here:
            folder = folder.parent
        folders[was.library / folder] = shown_in / folder
    return folders


ORIGENERATOR_NAMES_NO_HOME = "Origenerator names no home for it"


@dataclass(frozen=True)
class PlannedElsewhere:
    homes: Mapping[Path, Path]
    with_no_home: frozenset[Path] = frozenset()

    @classmethod
    def kept_in(cls, plan_file: Path) -> PlannedElsewhere:
        kept = read_json_or_empty(plan_file)
        return cls({Path(file): Path(home) for file, home in kept.get("moves", ())},
                   frozenset(map(Path, kept.get("with no home", ()))))

    def plans(self, file: Path) -> bool:
        return file in self.homes or file in self.with_no_home


NOTHING_PLANNED_ELSEWHERE = PlannedElsewhere({})

_ITS_RECORD_NAMES_NO_KIND_OR_NO_SHAPE = "its record names no kind or no shape"


class RecordsNameNoKindOrNoShape(Exception):
    pass


def plan_of(was: AsItWas, elsewhere: PlannedElsewhere = NOTHING_PLANNED_ELSEWHERE, *,
            shape_measured: Callable[[Path], str] = ffprobe.orientation_of) -> Plan:
    sizes = _sizes_of_every_file_under(was.filing.records.parent, was.kept_only_in_pcloud)
    found = _Found(was)
    found.take(chain(_planned_elsewhere(elsewhere, was, sizes), _placed(was, sizes, elsewhere),
                     _vr_videos_placed(was, sizes)))
    found.take(_trashed_enhanced_placed(was, sizes, elsewhere, found.wanted))
    ties = []
    found.take(_cuts_placed(was, sizes, elsewhere, _VideosCutFrom.among(found.wanted), ties, shape_measured))
    if unfiled := sum(stays.why == _ITS_RECORD_NAMES_NO_KIND_OR_NO_SHAPE for stays in found.left):
        raise RecordsNameNoKindOrNoShape(f"the records of {unfiled} non-AI videos name no kind or no shape")
    return replace(planned(found.wanted, [*found.left, *(
        Left(file, NOTHING_PLANS_IT) for file in sizes if file not in found.spoken_for)]), ties=tuple(ties))


@dataclass
class _Found:
    was: AsItWas
    wanted: dict[Move, None] = field(default_factory=dict)
    left: list[Left] = field(default_factory=list)
    spoken_for: set[Path] = field(default_factory=set)

    def take(self, placed: Iterable[Move | Left]) -> None:
        for one in placed:
            if isinstance(one, Left):
                self.left.append(one)
                self.spoken_for.add(one.path)
            else:
                self.wanted[self.was.moved_where_it_is_kept(one)] = None
                self.spoken_for.add(one.source)


def _sizes_of_every_file_under(folder: Path, kept_elsewhere: Mapping[Path, Path]) -> dict[Path, int]:
    sizes = {}
    for named, kept_in in ((folder, folder), *kept_elsewhere.items()):
        for parent, folders, _names in os.walk(kept_in):
            folders[:] = [inside for inside in folders if Path(parent, inside) not in kept_elsewhere]
            with os.scandir(parent) as entries:
                sizes.update({named / Path(entry.path).relative_to(kept_in): entry.stat().st_size
                              for entry in entries if entry.is_file()})
    return sizes


def _planned_elsewhere(elsewhere: PlannedElsewhere, was: AsItWas, sizes: dict[Path, int]) -> Iterator[Move | Left]:
    yield from (Left(file, ORIGENERATOR_NAMES_NO_HOME) for file in elsewhere.with_no_home)
    for file, home in elsewhere.homes.items():
        if file in sizes and is_finished_video_name(file):
            yield from _with_what_is_kept_for_it(file, home, was, sizes)
        elif (size := size_if_there(file)) is not None:
            yield Move(file, home, kind_filed_at(home, was.library), size)


def size_if_there(file: Path) -> int | None:
    try:
        return file.stat().st_size
    except FileNotFoundError:
        return None


def _placed(was: AsItWas, sizes: dict[Path, int], elsewhere: PlannedElsewhere) -> Iterator[Move | Left]:
    for video in (file for file in sizes if is_finished_video_name(file) and not elsewhere.plans(file)):
        place = _place_of(video, was)
        if isinstance(place, Place):
            yield from _with_what_is_kept_for_it(
                video, place.folder_in(was.library, library_layout.ITEMS) / video.name, was, sizes)
        elif place is not None:
            yield Left(video, place)


def _place_of(video: Path, was: AsItWas) -> Place | str | None:
    if video.is_relative_to(was.non_ai_videos):
        return _place_of_a_non_ai_video(video, was, read_json_or_empty(was.filing.record_of(video)))
    return place_of_an_ai_video_kept_at(video, was)


def place_of_an_ai_video_kept_at(video: Path, was: AsItWas) -> Place | None:
    for kept_in, stage, source_comes_first in ((was.ai_originals, library_layout.ORIGINALS, True),
                                               (was.ai_enhanced, library_layout.ENHANCED, False)):
        if video.is_relative_to(kept_in) and len(folders := video.relative_to(kept_in).parts[:-1]) == 2:
            source, shape = folders if source_comes_first else reversed(folders)
            return _place_of_an_ai_video(stage, shape, source, was)
    return None


def _in_no_folder_of_origenerators(stage: str, item_type: str, shape: str) -> Place:
    return Place(stage, item_type, library_layout.FLAT, shape, library_layout.AI, library_layout.ORIGENERATOR,
                 IN_NO_FOLDER)


def _place_of_an_ai_video(stage: str, shape: str, source: str, was: AsItWas) -> Place:
    if source in (was.made_by_origenerator, was.made_for_genau):
        return _in_no_folder_of_origenerators(stage, library_layout.VIDEOS, shape)
    return Place(stage, library_layout.VIDEOS, library_layout.FLAT, shape, library_layout.AI,
                 library_layout.EXTERNAL_SITE, source)


def _place_of_a_non_ai_video(video: Path, was: AsItWas, record: dict) -> Place | str:
    category = _CATEGORY_OF_A_KIND.get(recorded.kind_of(record))
    shape = recorded.orientation_of(record)
    if category is None or not shape:
        return _ITS_RECORD_NAMES_NO_KIND_OR_NO_SHAPE
    stage = library_layout.ENHANCED if is_processed_stem(video.stem) else library_layout.ORIGINALS
    return Place(stage, library_layout.VIDEOS, library_layout.FLAT, shape, library_layout.NON_AI,
                 category, video.relative_to(was.non_ai_videos).parts[0])


ITS_ORIGINAL_HAS_NO_HOME_PLANNED = "the video it was enhanced from has no home planned"


def _trashed_enhanced_placed(was: AsItWas, sizes: dict[Path, int], elsewhere: PlannedElsewhere,
                             wanted: Mapping[Move, None]) -> Iterator[Move | Left]:
    if was.ai_enhanced_trash is None:
        return
    homes_of_originals = homes_of_the_videos_moved(wanted, from_folder=was.ai_originals)
    for trashed in sorted(file for file in sizes if file.is_relative_to(was.ai_enhanced_trash)
                          and is_finished_video_name(file) and not elsewhere.plans(file)):
        match homes_of_originals.get(sorted_stem_of(trashed.stem), []):
            case [home]:
                yield from _with_what_is_kept_for_it(trashed, in_the_trash_beside(home, trashed.name), was, sizes)
            case _:
                yield Left(trashed, ITS_ORIGINAL_HAS_NO_HOME_PLANNED)


def _vr_videos_placed(was: AsItWas, sizes: dict[Path, int]) -> Iterator[Move | Left]:
    for vr in lanes.vr_videos_kept_in(was.vr_videos, was.filing.items):
        record = read_json_or_empty(was.filing.record_of(vr.in_library))
        category = _CATEGORY_OF_A_KIND.get(recorded.kind_of(record))
        source, *_folders_inside_it, name = vr.video.relative_to(was.vr_videos).parts
        if category is None:
            yield Left(vr.in_library, _ITS_RECORD_NAMES_NO_KIND_OR_NO_SHAPE)
            continue
        home = Place(library_layout.ORIGINALS, library_layout.VIDEOS, library_layout.VR,
                     vr_projection.filed_under(name, record), library_layout.NON_AI, category,
                     source).folder_in(was.library, library_layout.ITEMS) / name
        yield Move(vr.in_library, home, kind_filed_at(home, was.library), vr.video.stat().st_size)
        yield from _what_is_kept_for(vr.in_library, home, was, sizes)


def _with_what_is_kept_for_it(video: Path, home: Path, was: AsItWas, sizes: dict[Path, int]) -> Iterator[Move]:
    yield Move(video, home, kind_filed_at(home, was.library), sizes[video])
    yield from _what_is_kept_for(video, home, was, sizes)


def _what_is_kept_for(video: Path, home: Path, was: AsItWas, sizes: dict[Path, int]) -> Iterator[Move]:
    record_home, funscript_home, sound_home = library_layout.kept_for(home)
    sound = was.genau.sounds / f"{video.stem}.mp3" if _is_a_cut(home, was) else None
    for kept, its_home in ((was.filing.record_of(video), record_home),
                           (was.filing.script_of(video), funscript_home), (sound, sound_home)):
        if kept in sizes:
            yield Move(kept, its_home, kind_filed_at(its_home, was.library), sizes[kept])


CUT_FROM_A_VIDEO_FOUND_BY_ITS_ID = "by its id"
CUT_FROM_A_VIDEO_FOUND_BY_ITS_FILE_NAME = "by its file name"
CUT_FROM_NO_VIDEO_FOUND = "not at all"
ITS_RECORD_NAMES_NO_SHAPE = "its record names no shape"


@dataclass(frozen=True)
class _VideosCutFrom:
    by_id: Mapping[str, Place]
    by_name: Mapping[str, frozenset[Place]] = field(default_factory=dict)

    @classmethod
    def among(cls, wanted: Mapping[Move, None]) -> _VideosCutFrom:
        by_id, by_name = {}, {}
        for move in (move for move in wanted if move.kind == KIND_KEPT_IN_A_TREE[library_layout.METADATA]):
            filed = library_layout.place_filed_at(move.home)
            by_name.setdefault(move.source.stem, set()).add(filed)
            if (given := video_ids.recorded_id(read_json_or_empty(move.source))) is not None:
                by_id[given] = filed
        return cls(by_id, {stem: frozenset(places) for stem, places in by_name.items()})

    def named_by(self, reference: Mapping[str, str]) -> tuple[Place | None, str]:
        if (filed := self.by_id.get(reference.get(video_ids.REFERENCE_ID_KEY, ""))) is not None:
            return filed, CUT_FROM_A_VIDEO_FOUND_BY_ITS_ID
        match tuple(self.by_name.get(Path(reference.get(video_ids.REFERENCE_PATH_KEY, "")).stem, ())):
            case (filed,):
                return filed, CUT_FROM_A_VIDEO_FOUND_BY_ITS_FILE_NAME
        return None, CUT_FROM_NO_VIDEO_FOUND


def _is_a_cut(home: Path, was: AsItWas) -> bool:
    filed = library_layout.place_filed_at(home)
    return was.genau is not None and filed is not None and filed.item_type == was.genau.kept_among


def _cuts_placed(was: AsItWas, sizes: dict[Path, int], elsewhere: PlannedElsewhere, videos: _VideosCutFrom,
                 ties: list[str], shape_measured: Callable[[Path], str]) -> Iterator[Move | Left]:
    if was.genau is None or was.genau.flicks is None:
        return
    for kept_in, stage in ((was.genau.flicks, None),
                           (flick_folder.trash_folder_beside(was.genau.flicks), library_layout.TRASH)):
        for cut in sorted(file for file in sizes if file.is_relative_to(kept_in) and is_finished_video_name(file)
                          and not elsewhere.plans(file)):
            if cut.is_relative_to(flick_folder.ai_flicks_in(kept_in)):
                yield from _with_what_is_kept_for_it(cut, _home_of_a_cut_a_model_made(
                    cut, stage, shape_measured(was.where_it_is_kept(cut)), was), was, sizes)
                continue
            vr = cut.is_relative_to(flick_folder.vr_flicks_in(kept_in))
            if not vr and not cut.is_relative_to(flick_folder.non_ai_flicks_in(kept_in)):
                continue
            record = read_json_or_empty(was.filing.record_of(cut))
            geometry = vr_projection.filed_under(cut.name, record) if vr else recorded.orientation_of(record)
            if not geometry:
                yield Left(cut, ITS_RECORD_NAMES_NO_SHAPE)
                continue
            cut_from, tie = videos.named_by(cut_sessions.video_cut_into(cut, was.genau.sessions))
            ties.append(tie)
            place = replace(library_layout.place_of_a_cut(cut_from, vr=vr, kept_among=was.genau.kept_among),
                            stage=stage or library_layout.ORIGINALS, geometry=geometry)
            if stage is None and is_processed_stem(cut.stem) and place.enhanced() is not None:
                place = place.enhanced()
            yield from _with_what_is_kept_for_it(cut, place.folder_in(was.library, library_layout.ITEMS) / cut.name,
                                                 was, sizes)


def _home_of_a_cut_a_model_made(cut: Path, stage: str | None, shape: str, was: AsItWas) -> Path:
    among = library_layout.ENHANCED if is_processed_stem(cut.stem) else library_layout.ORIGINALS
    return _in_no_folder_of_origenerators(stage or among, was.genau.kept_among, shape).folder_in(
        was.library, library_layout.ITEMS) / cut.name


def with_generated_marks_into_records(plan: Plan, was: AsItWas) -> Plan:
    reorganized = library_layout.Filing(was.library, reorganized=True)
    unplanned = {stays.path for stays in plan.left if stays.why == NOTHING_PLANS_IT}
    marks = []
    for script, home in chain(((move.source, move.home) for move in plan.moves),
                              ((spare.source, spare.same_as) for spare in plan.spares)):
        mark = funscript.generated_mark_of(script, scripts_tree=was.scripts_tree,
                                          marks_tree=was.generated_marks_tree)
        if mark in unplanned:
            marks.append(Mark(mark, script_library.record_marked_for(home, reorganized), script_library.GENERATED))
    written = {mark.source for mark in marks}
    return replace(plan, marks=tuple(marks), left=tuple(stays for stays in plan.left if stays.path not in written))
