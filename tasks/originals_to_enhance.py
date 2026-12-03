from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from app_support import library_layout
from app_support.library_layout import Place

from util import lanes
from util.media_files import library_videos
from util.versions import upscaled_stem

_ORIGENERATOR = "origenerator"
_FROM_A_SITE = "external_site"
_GENAUMACHER = "genaumacher"


def queued(items: Path, *, genau_source: str) -> Iterator[tuple[Path, str, str]]:
    sent = set(library_videos(Path(items) / library_layout.INBOX))
    for original in sorted(library_videos(Path(items) / library_layout.ORIGINALS)):
        filed = library_layout.place_filed_at(original)
        if filed.enhanced() is None or filed.item_type == library_layout.IMAGES:
            continue
        source = _source_of(filed, genau_source)
        if source is None or (filed.category == _ORIGENERATOR and sent_copy_of(original) not in sent):
            continue
        yield original, source, filed.geometry


def _source_of(filed: Place, genau_source: str) -> str | None:
    is_a_video = filed.item_type == library_layout.VIDEOS
    if filed.made_by_a_model and filed.category == _FROM_A_SITE:
        return filed.subcategory
    if filed.made_by_a_model and filed.category == _ORIGENERATOR:
        return lanes.ORIGENERATOR_SOURCE if is_a_video else genau_source
    if filed.category == _GENAUMACHER:
        return lanes.GENAUMACHER_SOURCE
    return None


def enhanced_of(original: Path) -> Path | None:
    filed = library_layout.filed_again(original, stage=library_layout.ENHANCED)
    return None if filed is None else filed.with_name(f"{upscaled_stem(Path(original).stem)}.mp4")


def sent_copy_of(original: Path) -> Path | None:
    return library_layout.filed_again(original, stage=library_layout.INBOX,
                                      geometry=library_layout.UNSPECIFIED_GEOMETRY)
