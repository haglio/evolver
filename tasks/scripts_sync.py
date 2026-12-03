from __future__ import annotations

import filecmp
import logging
import shutil
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path

import config
from tasks.script_versions import (
    VersionCopies,
    ai_filing,
    copy_missing_version_scripts,
    version_key,
)
from util import ffprobe, lanes, renamed_videos, trash_folders
from util.alert import show_error
from util.library_moves import move_its_records
from util.media_files import (
    library_files,
    library_videos,
    reachable,
    remove_empty_dirs,
    unique_path,
)
from util.script_library import (
    carry_mark,
    drop_mark,
    remove_empty_mark_folders,
    script_path_for_video,
)
from util.stage_result import StageResult

log = logging.getLogger(__name__)


@dataclass
class ScriptsSyncResult(StageResult):
    moved: int = 0
    already_aligned: int = 0
    unmatched: int = 0
    ambiguous: int = 0
    collisions: int = 0
    copied_variants: int = 0
    ambiguous_variant_groups: int = 0
    variant_copy_errors: int = 0
    rehomed_to_variants: int = 0
    followed_to_archive: int = 0
    followed_renames: int = 0
    discarded_duplicates: int = 0
    not_checked: int = 0
    unreachable: list[str] = field(default_factory=list)
    unmatched_paths: list[str] = field(default_factory=list)
    ambiguous_paths: list[str] = field(default_factory=list)
    collision_paths: list[str] = field(default_factory=list)
    variant_copy_error_paths: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (self.unmatched or self.ambiguous or self.collisions or self.variant_copy_errors)

    @property
    def needs_an_eye(self) -> bool:
        return bool(self.not_checked)


class _Duplicate(Enum):
    DISCARDED = auto()
    COLLIDED = auto()


@dataclass(frozen=True)
class _VersionRehome:
    moved: bool = False
    archived_copy: bool = False


@dataclass(frozen=True)
class _FollowedRetired:
    unmatched: list[Path] = field(default_factory=list)
    followed_to_archive: int = 0
    rehomed_to_variants: int = 0
    collision_paths: list[str] = field(default_factory=list)
    discarded_duplicates: int = 0


@dataclass(frozen=True)
class Trees:
    videos: Path
    scripts: Path
    unmatched: Path
    archive: Path | None
    vr: Path | None

    @classmethod
    def configured(cls) -> Trees:
        return cls(
            videos=config.VIDEO_LIBRARY_DIR,
            scripts=config.SCRIPT_LIBRARY_DIR,
            unmatched=config.UNMATCHED_SCRIPTS_DIR,
            archive=config.NONAI_RETIRED_ROOT,
            vr=config.VR_VIDEO_DIR,
        )


@dataclass
class _Aligned:
    orphans: list[Path] = field(default_factory=list)
    moved: int = 0
    already_aligned: int = 0
    not_checked: int = 0
    ambiguous_paths: list[str] = field(default_factory=list)
    collision_paths: list[str] = field(default_factory=list)


def run(show_popup: bool = False, *, trees: Trees | None = None,
        duration: renamed_videos.Duration = ffprobe.duration_seconds) -> ScriptsSyncResult:
    trees = Trees.configured() if trees is None else trees
    result = ScriptsSyncResult()
    trees.scripts.mkdir(parents=True, exist_ok=True)

    log.info("=== Stage: scripts -> mirror video library ===")
    log.info("VIDEOS:  %s", trees.videos)
    log.info("SCRIPTS: %s", trees.scripts)

    vr_out_of_reach = trees.vr is not None and not reachable(trees.vr)
    if vr_out_of_reach:
        result.unreachable.append(str(trees.vr))
    video_index = _index_videos(trees)

    aligned = _align_scripts(trees, video_index, vr_out_of_reach)
    orphans, result.followed_renames = _follow_renamed_videos(aligned.orphans, trees, duration)
    result.moved += aligned.moved
    result.already_aligned += aligned.already_aligned
    result.not_checked += aligned.not_checked
    result.ambiguous_paths += aligned.ambiguous_paths
    result.collision_paths += aligned.collision_paths

    if orphans and trees.archive is not None and not reachable(trees.archive):
        result.unreachable.append(str(trees.archive))
        result.not_checked += len(orphans)
    else:
        followed = _follow_retired_videos(orphans, video_index, trees)
        result.unmatched_paths += [_park(script_path, trees) for script_path in followed.unmatched]
        result.followed_to_archive += followed.followed_to_archive
        result.rehomed_to_variants += followed.rehomed_to_variants
        result.collision_paths += followed.collision_paths
        result.discarded_duplicates += followed.discarded_duplicates
    versions = _tidy_and_copy_versions(trees, video_index)
    result.copied_variants += versions.copied
    result.ambiguous_variant_groups += versions.ambiguous_groups
    result.variant_copy_error_paths += versions.copy_error_paths
    result.unmatched = len(result.unmatched_paths)
    result.ambiguous = len(result.ambiguous_paths)
    result.collisions = len(result.collision_paths)
    result.variant_copy_errors = len(result.variant_copy_error_paths)
    _report(result, trees, show_popup)
    return result


