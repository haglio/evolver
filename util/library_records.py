from __future__ import annotations

from app_support import video_ids, watch_weights
from app_support.recorded_geometry import RECORDED_GEOMETRY
from app_support.video_kind import TYPES
from shared_ui.geometry import GEOMETRIES

from util import video_kind, watch
from util.sidecar import WRONG_ACTION_FIELD

VIDEO_BLOCK = video_kind.BLOCK

VIDEO_TYPE_FIELD = video_kind.FIELD
VIDEO_DURATION_FIELD = video_kind.DURATION_FIELD
VIDEO_GEOMETRY_FIELD = RECORDED_GEOMETRY
VIDEO_ACTION_FIELD = "action"
VIDEO_WRONG_ACTION_FIELD = WRONG_ACTION_FIELD
VIDEO_FIELDS_FUN_TIME_WRITES = (VIDEO_WRONG_ACTION_FIELD,)

VIDEO_KINDS = TYPES


CLIP_BLOCK = "clip"
CLIP_PERFORMER_FIELD = "performer"
CLIP_SOURCE_FIELD = "source"
CLIP_FIELDS_WRITTEN_WHEN_A_CLIP_IS_CUT = (CLIP_PERFORMER_FIELD, CLIP_SOURCE_FIELD)

WATCH_BLOCK = watch.BLOCK
WATCH_COUNT_FIELDS = watch_weights.COUNT_FIELDS
WATCH_WEIGHT_FIELD = watch.WEIGHT_FIELD

ID_KEY = video_ids.ID_KEY


def promised_to_fun_time() -> dict:
    return {
        "blocks": {
            VIDEO_BLOCK: {
                "fields": [
                    VIDEO_TYPE_FIELD,
                    VIDEO_DURATION_FIELD,
                    VIDEO_GEOMETRY_FIELD,
                    VIDEO_ACTION_FIELD,
                    VIDEO_WRONG_ACTION_FIELD,
                ],
                "written_by_the_reader": list(VIDEO_FIELDS_FUN_TIME_WRITES),
            },
            CLIP_BLOCK: {"fields": list(CLIP_FIELDS_WRITTEN_WHEN_A_CLIP_IS_CUT)},
            WATCH_BLOCK: {
                "fields": [*WATCH_COUNT_FIELDS, WATCH_WEIGHT_FIELD],
            },
        },
        "top_level_keys": [ID_KEY],
        "top_level_written_by_the_reader": [ID_KEY],
        "video_kinds": list(VIDEO_KINDS),
        "video_geometries": list(GEOMETRIES),
    }
