from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from app_support import kino_folder, library_layout
from app_support.flick_folder import (
    ai_flicks_in,
    flicks_folder_in,
    non_ai_flicks_in,
    trash_folder_beside,
)
from app_support.video_names import is_processed_stem

import config
from util import geometries, origenerator_gallery, run_reads
from util.media_files import library_videos, listed_videos
from util.versions import upscaled_stem

ORIGENERATOR_SOURCE = "origenerator"

GENAUMACHER_SOURCE = "genaumacher"

VR_FOLDER = "VR"


@dataclass(frozen=True)
class SentLane:
    key: str
    source: str
    sent_column: str
    unsent_column: str
    upscales: tuple[Path, ...]
    trash: Path

    @property
    def stamps(self) -> tuple[str, str]:
        return self.sent_column, self.unsent_column

    @property
    def genau(self) -> bool:
        return is_genau_lane(self.source)

    def still_sent(self, row: dict) -> bool:
        return bool(row.get(self.sent_column)) and not row.get(self.unsent_column)


def sent_lanes() -> tuple[SentLane, ...]:
    kino, genau = upscale_lanes()
    return (
        SentLane("evolver", ORIGENERATOR_SOURCE, "evolver_exported_at", "evolver_unsent_at",
                 upscales=tuple(kino.upscales / geometry / ORIGENERATOR_SOURCE
                                for geometry in geometries.SORTED),
                 trash=kino.trash),
        SentLane("genau", genau_source(), "genau_exported_at", "genau_unsent_at",
                 upscales=() if genau.upscales is None else (genau.upscales,),
                 trash=genau.trash),
    )


GALLERY_COLUMNS = ("output_files",)


def gallery_rows_with_their_stamps() -> list[dict]:
    return origenerator_gallery.rows(
        GALLERY_COLUMNS, optional=tuple(column for lane in sent_lanes() for column in lane.stamps))


@dataclass(frozen=True)
class UpscaleLane:
    genau: bool
    upscales: Path | None
    trash: Path

    def is_for(self, source: str) -> bool:
        return is_genau_lane(source) == self.genau


def _kino() -> Path:
    return config.KINO_DIR


def kino_lane() -> UpscaleLane:
    return UpscaleLane(False, kino_folder.upscales_in(_kino()), kino_folder.trash_folder_in(_kino()))


def genau_lane() -> UpscaleLane:
    return UpscaleLane(True, genau_delivery_dir(), genau_trash_dir())


def genau_trash_dir() -> Path:
    return config.GENAU_TRASH_DIR


def upscale_lanes() -> tuple[UpscaleLane, UpscaleLane]:
    return kino_lane(), genau_lane()


def kino_upscales_dir() -> Path:
    items = reorganized_items()
    if items is not None:
        return items / library_layout.ENHANCED / library_layout.VIDEOS
    return kino_lane().upscales


def genau_source() -> str:
    return config.GENAU_SOURCE


def is_genau_lane(source: str) -> bool:
    return source == genau_source()


def upscale_of(source: str, geometry: str, sorted_stem: str) -> Path | None:
    if not is_genau_lane(source) and source != GENAUMACHER_SOURCE:
        return kino_folder.upscale_in(_kino(), geometry, source, sorted_stem)
    genau = genau_delivery_dir() if is_genau_lane(source) else genaumacher_flicks_dir()
    return None if genau is None else genau / f"{upscaled_stem(sorted_stem)}.mp4"


def in_trash(upscale: Path) -> Path:
    flicks = genau_flicks_dir()
    if flicks is not None and upscale.is_relative_to(flicks):
        return trash_folder_beside(flicks) / upscale.relative_to(flicks)
    return kino_lane().trash / upscale.name


def reorganized_items() -> Path | None:
    return config.FILING.reorganized_items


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


def reaches_the_inbox_only_as_a_sent_copy(filed: library_layout.Place) -> bool:
    return filed.category == library_layout.ORIGENERATOR


def is_still_owed(filed: library_layout.Place, original: Path,
                  is_in_the_inbox: Callable[[Path], bool] = Path.is_file) -> bool:
    return not reaches_the_inbox_only_as_a_sent_copy(filed) or is_in_the_inbox(library_layout.sent_copy_of(original))


def enhanced_of(original: Path) -> Path | None:
    filed = library_layout.filed_again(original, stage=library_layout.ENHANCED)
    return None if filed is None else filed.with_name(f"{upscaled_stem(Path(original).stem)}.mp4")


def _ai_videos_of_a_reorganized_library(items: Path) -> Iterator[AiVideo]:
    for video, filed in sorted(kept_to_play(items)):
        source = source_of(filed, genau_source())
        if filed.stage != library_layout.ORIGINALS or not filed.made_by_a_model or source is None:
            continue
        enhanced = enhanced_of(video)
        if filed.category == library_layout.EXTERNAL_SITE or enhanced.is_file():
            yield AiVideo(video, source, filed.geometry, enhanced)


def upscale_folders() -> tuple[Path, ...]:
    items = reorganized_items()
    if items is not None:
        return (items / library_layout.ENHANCED,)
    return tuple(lane.upscales for lane in upscale_lanes() if lane.upscales is not None)


