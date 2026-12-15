from __future__ import annotations

import json
import sys
from itertools import batched, islice
from pathlib import Path

from app_support.json_store import locked_update, read_json_or_empty

from move_library import (
    CARRY_OUT,
    apps_that_use_the_library_running,
    in_the_batches_asked_for,
    with_the_apps_closed,
)
from tasks import pcloud_stuck
from util import sidecar

_BEFORE, _NOW = "orientation", "geometry"


def with_its_geometry_renamed(record: dict) -> dict | None:
    video = record.get("video")
    if not isinstance(video, dict) or _BEFORE not in video:
        return None
    geometry = video.get(_NOW, video[_BEFORE])
    renamed = {_NOW if key == _BEFORE else key: value for key, value in video.items()}
    return {**record, "video": {**renamed, _NOW: geometry}}


def records_to_rename() -> list[Path]:
    return [record for record in sorted(sidecar.records_root().rglob("*.json"))
            if with_its_geometry_renamed(read_json_or_empty(record)) is not None]


def main(argv: list[str] | None = None, *, out=None, pcloud=None,
         apps_running=apps_that_use_the_library_running) -> int:
    asked = sys.argv[1:] if argv is None else argv
    failed, told = False, {}
    if asked[:1] == [CARRY_OUT]:
        failed, told = in_the_batches_asked_for(asked[1:], lambda files, stop_after: with_the_apps_closed(
            lambda: (False, {"renamed": _renamed(files, stop_after, pcloud or pcloud_stuck.Pcloud())}), apps_running))
    if not failed:
        told["records to rename"] = len(records_to_rename())
    print(json.dumps(told), file=out or sys.stdout)
    return 1 if failed else 0


def _renamed(files: int, stop_after: int | None, pcloud) -> int:
    renamed = 0
    for batch in islice(batched(records_to_rename(), files, strict=False), stop_after):
        for record in batch:
            locked_update(record, with_its_geometry_renamed)
        renamed += len(batch)
        pcloud.wait_until_caught_up()
    return renamed


if __name__ == "__main__":
    sys.exit(main())
