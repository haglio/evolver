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
        source = lanes.source_enhanced_when_kept(filed, genau_source)
        if source is not None and lanes.is_still_owed(filed, original, sent.__contains__):
            yield original, source, filed.geometry