def filed_in_kino(library_relative: Path) -> tuple[str, str] | None:
    try:
        kino = kino_upscales_dir().relative_to(config.VIDEO_LIBRARY_DIR).parts
    except ValueError:
        return None
    match library_relative.parts[:len(kino)] == kino and library_relative.parts[len(kino):]:
        case (geometry, source, _, *_):
            return geometry, source
    return None


def genau_sound_of(flick: Path) -> Path:
    return library_layout.sound_of(flick) or config.GENAU_AUDIO_DIR / f"{flick.stem}.mp3"


def is_a_flick_of_the_reorganized_library(item: Path) -> bool:
    filed = library_layout.place_filed_at(item)
    return filed is not None and filed.item_type not in (library_layout.IMAGES, library_layout.VIDEOS)


def genau_sent_lane() -> SentLane:
    return next(lane for lane in sent_lanes() if lane.genau)


def sent_by_origenerator(source: str) -> bool:
    return source in {lane.source for lane in sent_lanes()}


@dataclass(frozen=True)
class AiVideo:
    video: Path
    source: str
    geometry: str
    upscale: Path


def ai_videos() -> Iterator[AiVideo]:
    items = reorganized_items()
    if items is not None:
        yield from _ai_videos_of_a_reorganized_library(items)
        return
    sorted_dir = config.SORTED_DIR
    if not sorted_dir.is_dir():
        return
    for source_dir in sorted(p for p in sorted_dir.iterdir() if p.is_dir()):
        for geometry_dir in sorted(p for p in source_dir.iterdir() if p.is_dir()):
            for video in sorted(library_videos(geometry_dir)):
                upscale = upscale_of(source_dir.name, geometry_dir.name, video.stem)
                if upscale is not None:
                    yield AiVideo(video, source_dir.name, geometry_dir.name, upscale)


def upscale_filed_for(video: Path) -> Path | None:
    try:
        source, geometry, *inside = video.relative_to(config.SORTED_DIR).parts
    except ValueError:
        return None
    return upscale_of(source, geometry, video.stem) if inside else None


def genau_flicks_dir() -> Path | None:
    genau = config.GENAU_DIR
    return run_reads.once_per_run(f"genau_flicks_dir {genau}", lambda: flicks_folder_in(genau))


def genau_delivery_dir() -> Path | None:
    flicks = genau_flicks_dir()
    return None if flicks is None else ai_flicks_in(flicks)


def genaumacher_flicks_dir() -> Path | None:
    flicks = genau_flicks_dir()
    return None if flicks is None else non_ai_flicks_in(flicks)


@dataclass(frozen=True)
class UnupscaledFlick:
    video: Path
    source: str


def flicks_never_upscaled() -> Iterator[UnupscaledFlick]:
    for folder, source in ((genau_delivery_dir(), genau_source()),
                           (genaumacher_flicks_dir(), GENAUMACHER_SOURCE)):
        if folder is None or not folder.is_dir():
            continue
        for video in sorted(library_videos(folder)):
            if not is_processed_stem(video.stem):
                yield UnupscaledFlick(video, source)


def genau_flicks() -> Iterator[Path]:
    items = reorganized_items()
    if items is not None:
        yield from (video for video, _filed in kept_to_play(items) if is_a_flick_of_the_reorganized_library(video))
        return
    flicks = genau_flicks_dir()
    if flicks is None:
        return
    yield from run_reads.videos_in(flicks, library_videos)


def delete_the_record_of(copy: Path) -> None:
    record, _funscript_every_version_shares, _sound_every_version_shares = library_layout.kept_for(copy)
    record.unlink(missing_ok=True)


def flat_videos_no_model_made(items: Path, stage: str) -> list[Path]:
    flat = library_layout.everywhere_filed(items / stage / library_layout.VIDEOS / library_layout.FLAT)
    return [video for folder in flat for video in run_reads.videos_in(folder, library_videos)
            if not library_layout.place_filed_at(video).made_by_a_model]


def non_ai_videos() -> list[Path]:
    items = reorganized_items()
    if items is not None:
        return [video for stage in _KEPT_TO_PLAY for video in flat_videos_no_model_made(items, stage)]
    non_ai = config.NON_AI_DIR
    if not non_ai.is_dir():
        return []
    return run_reads.videos_in(non_ai, library_videos)


def one_version_of_each_flat_video_of_a_reorganized_library() -> list[Path] | None:
    items = reorganized_items()
    if items is None:
        return None
    enhanced_where_there_is_one = {
        library_layout.funscript_of(video): video for video, filed in kept_to_play(items)
        if filed.item_type == library_layout.VIDEOS}
    return list(enhanced_where_there_is_one.values())


@dataclass(frozen=True)
class VrVideo:
    video: Path
    in_library: Path


def vr_videos() -> Iterator[VrVideo]:
    items = reorganized_items()
    if items is not None:
        return (VrVideo(video, video) for video, _filed in kept_to_play(items, flat=False))
    return vr_videos_kept_in(where_vr_videos_are_kept(), config.VIDEO_LIBRARY_DIR)


def where_vr_videos_are_kept() -> Path | None:
    return config.VR_VIDEO_DIR


def vr_videos_kept_in(kept_in: Path | None, library: Path) -> Iterator[VrVideo]:
    if kept_in is None:
        return
    for video in listed_videos(kept_in):
        yield VrVideo(video, library / VR_FOLDER / video.relative_to(kept_in))
