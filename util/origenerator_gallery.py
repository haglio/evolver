from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from app_support import gallery_rows
from app_support.gallery_records import (
    CUT_FROM,
    full_video_item_of,
    seconds_into_full_video,
    title_of,
)
from app_support.gallery_rows import (
    file_entries,
    place_of_its_own,
)
from app_support.item_keys import ItemKeys

import config

ITEM_TYPE_BY_WORKFLOW = "item_type_by_workflow"
FLICK = "flick"


def published(checkout: Path) -> dict:
    return gallery_rows.published_by(checkout)


def flick_workflows(checkout: Path) -> frozenset[str]:
    by_workflow = published(checkout).get(ITEM_TYPE_BY_WORKFLOW)
    if not isinstance(by_workflow, dict):
        return frozenset()
    return frozenset(workflow for workflow, item_type in by_workflow.items() if item_type == FLICK)


def rows(columns: Iterable[str], *, optional: Iterable[str] = (), db_path=None) -> list[dict]:
    return gallery_rows.rows(columns, optional=optional, db_path=_database() if db_path is None else db_path)


def item_keys() -> ItemKeys:
    return ItemKeys(_database(), behind=lambda job: job())


def _database() -> Path:
    return config.ORIGENERATOR_DB_PATH


EVOLVER_UPSCALE = "evolver_upscale"
WEB_URL = "web_url"


def origenerators_checkout() -> Path:
    return config.ORIGENERATOR_PROJECT_DIR


def places_of(row: dict) -> list[Path]:
    kept = (*map(place_of_its_own, file_entries(row)), row.get(EVOLVER_UPSCALE))
    return list(dict.fromkeys(Path(place) for place in kept if place))


@dataclass(frozen=True)
class CutFrom:
    full_video: Path
    seconds_in: float


def full_videos_cut_from() -> dict[Path, CutFrom]:
    try:
        made = rows(("prompt_id", "output_files", "params_json"), optional=(CUT_FROM,))
    except (FileNotFoundError, sqlite3.Error):
        return {}
    kept_at = {row["prompt_id"]: places_of(row) for row in made}
    links: dict[Path, CutFrom] = {}
    for row in made:
        full = kept_at.get(full_video_item_of(row))
        seconds_in = seconds_into_full_video(row)
        if full and seconds_in is not None:
            links.update(dict.fromkeys(places_of(row), CutFrom(full[0], seconds_in)))
    return links


def titles() -> dict[Path, str]:
    try:
        made = rows(("output_files", "params_json"))
    except (FileNotFoundError, sqlite3.Error):
        return {}
    return {place: title for row in made if (title := title_of(row))
            for place in places_of(row)}
