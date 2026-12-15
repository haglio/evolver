from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from app_support import gallery_rows
from app_support.gallery_rows import (
    VideoRows,
    file_entries,
    is_video_name,
    output_names,
    place_of_its_own,
)
from app_support.video_names import generation_stem

import config

PUBLISHED = "origenerator_gallery_contract.json"
WORKFLOW_PREFIXES = "outside_workflow_prefixes"
GENERATED_FPS_BY_WORKFLOW = "generated_fps_by_workflow"
ITEM_TYPE_BY_WORKFLOW = "item_type_by_workflow"
FLICK = "flick"


def published(checkout: Path) -> dict:
    try:
        document = json.loads((checkout / PUBLISHED).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return document if isinstance(document, dict) else {}


def generated_fps(checkout: Path, video: Path | None = None) -> Fraction | None:
    document = published(checkout)
    by_workflow = document.get(GENERATED_FPS_BY_WORKFLOW)
    workflow = _workflow_of(video) if video is not None else ""
    if isinstance(by_workflow, dict) and workflow in by_workflow:
        return _rate(by_workflow[workflow])
    return _rate(document.get("generated_fps"))


def _rate(published_rate) -> Fraction | None:
    try:
        rate = Fraction(str(published_rate))
    except (ValueError, TypeError):
        return None
    return rate if rate > 0 else None


def flick_workflows(checkout: Path) -> frozenset[str]:
    by_workflow = published(checkout).get(ITEM_TYPE_BY_WORKFLOW)
    if not isinstance(by_workflow, dict):
        return frozenset()
    return frozenset(workflow for workflow, item_type in by_workflow.items() if item_type == FLICK)


@dataclass(frozen=True)
class WorkflowPrefixes:
    made_from_words: str
    made_from_an_image: str


def workflow_prefixes(checkout: Path) -> WorkflowPrefixes | None:
    try:
        named = published(checkout)[WORKFLOW_PREFIXES]
        prefixes = WorkflowPrefixes(str(named["text_to_video"]), str(named["image_to_video"]))
    except (KeyError, TypeError):
        return None
    return prefixes if prefixes.made_from_words and prefixes.made_from_an_image else None


def rows(columns: Iterable[str], *, optional: Iterable[str] = (), db_path=None) -> list[dict]:
    return gallery_rows.rows(columns, optional=optional,
                             db_path=config.ORIGENERATOR_DB_PATH if db_path is None else db_path)


REMADE_AT = "remade_at"
EVOLVER_UPSCALE = "evolver_upscale"
UPSCALE_PROVENANCE = "upscale_provenance"
LIBRARY_ID = "library_id"
WEB_URL = "web_url"


def origenerators_checkout() -> Path:
    return config.ORIGENERATOR_PROJECT_DIR


def made_from_words_alone(video: Path) -> bool | None:
    prefixes = workflow_prefixes(origenerators_checkout())
    if prefixes is None:
        return None
    workflow = _workflow_of(video)
    if workflow is None:
        return None
    if workflow.startswith(prefixes.made_from_words):
        return True
    return False if workflow.startswith(prefixes.made_from_an_image) else None


def _workflow_of(video: Path) -> str | None:
    try:
        made = rows(("prompt_id", "output_files", "workflow_name"), optional=(EVOLVER_UPSCALE,))
    except (FileNotFoundError, sqlite3.Error):
        return None
    found = VideoRows(made)(video)
    return next((row.get("workflow_name") or "" for row in made
                 if found is not None and row["prompt_id"] == found), "")


def stems_made_again() -> set[str]:
    try:
        made = rows(("output_files",), optional=(REMADE_AT,))
    except FileNotFoundError:
        return set()
    return {generation_stem(stem) for stem in video_stems(made, lambda row: row.get(REMADE_AT))}


def video_stems(made: Iterable[dict], where: Callable[[dict], object]) -> set[str]:
    return {Path(name).stem for row in made if where(row)
            for name in output_names(row) if is_video_name(name)}


def the_one_version_in(folder: Path, name: str) -> Path | None:
    made_from = generation_stem(Path(name).stem)
    versions = [video for video in folder.iterdir()
                if video.is_file() and is_video_name(video.name)
                and generation_stem(video.stem) == made_from] if folder.is_dir() else []
    return versions[0] if len(versions) == 1 else None


def places_of(row: dict) -> list[Path]:
    kept = (*map(place_of_its_own, file_entries(row)), row.get(EVOLVER_UPSCALE))
    return list(dict.fromkeys(Path(place) for place in kept if place))


CUT_FROM = "trimmed_from"
SECONDS_INTO_FULL_VIDEO = "seconds_into_full_video"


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
        full = kept_at.get(row.get(CUT_FROM) or "")
        seconds_in = _params_of(row).get(SECONDS_INTO_FULL_VIDEO)
        if full and isinstance(seconds_in, (int, float)):
            links.update(dict.fromkeys(places_of(row), CutFrom(full[0], float(seconds_in))))
    return links


TITLE = "title"


def titles() -> dict[Path, str]:
    try:
        made = rows(("output_files", "params_json"))
    except (FileNotFoundError, sqlite3.Error):
        return {}
    return {place: title for row in made if (title := _params_of(row).get(TITLE))
            for place in places_of(row)}


def _params_of(row: dict) -> dict:
    try:
        params = json.loads(row.get("params_json") or "{}")
    except (TypeError, ValueError):
        return {}
    return params if isinstance(params, dict) else {}
