from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from app_support import kino_folder, library_layout
from app_support.flick_folder import flicks_folder_in

import config
from util import run_reads
from util.media_files import library_videos, listed_videos

ORIGENERATOR_SOURCE = "origenerator"

GENAUMACHER_SOURCE = "genaumacher"

VR_FOLDER = "VR"


@dataclass(frozen=True)
class UpscaleLane:
    trash: Path


def kino_lane() -> UpscaleLane:
    return UpscaleLane(kino_folder.trash_folder_in(config.KINO_DIR))


def kino_upscales_dir() -> Path:
    return library_items() / library_layout.ENHANCED / library_layout.VIDEOS


def genau_source() -> str:
    return config.GENAU_SOURCE


def library_items() -> Path:
    return config.FILING.items


_KEPT_TO_PLAY = (library_layout.ORIGINALS, library_layout.ENHANCED)


def kept_to_play(items: Path, *, flat: bool = True) -> Iterator[tuple[Path, library_layout.Place]]:
    for stage in _KEPT_TO_PLAY:
        for video in run_reads.videos_in(items / stage, library_videos):
            filed = library_layout.place_filed_at(video)
            if (filed.presentation == library_layout.FLAT) == flat:
                yield video, filed


def source_of(filed: library_layout.Place, genau_source: str) -> str | None:
    is_a_video = filed.item_type == library_layout.VIDEOS
    if filed.made_by_a_model and filed.category == library_layout.EXTERNAL_SITE:
        return filed.subcategory
    if filed.made_by_a_model and filed.category == library_layout.ORIGENERATOR:
        return ORIGENERATOR_SOURCE if is_a_video else genau_source
    if filed.category == library_layout.GENAUMACHER:
        return GENAUMACHER_SOURCE
    return None


def source_enhanced_when_kept(filed: library_layout.Place, genau_source: str) -> str | None:
    if filed.enhanced() is None or filed.item_type == library_layout.IMAGES:
        return None
    return source_of(filed, genau_source)


def upscale_folders() -> tuple[Path, ...]:
    return (library_items() / library_layout.ENHANCED,)


def is_a_flick(item: Path) -> bool:
    filed = library_layout.place_filed_at(item)
    return filed is not None and filed.item_type not in (library_layout.IMAGES, library_layout.VIDEOS)


@dataclass(frozen=True)
class AiVideo:
    video: Path
    source: str
    geometry: str
    upscale: Path

    def played(self) -> Path:
        return self.upscale if self.upscale in made_upscales() else self.video


def made_upscales() -> frozenset[Path]:
    return run_reads.until_files_move("made_upscales", lambda: frozenset(
        upscale for folder in upscale_folders() for upscale in run_reads.videos_in(folder, library_videos)))


def ai_videos() -> Iterator[AiVideo]:
    for video, filed in sorted(kept_to_play(library_items())):
        source = source_of(filed, genau_source())
        if filed.stage != library_layout.ORIGINALS or not filed.made_by_a_model or source is None:
            continue
        yield AiVideo(video, source, filed.geometry, library_layout.enhanced_copy_of(video))


def genau_flicks_dir() -> Path | None:
    genau = config.GENAU_DIR
    return run_reads.once_per_run(f"genau_flicks_dir {genau}", lambda: flicks_folder_in(genau))


def genau_flicks() -> Iterator[Path]:
    yield from (video for video, _filed in kept_to_play(library_items()) if is_a_flick(video))


def flat_videos_no_model_made(items: Path, stage: str) -> list[Path]:
    flat = library_layout.everywhere_filed(items / stage / library_layout.VIDEOS / library_layout.FLAT)
    return [video for folder in flat for video in run_reads.videos_in(folder, library_videos)
            if not library_layout.place_filed_at(video).made_by_a_model]


def non_ai_videos() -> list[Path]:
    return [video for stage in _KEPT_TO_PLAY for video in flat_videos_no_model_made(library_items(), stage)]


def one_version_of_each_flat_video() -> list[Path]:
    enhanced_where_there_is_one = {
        library_layout.funscript_of(video): video for video, filed in kept_to_play(library_items())
        if filed.item_type == library_layout.VIDEOS}
    return list(enhanced_where_there_is_one.values())


@dataclass(frozen=True)
class VrVideo:
    video: Path
    in_library: Path


def vr_videos() -> Iterator[VrVideo]:
    return (VrVideo(video, video) for video, _filed in kept_to_play(library_items(), flat=False))


def where_vr_videos_are_kept() -> Path | None:
    return config.VR_VIDEO_DIR


def vr_videos_kept_in(kept_in: Path | None, library: Path) -> Iterator[VrVideo]:
    if kept_in is None:
        return
    for video in listed_videos(kept_in):
        yield VrVideo(video, library / VR_FOLDER / video.relative_to(kept_in))
