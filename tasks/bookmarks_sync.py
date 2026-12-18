from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

from app_support.file_channel import write_whole
from app_support.gallery_rows import FAVORITE, OUTSIDE, source_of
from app_support.kino_folder import is_ai_video

import config
from util import lanes, origenerator_gallery
from util.origenerator_gallery import EVOLVER_UPSCALE, WEB_URL
from util.stage_result import StageResult

log = logging.getLogger(__name__)

_PROFILE_INFO_KEY = "profile"
_PROFILE_CACHE_KEY = "info_cache"
_BOOKMARKS_BAR_KEY = "bookmark_bar"
_FOLDER_FORMER_NAME = "Fun Time Favs"


@dataclass
class BookmarksSyncResult(StageResult):
    added: int = 0
    removed: int = 0
    already: int = 0
    untaught: int = 0
    no_url: int = 0
    bad_url: int = 0
    profile_missing: bool = False
    write_error: str = ""
    gallery_unread: bool = False

    @property
    def ok(self) -> bool:
        return not (self.profile_missing or self.write_error or self.gallery_unread)


@dataclass(frozen=True)
class Favorite:
    video: Path
    page: str


@dataclass(frozen=True)
class _Favorites:
    urls: list[str] = field(default_factory=list)
    untaught: int = 0
    no_url: int = 0
    bad_url: int = 0


def run(
    *,
    chrome_user_data_dir: Path | None = None,
    chrome_profile_name: str | None = None,
    bookmarks_folder_name: str | None = None,
) -> BookmarksSyncResult:
    chrome_user_data_dir = (
        config.CHROME_USER_DATA_DIR if chrome_user_data_dir is None else chrome_user_data_dir
    )
    chrome_profile_name = (
        config.CHROME_PROFILE_NAME if chrome_profile_name is None else chrome_profile_name
    )
    bookmarks_folder_name = (
        config.CHROME_BOOKMARKS_FOLDER_NAME
        if bookmarks_folder_name is None
        else bookmarks_folder_name
    )

    result = BookmarksSyncResult()
    log.info("=== Stage: bookmarks -> Chrome profile %s ===", chrome_profile_name)
    log.info("CHROME USER DATA: %s", chrome_user_data_dir)

    if not lanes.kino_upscales_dir().is_dir():
        log.info("Kino's folder cannot be reached. Skipping bookmarks sync.")
        return result
    site_favorites = _favorite_site_videos()
    if site_favorites is None:
        result.gallery_unread = True
        return result
    favorites = _pages_of(site_favorites, config.SITE_PAGE_BASES)
    result.untaught = favorites.untaught
    result.no_url = favorites.no_url
    result.bad_url = favorites.bad_url

    profile_dir = _find_profile_dir(chrome_user_data_dir, chrome_profile_name)
    if profile_dir is None:
        result.profile_missing = True
        log.error(
            "Chrome profile named %r was not found under %s.",
            chrome_profile_name,
            chrome_user_data_dir,
        )
        return result

    bookmarks_path = profile_dir / "Bookmarks"
    try:
        data = _load_bookmarks(bookmarks_path)
        result.added, result.removed, result.already = _upsert_folder(
            data, favorites.urls, bookmarks_folder_name)
        _atomic_write_json(bookmarks_path, data)
    except OSError as exc:
        result.write_error = str(exc)
        log.exception("Failed to write Chrome bookmarks file: %s", bookmarks_path)
        return result
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        result.write_error = str(exc)
        log.exception("Chrome bookmarks file is invalid: %s", bookmarks_path)
        return result

    log.info(
        "Bookmarks sync done. Added: %d, Removed: %d, Already there: %d, Untaught site: %d, "
        "No page: %d, Bad URL: %d, Target: %s",
        result.added,
        result.removed,
        result.already,
        result.untaught,
        result.no_url,
        result.bad_url,
        bookmarks_path,
    )
    return result


def _favorite_site_videos() -> list[Favorite] | None:
    try:
        rows = origenerator_gallery.rows(("prompt_id", "output_files"),
                                         optional=(EVOLVER_UPSCALE, FAVORITE, WEB_URL, "source"))
    except FileNotFoundError:
        return []
    except sqlite3.Error:
        log.warning("Could not read Origenerator's gallery; the bookmarks are left as they were.",
                    exc_info=True)
        return None
    return [Favorite(video=video, page=row.get(WEB_URL) or "")
            for row in rows if row.get(FAVORITE) and source_of(row) == OUTSIDE
            for video in _ai_videos_of(row)]


def _ai_videos_of(row: dict) -> list[Path]:
    return [place for place in origenerator_gallery.places_of(row)
            if is_ai_video(place) and place.is_file()]


