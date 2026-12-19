from __future__ import annotations

import _winapi
import contextlib
import inspect
import logging
import unittest
from pathlib import Path
from unittest.mock import patch

from app_support import video_names

from tests.temp_helpers import (
    a_drive_that_is_not_there,
    override_config,
    workspace_temp_dir,
)
from util import media_files
from util.media_files import (
    child_dirs,
    is_finalized_video_file,
    is_partial_path,
    library_videos,
    listed_videos,
    reachable,
    remove_empty_dirs,
    remove_partial_files,
)

_IN_USE = PermissionError(32, "The process cannot access the file")


def _no_question_about_one_file():
    asked = AssertionError("asked the disk about one file")
    stack = contextlib.ExitStack()
    for target in ("os.stat", "os.path.isfile", "pathlib.Path.is_file", "pathlib.Path.stat"):
        stack.enter_context(patch(target, side_effect=asked))
    return stack


class TestLibraryVideos(unittest.TestCase):
    def test_finds_finished_videos_at_any_depth_and_skips_partials(self):
        with workspace_temp_dir() as root:
            good = root / "a" / "clip.mp4"
            good.parent.mkdir(parents=True)
            good.write_bytes(b"video")
            partial = root / "a" / "clip.partial.deadbeef.mp4"
            partial.write_bytes(b"partial")

            with override_config(VIDEO_EXTENSIONS={".mp4"}):
                found = list(library_videos(root))

        assert found == [good]
        assert is_partial_path(partial)

    def test_a_copy_pcloud_kept_from_a_sync_conflict_is_no_video_to_enhance(self):
        with workspace_temp_dir() as root:
            good = root / "a" / "scene one_topaz.mp4"
            good.parent.mkdir(parents=True)
            good.write_bytes(b"video")
            for name in ("scene one_topaz [conflicted].mp4", "scene one_topaz [conflicted 2].mp4",
                         "scene one_topaz [Conflicted 2]_topaz.mp4"):
                (root / "a" / name).write_bytes(b"copy")

            with override_config(VIDEO_EXTENSIONS={".mp4"}):
                walked = list(library_videos(root))
                listed = list(listed_videos(root))
                finalized = sorted(path.name for path in (root / "a").iterdir() if is_finalized_video_file(path))

        assert walked == [good]
        assert listed == [good]
        assert finalized == [good.name]

    def test_video_extensions_are_read_from_config_at_each_call(self):
        with workspace_temp_dir() as root:
            mp4 = root / "clip.mp4"
            mkv = root / "clip.mkv"
            mp4.write_bytes(b"video")
            mkv.write_bytes(b"video")

            with override_config(VIDEO_EXTENSIONS={".mkv"}):
                assert list(library_videos(root)) == [mkv]

    def test_a_root_that_is_not_there_yields_nothing(self):
        with workspace_temp_dir() as root, override_config(VIDEO_EXTENSIONS={".mp4"}):
            assert list(library_videos(root / "nope")) == []

    def test_many_videos_are_found_without_asking_the_disk_about_any_one(self):
        with workspace_temp_dir() as root:
            videos = [root / folder / f"clip {number}.mp4" for folder in ("a", "b") for number in range(5)]
            for video in videos:
                video.parent.mkdir(parents=True, exist_ok=True)
                video.write_bytes(b"video")
            (root / "a" / "notes.txt").write_text("notes", encoding="utf-8")

            with override_config(VIDEO_EXTENSIONS={".mp4"}), _no_question_about_one_file():
                found = sorted(library_videos(root))
                files = sorted(media_files.library_files(root))

        assert found == sorted(videos)
        assert files == sorted([*videos, root / "a" / "notes.txt"])


