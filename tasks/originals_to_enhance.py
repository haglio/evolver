from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from app_support import library_layout

from util import lanes
from util.media_files import library_videos


def queued(items: Path, *, genau_source: str) -> Iterator[tuple[Path, str, str]]:
    sent = set(library_videos(Path(items) / library_layout.INBOX))
    for original in sorted(library_videos(Path(items) / library_layout.ORIGINALS)):
        filed = library_layout.place_filed_at(original)
        if filed.enhanced() is None or filed.item_type == library_layout.IMAGES:
            continue
        source = lanes.source_of(filed, genau_source)
        if source is None or (filed.category == lanes.ORIGENERATOR_SOURCE and sent_copy_of(original) not in sent):
            continue
        yield original, source, filed.geometry


def sent_copy_of(original: Path) -> Path | None:
    return library_layout.filed_again(original, stage=library_layout.INBOX,
                                      geometry=library_layout.UNSPECIFIED_GEOMETRY)