def _pages_of(favorites: Iterable[Favorite], site_page_bases: Mapping[str, str]) -> _Favorites:
    urls: list[str] = []
    untaught = no_url = bad_url = 0
    for favorite in favorites:
        if not favorite.page and favorite.video.parent.name in site_page_bases:
            no_url += 1
            continue
        if not favorite.page:
            untaught += 1
            continue
        parsed = urlparse(favorite.page)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            bad_url += 1
            log.warning("Skipping a favorite whose page is no web address: %s", favorite.video)
            continue
        urls.append(favorite.page)
    return _Favorites(urls=list(dict.fromkeys(urls)), untaught=untaught, no_url=no_url, bad_url=bad_url)


def _find_profile_dir(user_data_dir: Path, profile_name: str) -> Path | None:
    local_state_path = user_data_dir / "Local State"
    if not local_state_path.is_file():
        return None

    with local_state_path.open("r", encoding="utf-8") as fh:
        local_state = json.load(fh)

    info_cache = (
        local_state.get(_PROFILE_INFO_KEY, {})
        .get(_PROFILE_CACHE_KEY, {})
    )
    if not isinstance(info_cache, dict):
        return None

    for directory_name, entry in info_cache.items():
        if isinstance(entry, dict) and entry.get("name") == profile_name:
            return user_data_dir / directory_name
    return None


def _load_bookmarks(bookmarks_path: Path) -> dict:
    if not bookmarks_path.is_file():
        return {
            "checksum": "",
            "roots": {
                _BOOKMARKS_BAR_KEY: _new_root_folder("1", "Bookmarks bar"),
                "other": _new_root_folder("2", "Other bookmarks"),
                "synced": _new_root_folder("3", "Mobile bookmarks"),
            },
            "version": 1,
        }

    with bookmarks_path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _new_root_folder(folder_id: str, name: str) -> dict:
    now = _chrome_timestamp()
    return {
        "children": [],
        "date_added": now,
        "date_last_used": "0",
        "date_modified": now,
        "guid": str(uuid.uuid4()),
        "id": folder_id,
        "name": name,
        "type": "folder",
    }


def _upsert_folder(data: dict, urls: list[str], folder_name: str) -> tuple[int, int, int]:
    roots = data["roots"]
    bookmark_bar = roots[_BOOKMARKS_BAR_KEY]
    children = bookmark_bar.setdefault("children", [])

    names = (folder_name, _FOLDER_FORMER_NAME)
    matching = sorted(
        (child for child in children if child.get("type") == "folder" and child.get("name") in names),
        key=lambda child: names.index(child["name"]),
    )
    folder = matching[0] if matching else None
    for extra in matching[1:]:
        children.remove(extra)

    next_id = _next_bookmark_id(data)
    now = _chrome_timestamp()
    if folder is None:
        folder = {
            "children": [],
            "date_added": now,
            "date_last_used": "0",
            "date_modified": now,
            "guid": str(uuid.uuid4()),
            "id": str(next_id),
            "name": folder_name,
            "type": "folder",
        }
        children.append(folder)
        next_id += 1
    else:
        folder["name"] = folder_name
        folder["date_modified"] = now

    wanted = set(urls)
    had = [child.get("url") for child in folder.get("children", []) if child.get("type") == "url"]
    kept = [url for url in had if url in wanted]
    folder["children"] = []
    for url in dict.fromkeys([*kept, *urls]):
        folder["children"].append(
            {
                "date_added": now,
                "date_last_used": "0",
                "guid": str(uuid.uuid4()),
                "id": str(next_id),
                "name": _bookmark_name(url),
                "type": "url",
                "url": url,
            }
        )
        next_id += 1

    bookmark_bar["date_modified"] = now
    return len(wanted - set(kept)), len(set(had) - wanted), len(set(kept))


def _next_bookmark_id(data: dict) -> int:
    highest = 0

    def visit(node: object) -> None:
        nonlocal highest
        if isinstance(node, dict):
            raw_id = node.get("id")
            if isinstance(raw_id, str) and raw_id.isdigit():
                highest = max(highest, int(raw_id))
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    visit(data)
    return highest + 1


def _bookmark_name(url: str) -> str:
    parsed = urlparse(url)
    tail = parsed.path.rstrip("/").split("/")[-1]
    if tail:
        return f"{parsed.netloc} - {tail}"
    return url


def _chrome_timestamp() -> str:
    epoch = datetime(1601, 1, 1, tzinfo=UTC)
    now = datetime.now(tz=UTC)
    return str(int((now - epoch).total_seconds() * 1_000_000))


def _atomic_write_json(path: Path, data: dict) -> None:
    # Chrome writes this file with indent=3 and bare "\n" line endings, and reads it back that way.
    write_whole(path, json.dumps(data, indent=3) + "\n", newline="\n")
