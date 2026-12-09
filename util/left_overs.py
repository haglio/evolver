from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from app_support import funscript, library_layout
from app_support.library_layout import Place

from util.library_as_it_was import (
    IN_NO_FOLDER,
    NOTHING_PLANS_IT,
    AsItWas,
    homes_of_the_videos_moved,
    in_the_trash_beside,
    place_of_an_ai_video_kept_at,
    size_if_there,
)
from util.library_reorganization import TWO_WANT_ONE_HOME, Left, Move, Plan, kind_filed_at, planned
from util.media_files import (
    is_finished_video_name,
    is_partial_path,
    partial_stem,
)

APP_DATA = "app_data"
VIDEO_STILLS = "video_stills"
ITS_VIDEO_STAYS = "the video it belongs to is left where it is"
FUNESTRA = "funestra"
FUNSCRIPTS_SET_APART = "funscripts_set_apart"
PROJECTS = "projects"
ORIGENERATOR_WRITES_IT_THERE_FOR_THE_PHONE = "Origenerator rewrites it there for the phone app while it runs"
THE_TOOL_THAT_WROTE_IT_IS_NOT_KNOWN = "the tool that wrote it is not known"
_TOOL_OF_A_PROJECT = {".ofsp": "ofs", ".fgnproj": "fungen", ".scripture": "scripture"}
_RECORD = ".json"
_STILLS = frozenset({".png", ".gif", ".jpg", ".jpeg", ".webp"})


def filed(plan: Plan, was: AsItWas) -> Plan:
    unplanned = [stays.path for stays in plan.left if stays.why == NOTHING_PLANS_IT]
    known = _Known(was, _Videos.of(plan, was), _Projects.among(unplanned, was.scripts_tree.parent / PROJECTS))
    moves, left, staying = [], [], []
    for stays in plan.left:
        home = known.home_of(stays.path) if stays.why == NOTHING_PLANS_IT else None
        if home is None:
            left.append(stays)
        elif home == ORIGENERATOR_WRITES_IT_THERE_FOR_THE_PHONE:
            staying.append(Left(stays.path, home))
        elif isinstance(home, str):
            left.append(Left(stays.path, home))
        else:
            move = was.moved_where_it_is_kept(Move(stays.path, home, kind_filed_at(home, was.library), 0))
            if (size := size_if_there(move.source)) is not None:
                moves.append(replace(move, size=size))
    taken = {move.home for move in plan.moves}
    homed = planned((move for move in moves if move.home not in taken),
                    [*left, *(Left(move.source, TWO_WANT_ONE_HOME) for move in moves if move.home in taken)])
    return replace(plan, moves=(*plan.moves, *homed.moves), left=homed.left, staying=tuple(staying), wanting_one_home=(
        *plan.wanting_one_home, *homed.wanting_one_home, *(move for move in moves if move.home in taken)))


@dataclass(frozen=True)
class _Videos:
    homes: dict[str, list[Path]]
    left: frozenset[str]
    library: Path

    @classmethod
    def of(cls, plan: Plan, was: AsItWas) -> _Videos:
        homes = {stem: [was.as_the_library_names(home) for home in its_homes]
                 for stem, its_homes in homes_of_the_videos_moved(plan.moves).items()}
        return cls(homes, frozenset(stays.path.stem for stays in plan.left if is_finished_video_name(stays.path)),
                   was.library)

    def trash_place_in(self, tree: str, file: Path) -> Path | str | None:
        named = _name_of_its_video(file)
        if named in self.left:
            return ITS_VIDEO_STAYS
        match self.homes.get(named, []):
            case []:
                return None
            case [home, *_set_apart_or_filed_elsewhere]:
                if tree == library_layout.ITEMS:
                    return in_the_trash_beside(home, file.name)
                return _in_the_trash_of(library_layout.place_filed_at(home), self.library, tree, file.name)


