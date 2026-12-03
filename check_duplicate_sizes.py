from __future__ import annotations

import logging
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path

import config
from util import lanes, nonai_library, run_reads
from util.alert import show_error
from util.media_files import ListedSizes, library_videos
from util.stage_result import StageResult

log = logging.getLogger(__name__)

_LISTED = 10


@dataclass
class DuplicateSizesResult(StageResult):
    scanned_count: int
    duplicate_groups: dict[int, list[str]] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.duplicate_groups


def run(show_popup: bool = False, *, non_ai_dir: Path | None = None) -> DuplicateSizesResult:
    non_ai_root = nonai_library.filed().root if non_ai_dir is None else non_ai_dir

    files = lanes.non_ai_videos() if non_ai_dir is None else run_reads.videos_in(non_ai_root, library_videos)
    listed = ListedSizes()
    size_to_paths: dict[int, list[str]] = {}

    for file_path in files:
        relative_path = str(file_path.relative_to(non_ai_root))
        size_to_paths.setdefault(listed.size(file_path) or 0, []).append(relative_path)

    duplicate_groups = {
        size: sorted(paths)
        for size, paths in size_to_paths.items()
        if size > 0 and len(paths) > 1
    }

    result = DuplicateSizesResult(
        scanned_count=len(files),
        duplicate_groups=dict(sorted(duplicate_groups.items())),
    )
    _log_result(result, non_ai_root)

    if show_popup and not result.ok:
        log.info("Showing error popup for duplicate-size scan failure")
        show_error("Evolver - Likely Duplicate Videos", _popup_message(result))
        log.info("Error popup closed")

    return result


def _log_result(result: DuplicateSizesResult, non_ai_root: Path) -> None:
    log.info("=== Stage: duplicate-size scan ===")
    log.info("non_AI: %d video file(s) scanned in %s", result.scanned_count, non_ai_root)

    for size, paths in result.duplicate_groups.items():
        log.error("LIKELY DUPLICATE SIZE: %d bytes", size)
        for path in paths:
            log.error("  -> %s", path)

    if result.ok:
        log.info("Duplicate-size scan done. No likely duplicate non-AI videos found by exact filesize.")
    else:
        log.error("Duplicate-size scan failed. See log entries above for likely duplicate non-AI videos.")


def _popup_message(result: DuplicateSizesResult) -> str:
    lines = [
        "Evolver found likely duplicate videos in `non_AI`.",
        "These files have the same exact filesize but different filenames.",
        "",
        "Check the log for full details:",
        str(config.LOG_FILE),
        "",
        f"`non_AI` files scanned: {result.scanned_count}",
        f"Duplicate-size groups found: {len(result.duplicate_groups)}",
    ]

    preview_lines = [f"{size} bytes -> {', '.join(paths[:2])}"
                     for size, paths in islice(result.duplicate_groups.items(), _LISTED)]

    if preview_lines:
        lines.extend(["", *preview_lines])

    return "\n".join(lines)


def main() -> int:
    non_ai_root = nonai_library.filed().root
    result = run(show_popup=False)

    print(f"non_AI : {result.scanned_count} video file(s)  in  {non_ai_root}")
    print()

    if result.duplicate_groups:
        print(f"[DUPLICATE] {len(result.duplicate_groups)} exact-size duplicate group(s) found:")
        for size, paths in result.duplicate_groups.items():
            print(f"  Size: {size} bytes")
            for path in paths:
                print(f"    -> {path}")
        print()
        print(f"[FAIL] Likely duplicate non-AI videos found. See {config.LOG_FILE} for the full log.")
        return 1

    print("[OK] No likely duplicate non-AI videos found by exact filesize.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
