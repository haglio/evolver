from __future__ import annotations

from collections.abc import Collection, Iterator
from pathlib import Path

from app_support import library_layout

from util import lanes, origenerator_gallery
from util.media_files import library_videos


def queued(items: Path, *, genau_source: str,
           still_sent: Collection[str] = frozenset()) -> Iterator[tuple[Path, str, str]]:
    sent = set(library_videos(Path(items) / library_layout.INBOX))
    for original in sorted(library_videos(Path(items) / library_layout.ORIGINALS)):
        filed = library_layout.place_filed_at(original)
        source = lanes.source_enhanced_when_kept(filed, genau_source)
        if source is not None and (original.stem in still_sent
                                   or lanes.is_still_owed(filed, original, sent.__contains__)):
            yield original, source, filed.geometry


def still_sent() -> set[str]:
    try:
        rows = lanes.gallery_rows_with_their_stamps()
    except FileNotFoundError:
        return set()
    sent_lanes = lanes.sent_lanes()
    return origenerator_gallery.video_stems(
        rows, lambda row: any(lane.still_sent(row) for lane in sent_lanes))