def _follow_renamed_videos(orphans: list[Path], trees: Trees,
                           duration: renamed_videos.Duration) -> tuple[list[Path], int]:
    left = []
    followed = 0
    for script_path in orphans:
        renamed = None if _waiting(script_path, trees) else renamed_videos.renamed_in_place(
            script_path, (trees.videos / script_path.relative_to(trees.scripts)).parent, duration)
        if renamed is None:
            left.append(script_path)
            continue
        was_at, now_at = renamed
        move_its_records(was_at, now_at)
        followed += 1
        log.info("FOLLOW RENAMED VIDEO  %s  ->  %s", was_at, now_at)
    return left, followed


def _tidy_and_copy_versions(trees: Trees, video_index: dict[str, list[Path]]) -> VersionCopies:
    remove_empty_dirs(trees.scripts)
    remove_empty_mark_folders()
    return copy_missing_version_scripts(video_index, trees.videos, trees.scripts)


def _report(result: ScriptsSyncResult, trees: Trees, show_popup: bool):
    _log_summary(result)
    if result.not_checked:
        log.warning("%d funscript(s) not checked: %s cannot be reached, so they stay where they "
                    "are until it can be.", result.not_checked, " and ".join(result.unreachable))
    if not result.ok:
        log.error("Scripts sync failed. See log entries above for unresolved funscript alignment issues.")
        if show_popup:
            log.info("Showing error popup for scripts-sync failure")
            links = [("Open unmatched_scripts", trees.unmatched)] if result.unmatched_paths else []
            show_error("Evolver - Funscript match error", _popup_message(result), links=links)
            log.info("Error popup closed")


def _align_scripts(trees: Trees, video_index: dict[str, list[Path]],
                   vr_out_of_reach: bool) -> _Aligned:
    aligned = _Aligned()
    stems_in_trash = trash_folders.stems_in_trash()
    for script_path in _iter_funscripts(trees.scripts, trees.unmatched):
        if vr_out_of_reach and _may_match_a_vr_video(script_path, trees):
            aligned.not_checked += 1
            continue
        matches = _matching_videos_for_script(script_path, video_index, trees)
        if not matches and _kept_for_its_upscale_in_trash(script_path, stems_in_trash, trees):
            aligned.already_aligned += 1
            continue
        if not matches:
            aligned.orphans.append(script_path)
            continue
        if len(matches) > 1:
            log.warning("AMBIGUOUS script match for %s: %s", script_path, ", ".join(str(p) for p in matches))
            aligned.ambiguous_paths.append(_shown(script_path, trees))
            continue

        dest = script_path_for_video(matches[0])
        if script_path == dest:
            aligned.already_aligned += 1
            continue
        if dest.exists():
            log.warning("SCRIPT COLLISION (destination exists, leaving source in place): %s -> %s", script_path, dest)
            aligned.collision_paths.append(_shown(script_path, trees))
            continue

        dest.parent.mkdir(parents=True, exist_ok=True)
        log.info("MOVE SCRIPT  %s  ->  %s", script_path, dest)
        script_path.rename(dest)
        carry_mark(script_path, dest)
        aligned.moved += 1
    return aligned


def _log_summary(result: ScriptsSyncResult):
    log.info(
        "Scripts sync done. Moved: %d, Already aligned: %d, Unmatched: %d, Ambiguous: %d, Collisions: %d, Version copies: %d, Ambiguous version groups: %d, Version copy errors: %d, Rehomed to versions: %d, Followed to archive: %d, Followed renamed videos: %d, Discarded duplicates: %d",
        result.moved,
        result.already_aligned,
        result.unmatched,
        result.ambiguous,
        result.collisions,
        result.copied_variants,
        result.ambiguous_variant_groups,
        result.variant_copy_errors,
        result.rehomed_to_variants,
        result.followed_to_archive,
        result.followed_renames,
        result.discarded_duplicates,
    )


