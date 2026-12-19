from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from tasks import sort as sort_task
from tests.temp_helpers import (
    LaneLibrary,
    override_config,
    touch_video,
    workspace_temp_dir,
)
from util import script_library


class TestSortHelpers(unittest.TestCase):
    def test_move_unique_moves_when_no_collision(self):
        with workspace_temp_dir() as td_path:
            src = td_path / "src.mp4"
            dest = td_path / "dest.mp4"
            src.write_text("x", encoding="utf-8")

            moved = sort_task._move_unique(src, dest)

            assert moved
            assert not src.exists()
            assert dest.exists()

    def test_move_unique_deletes_src_on_collision(self):
        with workspace_temp_dir() as td_path:
            src = td_path / "src.mp4"
            dest = td_path / "dest.mp4"
            src.write_text("src", encoding="utf-8")
            dest.write_text("dest", encoding="utf-8")

            moved = sort_task._move_unique(src, dest)

            assert not moved
            assert not src.exists()
            assert dest.read_text(encoding="utf-8") == "dest"

    def test_run_processes_dynamic_source_directory(self):
        with workspace_temp_dir() as td_path:
            inbox = td_path / "0_inbox"
            sorted_dir = td_path / "1_sorted"
            dynamic_source = "newsource"
            source_dir = inbox / dynamic_source
            source_dir.mkdir(parents=True)
            src = source_dir / "clip.mp4"
            src.write_bytes(b"video")

            with (
                override_config(INBOX_DIR=inbox, SORTED_DIR=sorted_dir),
                patch("tasks.sort.geometry_of", return_value="landscape"),
            ):
                result = sort_task.run()

            assert result.moved == 1
            assert (sorted_dir / dynamic_source / "landscape" / "clip.mp4").exists()
            assert not src.exists()

    def test_run_clears_the_source_folder_it_emptied(self):
        with workspace_temp_dir() as td_path:
            inbox = td_path / "0_inbox"
            sorted_dir = td_path / "1_sorted"
            source_dir = inbox / "newsource" / "landscape"
            source_dir.mkdir(parents=True)
            (source_dir / "clip.mp4").write_bytes(b"video")

            with (
                override_config(INBOX_DIR=inbox, SORTED_DIR=sorted_dir),
                patch("tasks.sort.geometry_of", return_value="landscape"),
            ):
                sort_task.run()

            assert not source_dir.exists()

    def test_run_sorts_between_the_folders_it_is_given(self):
        with workspace_temp_dir() as td_path:
            inbox = td_path / "given_inbox"
            sorted_dir = td_path / "given_sorted"
            (inbox / "examplesource").mkdir(parents=True)
            (inbox / "examplesource" / "clip one.mp4").write_bytes(b"video")
            ambient = td_path / "ambient"

            with (
                override_config(INBOX_DIR=ambient / "0_inbox", SORTED_DIR=ambient / "1_sorted"),
                patch("tasks.sort.geometry_of", return_value="portrait"),
            ):
                result = sort_task.run(inbox_dir=inbox, sorted_dir=sorted_dir)

            assert result.moved == 1
            assert (sorted_dir / "examplesource" / "portrait" / "clip one.mp4").exists()
            assert not ambient.exists()


class TestAScriptHandedOverBesideItsVideo(unittest.TestCase):
    def _handed_over(self, lib: LaneLibrary, source: str) -> Path:
        video = touch_video(lib.inbox / source / "clip one.mp4")
        video.with_suffix(".funscript").write_text("{}", encoding="utf-8")
        with patch("tasks.sort.geometry_of", return_value="landscape"):
            sort_task.run()
        return video

    def _sorted_script(self, lib: LaneLibrary, source: str) -> Path:
        return lib.scripts / "2D" / "AI" / "1_sorted" / source / "landscape" / "clip one.funscript"

    def test_goes_with_its_video_into_the_sorted_scripts_unmarked(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config():
                self._handed_over(lib, "examplesource")

                script = self._sorted_script(lib, "examplesource")
                assert script.is_file()
                assert not script_library.is_marked_generated(script)


if __name__ == "__main__":
    unittest.main()
