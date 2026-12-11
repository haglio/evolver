from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

from app_support.video_names import is_processed_stem

from tasks import pcloud_place
from tasks.nonai_queue import enhanced_copies_of, listed_videos, queue_key
from tasks.pcloud_place import Upload
from util import nonai_library, provenance, sidecar
from util.media_files import reachable
from util.nonai_retire import hand_over, has_somewhere_to_go, retire_original

log = logging.getLogger(__name__)


def file_away_originals_left_beside_their_enhanced_copies(
        by_bucket: dict[Path, list[Path]], *, pin_list: Path, in_hand: str, archive: Path | None) -> None:
    if archive is not None and not reachable(archive):
        return
    for original, copies in _left_beside_their_enhanced_copies(by_bucket, pin_list=pin_list):
        if queue_key(original) == in_hand or not has_somewhere_to_go(original, archive_root=archive):
            continue
        if any(pcloud_place.upload_of(copy) is Upload.UNFINISHED for copy in copies):
            continue
        log.info("%s was left beside its enhanced video, so it is filed away now.", original)
        for copy in copies:
            if not _its_encode_handed_it_over(copy):
                hand_over(original, copy)
        retire_original(original, archive_root=archive)


def _its_encode_handed_it_over(copy: Path) -> bool:
    return provenance.UPSCALE_NON_AI in provenance.stamps_of(sidecar.read(sidecar.sidecar_path(copy)))


def _left_beside_their_enhanced_copies(by_bucket: dict[Path, list[Path]], *, pin_list: Path,
                                       ) -> Iterator[tuple[Path, list[Path]]]:
    pinned = set(listed_videos(pin_list))
    library = nonai_library.filed()
    for bucket, videos in by_bucket.items():
        copies = enhanced_copies_of(videos)
        claimed: dict[tuple[Path, str], list[tuple[Path, list[Path]]]] = {}
        for _triage_digit, video in library.waiting(bucket, videos):
            folder = library.folder_for_the_enhanced_version_of(video, bucket)
            its_own = [copy for copy in copies.get(video.stem, ()) if copy.parent == folder]
            if its_own and not is_processed_stem(video.stem):
                claimed.setdefault((folder, video.stem), []).append((video, its_own))
        for claims in claimed.values():
            if len(claims) == 1 and queue_key(claims[0][0]) not in pinned:
                yield claims[0]