def _follow_retired_videos(orphans: list[Path], video_index: dict[str, list[Path]],
                           trees: Trees) -> _FollowedRetired:
    unmatched: list[Path] = []
    followed_to_archive = 0
    rehomed_to_variants = 0
    collision_paths: list[str] = []
    discarded_duplicates = 0
    archived = _index_archived_videos(trees.archive) if orphans else {}
    for script_path in orphans:
        rehome = (_VersionRehome() if _waiting(script_path, trees)
                  else _rehome_to_library_version(script_path, video_index, archived, trees))
        if rehome.archived_copy:
            followed_to_archive += 1
        if rehome.moved:
            rehomed_to_variants += 1
            continue
        videos = archived.get(script_path.stem, [])
        if len(videos) != 1:
            log.info("UNMATCHED script (no video basename match): %s", script_path)
            if not _waiting(script_path, trees):
                unmatched.append(script_path)
            continue

        dest = videos[0].with_suffix(config.FUNSCRIPT_EXTENSION)
        if dest.exists():
            if _discard_or_keep_duplicate(script_path, dest) is _Duplicate.DISCARDED:
                discarded_duplicates += 1
            else:
                collision_paths.append(_shown(script_path, trees))
            continue

        try:
            # Windows cannot rename a file across drives, and the archive is on another one.
            shutil.move(str(script_path), str(dest))
        except OSError:
            log.exception("FAILED TO FOLLOW SCRIPT TO ARCHIVE  %s  ->  %s", script_path, dest)
            unmatched.append(script_path)
            continue
        carry_mark(script_path, dest)
        followed_to_archive += 1
        log.info("FOLLOW SCRIPT TO ARCHIVE  %s  ->  %s", script_path, dest)

    return _FollowedRetired(unmatched, followed_to_archive,
                            rehomed_to_variants, collision_paths, discarded_duplicates)


def _waiting(script_path: Path, trees: Trees) -> bool:
    return script_path.is_relative_to(trees.unmatched)


def _shown(script_path: Path, trees: Trees) -> str:
    if _waiting(script_path, trees):
        return str(script_path.relative_to(trees.unmatched.parent))
    return str(script_path.relative_to(trees.scripts))


def _park(script_path: Path, trees: Trees) -> str:
    dest = unique_path(trees.unmatched / script_path.name)
    try:
        trees.unmatched.mkdir(parents=True, exist_ok=True)
        shutil.move(str(script_path), str(dest))
    except OSError:
        log.exception("FAILED TO MOVE UNMATCHED SCRIPT  %s  ->  %s", script_path, dest)
        return _shown(script_path, trees)
    carry_mark(script_path, dest)
    log.info("MOVE UNMATCHED SCRIPT  %s  ->  %s", script_path, dest)
    return dest.name


def _rehome_to_library_version(script_path: Path, video_index: dict[str, list[Path]],
                               archived: dict[str, list[Path]],
                               trees: Trees) -> _VersionRehome:
    the_script_s_versions = version_key(
        trees.videos / script_path.relative_to(trees.scripts), trees.videos)
    siblings = [
        video_path
        for matches in video_index.values()
        for video_path in matches
        if version_key(video_path, trees.videos) == the_script_s_versions
        and not script_path_for_video(video_path).exists()
    ]
    if not siblings:
        return _VersionRehome()

    archived_copy = False
    archived_videos = archived.get(script_path.stem, [])
    if len(archived_videos) == 1:
        archive_dest = archived_videos[0].with_suffix(config.FUNSCRIPT_EXTENSION)
        if not archive_dest.exists():
            try:
                shutil.copy2(script_path, archive_dest)
                archived_copy = True
                log.info("COPY SCRIPT TO ARCHIVE  %s  ->  %s", script_path, archive_dest)
            except OSError:
                log.exception("FAILED TO COPY SCRIPT TO ARCHIVE  %s  ->  %s", script_path, archive_dest)

    dest = script_path_for_video(min(siblings))
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(script_path), str(dest))
    except OSError:
        log.exception("FAILED TO REHOME SCRIPT TO VERSION  %s  ->  %s", script_path, dest)
        return _VersionRehome(archived_copy=archived_copy)
    carry_mark(script_path, dest)
    log.info("REHOME SCRIPT TO LIBRARY VERSION  %s  ->  %s", script_path, dest)
    return _VersionRehome(moved=True, archived_copy=archived_copy)