class TestListedVideos(unittest.TestCase):
    def test_finds_finished_videos_at_any_depth_without_asking_the_disk_about_any_one(self):
        with workspace_temp_dir() as root:
            good = root / "a" / "clip.mp4"
            good.parent.mkdir(parents=True)
            good.write_bytes(b"video")
            (root / "a" / "clip.partial.deadbeef.mp4").write_bytes(b"partial")
            (root / "a" / "notes.txt").write_text("notes", encoding="utf-8")

            with override_config(VIDEO_EXTENSIONS={".mp4"}), \
                    patch("os.stat", side_effect=AssertionError("asked the disk about one file")):
                found = list(listed_videos(root))

        assert found == [good]

    def test_a_root_that_is_not_there_yields_nothing(self):
        with workspace_temp_dir() as root, override_config(VIDEO_EXTENSIONS={".mp4"}):
            assert list(listed_videos(root / "nope")) == []


class TestReachable(unittest.TestCase):
    def test_an_empty_folder_can_be_reached(self):
        with workspace_temp_dir() as root:
            assert reachable(root)

    def test_a_folder_not_made_yet_on_a_drive_that_is_there_can_be_reached(self):
        with workspace_temp_dir() as root:
            assert reachable(root / "archive")

    def test_a_folder_on_a_drive_that_is_not_there_cannot_be_reached(self):
        assert not reachable(a_drive_that_is_not_there() / "cloud" / "VR")


class TestChildDirs(unittest.TestCase):
    def test_yields_the_immediate_subdirectories_in_name_order(self):
        with workspace_temp_dir() as root:
            for name in ("zebra", "alpha", "middle"):
                (root / name).mkdir()
            (root / "alpha" / "deeper").mkdir()
            (root / "a file.txt").write_text("x", encoding="utf-8")

            assert [d.name for d in child_dirs(root)] == ["alpha", "middle", "zebra"]

    def test_a_root_that_is_not_there_yields_nothing(self):
        with workspace_temp_dir() as root:
            assert list(child_dirs(root / "nope")) == []


class TestRemoveEmptyDirs(unittest.TestCase):
    def test_removes_only_empty(self):
        with workspace_temp_dir() as root:
            empty_sub = root / "a" / "b"
            nonempty_sub = root / "c"
            empty_sub.mkdir(parents=True)
            nonempty_sub.mkdir(parents=True)
            (nonempty_sub / "file.txt").write_text("x", encoding="utf-8")

            remove_empty_dirs(root)

            assert not (root / "a").exists()
            assert nonempty_sub.exists()


def test_removing_empty_folders_leaves_a_junction_and_the_folder_it_leads_to_as_they_were(tmp_path):
    kept_elsewhere = tmp_path / "another drive/videos"
    (kept_elsewhere / "an empty folder").mkdir(parents=True)
    junction = tmp_path / "library/videos"
    junction.parent.mkdir()
    _winapi.CreateJunction(str(kept_elsewhere), str(junction))
    (tmp_path / "library/an empty folder").mkdir()

    remove_empty_dirs(tmp_path / "library")

    assert (junction.is_junction(), (kept_elsewhere / "an empty folder").is_dir(),
            (tmp_path / "library/an empty folder").exists()) == (True, True, False)


class TestRemovePartialFiles(unittest.TestCase):
    def test_the_logger_has_no_default(self):
        assert inspect.signature(remove_partial_files).parameters["logger"].default is inspect.Parameter.empty

    def test_takes_the_partials_and_leaves_the_rest(self):
        with workspace_temp_dir() as root:
            partial = video_names.partial_path(root, "clip")
            finished = root / "clip.mp4"
            partial.write_bytes(b"partial")
            finished.write_bytes(b"video")

            removed = remove_partial_files(root, logging.getLogger(__name__))

            assert removed == 1
            assert not partial.exists()
            assert finished.exists()

    def test_a_partial_that_will_not_delete_is_reported_and_not_counted(self):
        with workspace_temp_dir() as root:
            video_names.partial_path(root, "clip").write_bytes(b"partial")
            log = logging.getLogger(__name__)

            with patch.object(Path, "unlink", side_effect=OSError("held open")), \
                 self.assertLogs(log, level="ERROR"):
                removed = remove_partial_files(root, log)

            assert removed == 0


if __name__ == "__main__":
    unittest.main()