@dataclass(frozen=True)
class _Projects:
    folder: Path
    tools_in: dict[str, tuple[str, ...]]

    @classmethod
    def among(cls, files: list[Path], folder: Path) -> _Projects:
        tools_in = {}
        for file in (file for file in files if file.is_relative_to(folder)):
            tools = tools_in.setdefault(_top_folder(file.relative_to(folder)), set())
            if (tool := _TOOL_OF_A_PROJECT.get(file.suffix.lower())) is not None:
                tools.add(tool)
        return cls(folder, {top: tuple(sorted(tools)) for top, tools in tools_in.items()})

    def home_of(self, file: Path, library: Path) -> Path | str | None:
        if not file.is_relative_to(self.folder):
            return None
        inside = file.relative_to(self.folder)
        tool = _TOOL_OF_A_PROJECT.get(file.suffix.lower()) or next(iter(self.tools_in[_top_folder(inside)]), None)
        return THE_TOOL_THAT_WROTE_IT_IS_NOT_KNOWN if tool is None else library / APP_DATA / tool / PROJECTS / inside


def _top_folder(inside: Path) -> str:
    return inside.parts[0] if len(inside.parts) > 1 else ""


def _name_of_its_video(file: Path) -> str:
    if is_partial_path(file):
        return partial_stem(file)
    named = file.name.partition(funscript.EXTENSION)[0] if funscript.EXTENSION in file.name else file.stem
    return Path(named).stem if is_finished_video_name(Path(named)) else named


@dataclass(frozen=True)
class _Known:
    was: AsItWas
    videos: _Videos
    projects: _Projects

    def home_of(self, file: Path) -> Path | str | None:
        return next((home for home in (
            self._phone_apps_list(file), self._a_still_beside_origenerators_videos(file),
            self._kept_beside_origenerators_videos(file), self._a_mark_or_record(file),
            self._an_unfinished_encode(file), self._a_genau_sound(file),
            self.projects.home_of(file, self.was.library), self._a_funscript_set_apart(file)) if home is not None),
            None)

    def _phone_apps_list(self, file: Path) -> str | None:
        return ORIGENERATOR_WRITES_IT_THERE_FOR_THE_PHONE if file.parent == self.was.filing.records else None

    def _a_still_beside_origenerators_videos(self, file: Path) -> Path | None:
        origenerators_videos = self.was.filing.items / self.was.made_by_origenerator
        if not file.is_relative_to(origenerators_videos) or file.suffix.lower() not in _STILLS:
            return None
        return self.was.library / APP_DATA / self.was.made_by_origenerator / VIDEO_STILLS / file.relative_to(
            origenerators_videos)

    def _kept_beside_origenerators_videos(self, file: Path) -> Path | str | None:
        for origenerators, tree, suffix in _kept_beside_origenerators_videos(self.was):
            if file.is_relative_to(origenerators) and file.suffix == suffix:
                return self.videos.trash_place_in(tree, file) or _origenerators_trash(
                    self.was, tree, file, origenerators)
        return None

    def _a_mark_or_record(self, file: Path) -> Path | str | None:
        if not file.is_relative_to(self.was.generated_marks_tree) and not (
                file.is_relative_to(self.was.filing.records) and file.suffix == _RECORD):
            return None
        return self.videos.trash_place_in(library_layout.METADATA, file) or _trash_of_a_mark_or_record(
            file, self.was)

    def _an_unfinished_encode(self, file: Path) -> Path | str | None:
        if not is_partial_path(file):
            return None
        if file.is_relative_to(self.was.non_ai_videos):
            return self.videos.trash_place_in(library_layout.ITEMS, file)
        if (of_an_ai_video := place_of_an_ai_video_kept_at(file, self.was)) is not None:
            return self.videos.trash_place_in(library_layout.ITEMS, file) or _in_the_trash_of(
                of_an_ai_video, self.was.library, library_layout.ITEMS, file.name)
        genau = self.was.genau
        if genau is None or genau.flicks is None or not file.is_relative_to(genau.flicks.parent):
            return None
        return self._beside_its_cut_or_in_genaumachers_trash(library_layout.ITEMS, file)

    def _a_genau_sound(self, file: Path) -> Path | str | None:
        if self.was.genau is None or not file.is_relative_to(self.was.genau.sounds):
            return None
        return self._beside_its_cut_or_in_genaumachers_trash(library_layout.AUDIO, file)

    def _beside_its_cut_or_in_genaumachers_trash(self, tree: str, file: Path) -> Path | str:
        return self.videos.trash_place_in(tree, file) or _in_the_trash(
            self.was, tree, file, library_layout.NON_AI, library_layout.GENAUMACHER, IN_NO_FOLDER,
            kept_among=self.was.genau.kept_among)

    def _a_funscript_set_apart(self, file: Path) -> Path | str | None:
        if funscript.EXTENSION not in file.name or not _is_set_apart_among_the_scripts(file, self.was):
            return None
        return self.videos.trash_place_in(library_layout.FUNSCRIPTS, file) or (
            self.was.library / APP_DATA / FUNESTRA / FUNSCRIPTS_SET_APART / file.relative_to(
                self.was.scripts_tree.parent))