def _discard_or_keep_duplicate(script_path: Path, dest: Path) -> _Duplicate:
    if filecmp.cmp(str(script_path), str(dest), shallow=False):
        script_path.unlink()
        drop_mark(script_path)
        log.info("DISCARD DUPLICATE SCRIPT (archive already has it)  %s", script_path)
        return _Duplicate.DISCARDED
    log.warning("ARCHIVED SCRIPT COLLISION (destination exists and differs): %s -> %s", script_path, dest)
    return _Duplicate.COLLIDED


def _index_archived_videos(root: Path | None) -> dict[str, list[Path]]:
    if root is None or not root.is_dir():
        return {}
    index: dict[str, list[Path]] = defaultdict(list)
    for video_path in library_videos(root):
        index[video_path.stem].append(video_path)
    return index


def _index_videos(trees: Trees) -> dict[str, list[Path]]:
    index: dict[str, list[Path]] = defaultdict(list)
    for video_path in _library_videos(trees):
        index[video_path.stem].append(video_path)
    return index


def _library_videos(trees: Trees):
    if trees.videos.is_dir():
        yield from library_videos(trees.videos)
    for vr in lanes.vr_videos_kept_in(trees.vr, trees.videos):
        yield vr.in_library


def _iter_funscripts(*roots: Path):
    for root in roots:
        for path in library_files(root):
            if path.suffix.lower() == config.FUNSCRIPT_EXTENSION:
                yield path


def _matching_videos_for_script(script_path: Path, video_index: dict[str, list[Path]],
                                trees: Trees) -> list[Path]:
    matches = video_index.get(script_path.stem, [])
    kind = _filed_2d_kind(script_path, trees)
    if kind is None:
        return matches
    filed = {video_path: video_path.relative_to(trees.videos) for video_path in matches}
    matches = [video_path for video_path in matches if _ai_or_non_ai(filed[video_path]) == kind]
    source = ai_filing(script_path.relative_to(trees.scripts)).source
    same_source = [video_path for video_path in matches
                   if ai_filing(filed[video_path]).source == source]
    return same_source if source and same_source else matches


def _kept_for_its_upscale_in_trash(script_path: Path, stems_in_trash: set[str], trees: Trees) -> bool:
    return (script_path.stem in stems_in_trash and not _waiting(script_path, trees)
            and lanes.filed_in_kino(script_path.relative_to(trees.scripts)) is not None)


def _may_match_a_vr_video(script_path: Path, trees: Trees) -> bool:
    return _filed_2d_kind(script_path, trees) is None


def _filed_2d_kind(script_path: Path, trees: Trees) -> str | None:
    if not script_path.is_relative_to(trees.scripts):
        return None
    return _ai_or_non_ai(script_path.relative_to(trees.scripts))


def _ai_or_non_ai(rel: Path) -> str | None:
    if lanes.filed_in_kino(rel) is not None:
        return "AI"
    match rel.parts:
        case ("2D", "AI" | "non_AI" as kind, *_):
            return kind
    return None


def _popup_message(result: ScriptsSyncResult) -> str:
    sections = []
    if result.unmatched_paths:
        sections.append(_naming(result.unmatched_paths, "matches no video", "match no video"))
    if result.ambiguous_paths:
        sections.append(_naming(result.ambiguous_paths,
                                "matches more than one video", "match more than one video"))
    if result.collision_paths:
        sections.append(_naming(
            result.collision_paths,
            "can't move into place, because a different script is already there",
            "can't move into place, because different scripts are already there"))
    if result.variant_copy_error_paths:
        sections.append(_naming(
            result.variant_copy_error_paths,
            "failed to copy to another version of its video",
            "failed to copy to other versions of their videos"))
    return "\n\n".join(sections)


def _naming(scripts: list[str], one_does: str, several_do: str) -> str:
    heading = f"This funscript {one_does}:" if len(scripts) == 1 else f"These funscripts {several_do}:"
    return "\n".join([heading, *sorted(scripts)])
