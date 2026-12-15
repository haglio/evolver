from __future__ import annotations

import logging

from app_support.mirrored_tree import records_under

from util import nonai_library, sidecar, trash_folders

log = logging.getLogger(__name__)


def prune() -> int:
    pruned = 0
    kept = {sidecar.sidecar_path(video)
            for videos in nonai_library.videos_by_bucket().values() for video in videos}
    awaiting_review = trash_folders.stems_in_trash()
    for bucket in nonai_library.buckets():
        bucket_metadata = sidecar.sidecar_folder(bucket)
        if bucket_metadata is None or not bucket_metadata.is_dir():
            continue
        for json_path in records_under(bucket_metadata):
            if json_path not in kept and json_path.stem not in awaiting_review:
                try:
                    json_path.unlink()
                    pruned += 1
                except OSError:
                    log.exception("Could not prune stale non-AI sidecar: %s", json_path)
    return pruned
