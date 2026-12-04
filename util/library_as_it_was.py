from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from app_support import library_layout, video_kind
from app_support.json_store import read_json_or_empty
from app_support.library_layout import Place

from util import video_kind as recorded
from util.library_reorganization import Left, Move, Plan, planned
from util.media_files import is_finalized_video_file
from util.versions import is_processed_stem

NOTHING_PLANS_IT = "nothing plans a home for it"
ORIGENERATORS_TO_PLACE = "only Origenerator knows the folder of the workflow that made it"

_CATEGORY_OF_A_KIND = {video_kind.FULL_LENGTH: library_layout.FULL, video_kind.EXCERPT: library_layout.CLIPS}


@dataclass(frozen=True)
class AsItWas:
    library: Path
    non_ai_videos: Path
    ai_originals: Path
    ai_enhanced: Path
    made_by_origenerator: str

    @property
    def filing(self) -> library_layout.Filing:
        return library_layout.Filing(self.library, reorganized=False)


_ITS_RECORD_NAMES_NO_KIND_OR_NO_SHAPE = "its record names no kind or no shape"


class RecordsNameNoKindOrNoShape(Exception):
    pass


def plan_of(was: AsItWas) -> Plan:
    sizes = _sizes_of_every_file_under(was.filing.records.parent)
    wanted, left = {}, []
    for found in _placed(was, sizes):
        if isinstance(found, Left):
            left.append(found)
        else:
            wanted[found] = None
    if unfiled := sum(stays.why == _ITS_RECORD_NAMES_NO_KIND_OR_NO_SHAPE for stays in left):
        raise RecordsNameNoKindOrNoShape(f"the records of {unfiled} non-AI videos name no kind or no shape")
    spoken_for = {move.source for move in wanted} | {stays.path for stays in left}
    return planned(wanted, [*left, *(Left(file, NOTHING_PLANS_IT) for file in sizes if file not in spoken_for)])


def _sizes_of_every_file_under(folder: Path) -> dict[Path, int]:
    sizes = {}
    for parent, _folders, _names in os.walk(folder):
        with os.scandir(parent) as entries:
            sizes.update({Path(entry.path): entry.stat().st_size for entry in entries if entry.is_file()})
    return sizes


def _placed(was: AsItWas, sizes: dict[Path, int]) -> Iterator[Move | Left]:
    for video in (file for file in sizes if is_finalized_video_file(file)):
        place = _place_of(video, was)
        if isinstance(place, Place):
            yield from _with_what_is_kept_for_it(video, place, was, sizes)
        elif place is not None:
            yield Left(video, place)


def _place_of(video: Path, was: AsItWas) -> Place | str | None:
    if video.is_relative_to(was.non_ai_videos):
        return _place_of_a_non_ai_video(video, was, read_json_or_empty(was.filing.record_of(video)))
    for kept_in, stage, source_comes_first in ((was.ai_originals, library_layout.ORIGINALS, True),
                                               (was.ai_enhanced, library_layout.ENHANCED, False)):
        if video.is_relative_to(kept_in) and len(folders := video.relative_to(kept_in).parts[:-1]) == 2:
            source, shape = folders if source_comes_first else reversed(folders)
            return _place_of_an_ai_video(stage, shape, source, was)
    return None


def _place_of_an_ai_video(stage: str, shape: str, source: str, was: AsItWas) -> Place | str:
    if source == was.made_by_origenerator:
        return ORIGENERATORS_TO_PLACE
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


def _with_what_is_kept_for_it(video: Path, place: Place, was: AsItWas, sizes: dict[Path, int]) -> Iterator[Move]:
    home = place.folder_in(was.library, library_layout.ITEMS) / video.name
    yield Move(video, home, f"{place.stage} {place.intelligence} {place.item_type}", sizes[video])
    record_home, funscript_home, _sound_home = library_layout.kept_for(home)
    for kept, its_home, kind in ((was.filing.record_of(video), record_home, "records"),
                                 (was.filing.script_of(video), funscript_home, "funscripts")):
        if kept in sizes:
            yield Move(kept, its_home, kind, sizes[kept])