def _is_set_apart_among_the_scripts(file: Path, was: AsItWas) -> bool:
    scripts = was.scripts_tree.parent
    return file.is_relative_to(scripts) and not any(file.is_relative_to(folder) for folder in (
        scripts / PROJECTS, was.generated_marks_tree))


def _kept_beside_origenerators_videos(was: AsItWas) -> tuple[tuple[Path, str, str], ...]:
    return ((was.filing.items / was.made_by_origenerator, library_layout.FUNSCRIPTS, funscript.EXTENSION),
            (was.scripts_tree.parent / was.made_by_origenerator, library_layout.FUNSCRIPTS, funscript.EXTENSION),
            (was.filing.records / was.made_by_origenerator, library_layout.METADATA, _RECORD))


def _origenerators_trash(was: AsItWas, tree: str, file: Path, origenerators: Path) -> Path:
    workflow, *inside_it = file.parent.relative_to(origenerators).parts or (IN_NO_FOLDER,)
    trashed = _in_the_trash(was, tree, file, library_layout.AI, library_layout.ORIGENERATOR, workflow)
    return trashed.parent.joinpath(*inside_it, file.name)


def _trash_of_a_mark_or_record(file: Path, was: AsItWas) -> Path | None:
    if (kind := _kind_of_a_non_ai_videos_mark(file, was)) is not None:
        return _in_the_trash(was, library_layout.METADATA, file, library_layout.NON_AI, *kind)
    if was.made_by_origenerator in file.parent.relative_to(was.filing.records.parent).parts:
        return _in_the_trash(was, library_layout.METADATA, file, library_layout.AI, library_layout.ORIGENERATOR,
                             IN_NO_FOLDER)
    return None


def _kind_of_a_non_ai_videos_mark(file: Path, was: AsItWas) -> tuple[str, str] | None:
    marks = was.generated_marks_tree / library_layout.FLAT / library_layout.NON_AI
    if not file.is_relative_to(marks):
        return None
    match file.relative_to(marks).parts:
        case (subcategory, (library_layout.FULL | library_layout.CLIPS) as category, *_folders, _name):
            return category, subcategory
    return None


def _in_the_trash(was: AsItWas, tree: str, file: Path, intelligence: str, category: str, subcategory: str, *,
                  kept_among: str = library_layout.VIDEOS) -> Path:
    return _in_the_trash_of(Place(library_layout.TRASH, kept_among, library_layout.FLAT,
                                  library_layout.UNSPECIFIED_GEOMETRY, intelligence, category, subcategory),
                            was.library, tree, file.name)


def _in_the_trash_of(place: Place, library: Path, tree: str, name: str) -> Path:
    return replace(place, stage=library_layout.TRASH).folder_in(library, tree) / name
