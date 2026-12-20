from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from app_support import library_layout
from app_support.trash_names import name_before_trash
from app_support.video_names import is_processed_stem

import config
from util import lanes
from util.alert import report_check
from util.media_files import library_videos
from util.stage_result import StageResult
from util.versions import upscaled_stem

log = logging.getLogger(__name__)

_LISTED = 10


@dataclass
class CorrespondenceResult(StageResult):
    sorted_count: int
    upscale_count: int
    sorted_flicks: int = 0
    upscale_flicks: int = 0
    orphan_upscales: list[str] = field(default_factory=list)
    duplicates: dict[str, list[str]] = field(default_factory=dict)
    duplicate_flicks: dict[str, list[str]] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not (self.orphan_upscales or self.duplicates or self.duplicate_flicks)


def upscale_name(sorted_file: Path) -> str:
    return f"{upscaled_stem(sorted_file.stem)}{sorted_file.suffix}"


@dataclass(frozen=True)
class _Lane:
    sorted_copies: list[Path]
    upscales: list[Path]
    genau: bool


@dataclass
class _Found:
    sorted_count: int = 0
    upscale_count: int = 0
    duplicates: dict[str, list[str]] = field(default_factory=dict)


def _lanes(sorted_by_source: dict[Path, str]) -> list[_Lane]:
    return [_Lane([copy for copy, source in sorted_by_source.items() if lane.is_for(source)],
                  [] if lane.upscales is None
                  else [*library_videos(lane.upscales), *library_videos(lane.trash)],
                  genau=lane.genau)
            for lane in lanes.upscale_lanes()]


def _shown(path: Path) -> str:
    try:
        return str(path.relative_to(config.LIBRARY_ROOT))
    except ValueError:
        return str(path)


def _in_a_reorganized_library(items: Path) -> CorrespondenceResult:
    originals = [video for video in sorted(library_videos(items / library_layout.ORIGINALS))
                 if _is_enhanced_when_kept(library_layout.place_filed_at(video))]
    enhanced_when_kept = {library_layout.enhanced_copy_of(video) for video in originals}
    found = {False: _Found(), True: _Found()}
    orphan_upscales: list[str] = []
    made: dict[bool, dict[str, list[str]]] = {False: {}, True: {}}
    for stage in (library_layout.ENHANCED, library_layout.TRASH):
        for enhanced in sorted(video for folder in library_layout.everywhere_filed(items / stage)
                               for video in library_videos(folder)):
            if not (is_processed_stem(enhanced.stem) and _is_enhanced_when_kept(library_layout.place_filed_at(enhanced))):
                continue
            flick = lanes.is_a_flick_of_the_reorganized_library(enhanced)
            made[flick].setdefault(enhanced.name, []).append(_shown(enhanced))
            found[flick].upscale_count += 1
            if (not flick and stage == library_layout.ENHANCED
                    and library_layout.filed_again(enhanced, stage=library_layout.ENHANCED) not in enhanced_when_kept):
                orphan_upscales.append(_shown(enhanced))
    for original in originals:
        found[lanes.is_a_flick_of_the_reorganized_library(original)].sorted_count += 1
    videos, flicks = found[False], found[True]
    return CorrespondenceResult(
        sorted_count=videos.sorted_count, upscale_count=videos.upscale_count,
        sorted_flicks=flicks.sorted_count, upscale_flicks=flicks.upscale_count,
        orphan_upscales=sorted(orphan_upscales),
        duplicates={name: places for name, places in made[False].items() if len(places) > 1},
        duplicate_flicks={name: places for name, places in made[True].items() if len(places) > 1})


def _is_enhanced_when_kept(filed: library_layout.Place) -> bool:
    return lanes.source_enhanced_when_kept(filed, lanes.genau_source()) is not None


def run(show_popup: bool = False, *, reorganized_items: Path | None = None) -> CorrespondenceResult:
    result = (_in_todays_library() if reorganized_items is None
              else _in_a_reorganized_library(reorganized_items))
    _log_result(result)

    if show_popup:
        report_check("Evolver - Correspondence Error", failing=not result.ok,
                     message=lambda: _popup_message(result))

    return result


def _in_todays_library() -> CorrespondenceResult:
    sorted_root = config.SORTED_DIR
    sorted_by_source = {copy: copy.relative_to(sorted_root).parts[0]
                        for copy in sorted(library_videos(sorted_root))}
    found = {False: _Found(), True: _Found()}
    orphan_upscales: list[str] = []
    for lane in _lanes(sorted_by_source):
        in_lane = found[lane.genau]
        expected = {upscale_name(p) for p in lane.sorted_copies}
        by_name: dict[str, list[str]] = {}
        for upscale in sorted(lane.upscales):
            name = name_before_trash(upscale.name)
            by_name.setdefault(name, []).append(_shown(upscale))
            if name not in expected and not lane.genau:
                orphan_upscales.append(_shown(upscale))
        in_lane.sorted_count += len(lane.sorted_copies)
        in_lane.upscale_count += len(lane.upscales)
        in_lane.duplicates |= {name: sorted(paths) for name, paths in by_name.items() if len(paths) > 1}

    videos, flicks = found[False], found[True]
    return CorrespondenceResult(
        sorted_count=videos.sorted_count,
        upscale_count=videos.upscale_count,
        sorted_flicks=flicks.sorted_count,
        upscale_flicks=flicks.upscale_count,
        orphan_upscales=sorted(orphan_upscales),
        duplicates=videos.duplicates,
        duplicate_flicks=flicks.duplicates,
    )


def _log_result(result: CorrespondenceResult) -> None:
    log.info("=== Stage: correspondence check ===")
    log.info("1_sorted: %d file(s) down the Kino lane, %d down the Genau lane",
             result.sorted_count, result.sorted_flicks)
    log.info("Enhanced: %d file(s) in Kino's folder and its trash, %d in Genau's folder and its trash",
             result.upscale_count, result.upscale_flicks)
    for orphan in result.orphan_upscales:
        log.error("ENHANCED VIDEO WITHOUT ITS 1_SORTED VIDEO: %s", orphan)
    for name, paths in sorted({**result.duplicates, **result.duplicate_flicks}.items()):
        log.error("ENHANCED COPY'S NAME IN MORE THAN ONE PLACE: %s", name)
        for path in paths:
            log.error("  -> %s", path)

    if result.ok:
        log.info("Correspondence check done. Every enhanced video has its `1_sorted` video, and no enhanced name is in more than one place.")
    else:
        log.error("Correspondence check failed. See log entries above for the mismatch details.")


def _popup_message(result: CorrespondenceResult) -> str:
    flick, flicks = config.GENAU_FLICK_WORDS
    lines = [
        f"Evolver found `1_sorted` and enhanced videos or {flicks} that do not match.",
        "",
        "Check the log for full details:",
        str(config.LOG_FILE),
        "",
        f"`1_sorted` videos: {result.sorted_count}",
        f"`1_sorted` {flicks}: {result.sorted_flicks}",
        f"Enhanced videos in Kino's folder: {result.upscale_count}",
        f"Enhanced {flicks} in Genau's folder: {result.upscale_flicks}",
    ]
    sections = (
        ("Enhanced videos without their `1_sorted` video", result.orphan_upscales),
        ("Enhanced video names in more than one place", _places_of(result.duplicates)),
        (f"Enhanced {flick} names in more than one place", _places_of(result.duplicate_flicks)),
    )
    for heading, items in sections:
        if items:
            lines.extend(["", f"{heading}: {len(items)}", *_truncate(items)])
    return "\n".join(lines)


def _places_of(duplicates: dict[str, list[str]]) -> list[str]:
    return [f"{name} -> {', '.join(paths[:2])}" for name, paths in sorted(duplicates.items())]


def _truncate(items: list[str]) -> list[str]:
    if len(items) <= _LISTED:
        return items
    return [*items[:_LISTED], "..."]


def main() -> int:
    result = run(show_popup=False)
    print(_popup_message(result))
    if result.ok:
        print("\n[OK] Every enhanced video has its `1_sorted` video, and no enhanced name is in more than one place.")
        return 0
    print("\n[FAIL] Correspondence issues found.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
