from __future__ import annotations

import dataclasses
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from tasks import scripts_sync
from tests.product_sources import config_names_read
from tests.temp_helpers import a_drive_that_is_not_there, override_config, workspace_temp_dir
from util.library_records import ID_KEY, VIDEO_BLOCK, VIDEO_DURATION_FIELD


def _places_pointed_away(video_root, script_root) -> dict:
    return {"VIDEO_LIBRARY_DIR": video_root, "SCRIPT_LIBRARY_DIR": script_root,
            "KINO_DIR": video_root / "kino",
            "GENAU_DIR": video_root / "genau", "GENAU_TRASH_DIR": video_root / "genau" / "trash",
            "NONAI_RETIRED_ROOT": None, "VR_VIDEO_DIR": None,
            "UNMATCHED_SCRIPTS_DIR": script_root.parent / "unmatched_scripts",
            "GENERATED_SCRIPTS_DIR": script_root.parent / "generated"}


def library_overrides(video_root, script_root, **extra):
    return override_config(**{**_places_pointed_away(video_root, script_root), **extra})


class TestThePlacesTheseTestsRead(unittest.TestCase):
    def test_every_place_the_stage_reads_is_pointed_away(self):
        read = config_names_read("tasks/scripts_sync.py") - {"FUNSCRIPT_EXTENSION"}
        pointed_away = set(_places_pointed_away(Path("videos"), Path("scripts")))

        assert read - pointed_away == set(), "a place left as configured is the real library or archive, walked by whichever test forgot it"


def _write(*paths: Path) -> None:
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")


class TestTheMarkSayingNoPersonWroteAScript(unittest.TestCase):
    def test_a_script_that_moves_to_its_video_takes_its_mark_along(self):
        with workspace_temp_dir() as root:
            video_root, script_root, generated = root / "videos", root / "scripts", root / "generated"
            waiting = Path("2D", "AI", "0_inbox", "src")
            filed = Path("2D", "AI", "1_sorted", "src", "portrait")
            _write(video_root / filed / "clip.mp4", script_root / waiting / "clip.funscript",
                   generated / waiting / "clip.generated")

            with library_overrides(video_root, script_root):
                scripts_sync.run()

            assert (generated / filed / "clip.generated").is_file()
            assert not (generated / waiting / "clip.generated").exists()

    def test_the_folder_every_mark_has_left_goes_as_the_scripts_folder_does(self):
        with workspace_temp_dir() as root:
            video_root, script_root, generated = root / "videos", root / "scripts", root / "generated"
            waiting = Path("2D", "AI", "0_inbox", "src")
            filed = Path("2D", "AI", "1_sorted", "src", "portrait")
            _write(video_root / filed / "clip.mp4", script_root / waiting / "clip.funscript",
                   generated / waiting / "clip.generated")

            with library_overrides(video_root, script_root):
                scripts_sync.run()

            assert not (script_root / waiting).exists()
            assert not (generated / waiting).exists()

    def test_the_copy_made_for_the_upscale_is_marked_too(self):
        with workspace_temp_dir() as root:
            video_root, script_root, generated = root / "videos", root / "scripts", root / "generated"
            filed = Path("2D", "AI", "1_sorted", "src", "portrait")
            upscaled = Path("kino", "2D", "AI", "portrait", "src")
            _write(video_root / filed / "clip.mp4", video_root / upscaled / "clip_topaz.mp4",
                   script_root / filed / "clip.funscript", generated / filed / "clip.generated")

            with library_overrides(video_root, script_root):
                scripts_sync.run()

            assert (script_root / upscaled / "clip_topaz.funscript").is_file()
            assert (generated / upscaled / "clip_topaz.generated").is_file()
            assert (generated / filed / "clip.generated").is_file()

    def test_a_script_handed_to_the_version_left_in_the_library_takes_its_mark_along(self):
        with workspace_temp_dir() as root:
            video_root, script_root, generated = root / "videos", root / "scripts", root / "generated"
            retired = Path("2D", "non_AI", "studio", "2 retired")
            kept = Path("2D", "non_AI", "studio", "3 done", "processed")
            _write(video_root / kept / "scene one_apo8_iris2.mp4",
                   root / "archive" / retired / "scene one.mp4",
                   script_root / retired / "scene one.funscript",
                   generated / retired / "scene one.generated")

            with library_overrides(video_root, script_root, NONAI_RETIRED_ROOT=root / "archive"):
                scripts_sync.run()

            assert (generated / kept / "scene one_apo8_iris2.generated").is_file()
            assert not (generated / retired / "scene one.generated").exists()

    def test_a_script_that_follows_its_video_out_of_the_library_leaves_no_mark_behind(self):
        with workspace_temp_dir() as root:
            video_root, script_root, generated = root / "videos", root / "scripts", root / "generated"
            retired = Path("2D", "non_AI", "studio", "2 retired")
            _write(root / "archive" / retired / "scene one.mp4",
                   script_root / retired / "scene one.funscript",
                   generated / retired / "scene one.generated")

            with library_overrides(video_root, script_root, NONAI_RETIRED_ROOT=root / "archive"):
                scripts_sync.run()

            assert (root / "archive" / retired / "scene one.funscript").is_file()
            assert not (generated / retired / "scene one.generated").exists()

    def test_a_duplicate_thrown_away_leaves_no_mark_behind(self):
        with workspace_temp_dir() as root:
            video_root, script_root, generated = root / "videos", root / "scripts", root / "generated"
            retired = Path("2D", "non_AI", "studio", "2 retired")
            to_do = Path("2D", "non_AI", "studio", "1 to do")
            _write(root / "archive" / retired / "scene one.mp4",
                   script_root / retired / "scene one.funscript",
                   script_root / to_do / "scene one.funscript",
                   generated / retired / "scene one.generated",
                   generated / to_do / "scene one.generated")

            with library_overrides(video_root, script_root, NONAI_RETIRED_ROOT=root / "archive"):
                result = scripts_sync.run()

            assert result.discarded_duplicates == 1
            assert list(generated.rglob("*.generated")) == []

    def test_a_script_set_aside_until_it_is_renamed_leaves_no_mark_behind(self):
        with workspace_temp_dir() as root:
            video_root, script_root, generated = root / "videos", root / "scripts", root / "generated"
            filed = Path("2D", "AI", "1_sorted", "src", "portrait")
            _write(script_root / filed / "clip.funscript", generated / filed / "clip.generated")

            with library_overrides(video_root, script_root):
                scripts_sync.run()

            assert (root / "unmatched_scripts" / "clip.funscript").is_file()
            assert not (generated / filed / "clip.generated").exists()


class TestVrVideosKeptOffTheLibrarysDrive(unittest.TestCase):
    def test_a_vr_script_matches_its_video_where_the_vr_videos_are_kept(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            vr_root = root / "cloud" / "VR"
            video = vr_root / "finished" / "scene one.mp4"
            script_path = script_root / "VR" / "finished" / "scene one.funscript"
            for path in (video, script_path):
                path.parent.mkdir(parents=True, exist_ok=True)
            video.write_bytes(b"video")
            script_path.write_text("{}", encoding="utf-8")

            with library_overrides(video_root, script_root, VR_VIDEO_DIR=vr_root):
                result = scripts_sync.run()

            assert result.ok
            assert result.already_aligned == 1
            assert script_path.exists()

    def test_a_stray_vr_script_moves_under_vr_in_the_scripts_tree(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            vr_root = root / "cloud" / "VR"
            video = vr_root / "finished" / "scene one.mp4"
            stray = script_root / "unsorted" / "scene one.funscript"
            for path in (video, stray):
                path.parent.mkdir(parents=True, exist_ok=True)
            video.write_bytes(b"video")
            stray.write_text("{}", encoding="utf-8")

            with library_overrides(video_root, script_root, VR_VIDEO_DIR=vr_root):
                result = scripts_sync.run()

            assert result.moved == 1
            assert (script_root / "VR" / "finished" / "scene one.funscript").exists()

    def test_a_vr_script_stays_put_with_no_popup_while_the_vr_folder_cannot_be_reached(self):
        with workspace_temp_dir() as root:
            video_root, script_root = root / "videos", root / "scripts"
            script_path = script_root / "VR" / "finished" / "scene one.funscript"
            _write(script_path)

            with (
                library_overrides(video_root, script_root, VR_VIDEO_DIR=a_drive_that_is_not_there() / "VR"),
                patch("tasks.scripts_sync.show_error") as show_error,
            ):
                scripts_sync.run(show_popup=True)

            show_error.assert_not_called()
            assert script_path.exists()
            assert not (root / "unmatched_scripts").exists()

    def test_says_how_many_went_unchecked_and_which_folder_could_not_be_reached(self):
        with workspace_temp_dir() as root:
            video_root, script_root = root / "videos", root / "scripts"
            vr_root = a_drive_that_is_not_there() / "VR"
            _write(script_root / "VR" / "finished" / "scene one.funscript")

            with library_overrides(video_root, script_root, VR_VIDEO_DIR=vr_root):
                result = scripts_sync.run()

            assert result.not_checked == 1
            assert result.unreachable == [str(vr_root)]

    def test_warns_in_the_log_which_folder_could_not_be_reached(self):
        with workspace_temp_dir() as root:
            video_root, script_root = root / "videos", root / "scripts"
            vr_root = a_drive_that_is_not_there() / "VR"
            _write(script_root / "VR" / "finished" / "scene one.funscript")

            with (
                library_overrides(video_root, script_root, VR_VIDEO_DIR=vr_root),
                self.assertLogs("tasks.scripts_sync", level="WARNING") as logged,
            ):
                scripts_sync.run()

            assert logged.output == [f"WARNING:tasks.scripts_sync:1 funscript(s) not checked: {vr_root} cannot be reached, so they stay where they are until it can be."]

    def test_a_2d_script_still_moves_to_its_video_while_the_vr_folder_cannot_be_reached(self):
        with workspace_temp_dir() as root:
            video_root, script_root = root / "videos", root / "scripts"
            waiting = Path("2D", "AI", "0_inbox", "src")
            filed = Path("2D", "AI", "1_sorted", "src", "portrait")
            _write(video_root / filed / "clip.mp4", script_root / waiting / "clip.funscript")

            with library_overrides(video_root, script_root, VR_VIDEO_DIR=a_drive_that_is_not_there() / "VR"):
                result = scripts_sync.run()

            assert (result.moved, result.not_checked) == (1, 0)
            assert (script_root / filed / "clip.funscript").is_file()

    def test_a_script_a_vr_video_could_share_a_name_with_waits_while_the_vr_folder_cannot_be_reached(self):
        with workspace_temp_dir() as root:
            video_root, script_root = root / "videos", root / "scripts"
            stray = script_root / "unsorted" / "clip.funscript"
            _write(video_root / "alpha" / "clip.mp4", stray)

            with library_overrides(video_root, script_root, VR_VIDEO_DIR=a_drive_that_is_not_there() / "VR"):
                result = scripts_sync.run()

            assert (result.moved, result.not_checked) == (0, 1)
            assert stray.is_file()


class TestUnmatchedScriptsFolder(unittest.TestCase):
    def _roots(self, root):
        return root / "videos", root / "scripts", root / "unmatched_scripts"

    def test_a_script_that_matches_no_video_moves_to_unmatched_scripts(self):
        with workspace_temp_dir() as root:
            video_root, script_root, unmatched = self._roots(root)
            stray = script_root / "VR" / "finished" / "scene one.funscript"
            stray.parent.mkdir(parents=True, exist_ok=True)
            stray.write_text("{}", encoding="utf-8")

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            assert not stray.exists()
            assert (unmatched / "scene one.funscript").exists()
            assert result.unmatched_paths == ["scene one.funscript"]

    def test_a_waiting_script_renamed_to_match_a_video_moves_into_place(self):
        with workspace_temp_dir() as root:
            video_root, script_root, unmatched = self._roots(root)
            video = video_root / "2D" / "non_AI" / "studio" / "scene one.mp4"
            waiting = unmatched / "scene one.funscript"
            for path in (video, waiting):
                path.parent.mkdir(parents=True, exist_ok=True)
            video.write_bytes(b"video")
            waiting.write_text("{}", encoding="utf-8")

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            assert result.ok
            assert result.moved == 1
            assert not waiting.exists()
            assert (script_root / "2D" / "non_AI" / "studio" / "scene one.funscript").exists()

    def test_a_script_still_waiting_does_not_bring_the_popup_back(self):
        with workspace_temp_dir() as root:
            video_root, script_root, unmatched = self._roots(root)
            waiting = unmatched / "scene one.funscript"
            waiting.parent.mkdir(parents=True, exist_ok=True)
            waiting.write_text("{}", encoding="utf-8")

            with (
                library_overrides(video_root, script_root),
                patch("tasks.scripts_sync.show_error") as show_error,
            ):
                result = scripts_sync.run(show_popup=True)

            assert result.ok
            assert result.unmatched_paths == []
            show_error.assert_not_called()
            assert waiting.exists()

    def test_the_popup_links_to_unmatched_scripts(self):
        with workspace_temp_dir() as root:
            video_root, script_root, unmatched = self._roots(root)
            stray = script_root / "unsorted" / "scene one.funscript"
            stray.parent.mkdir(parents=True, exist_ok=True)
            stray.write_text("{}", encoding="utf-8")

            with (
                library_overrides(video_root, script_root),
                patch("tasks.scripts_sync.show_error") as show_error,
            ):
                scripts_sync.run(show_popup=True)

            assert show_error.call_args.kwargs["links"] == [("Open unmatched_scripts", unmatched)]

    def test_a_name_already_waiting_gets_a_number_rather_than_being_written_over(self):
        with workspace_temp_dir() as root:
            video_root, script_root, unmatched = self._roots(root)
            waiting = unmatched / "scene one.funscript"
            stray = script_root / "unsorted" / "scene one.funscript"
            for path, actions in ((waiting, "[1]"), (stray, "[2]")):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f'{{"actions":{actions}}}', encoding="utf-8")

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            assert result.unmatched_paths == ["scene one (2).funscript"]
            assert waiting.read_text(encoding="utf-8") == '{"actions":[1]}'
            assert (unmatched / "scene one (2).funscript").read_text(encoding="utf-8") == '{"actions":[2]}'

    def test_a_waiting_script_renamed_to_match_two_videos_says_where_it_waits(self):
        with workspace_temp_dir() as root:
            video_root, script_root, unmatched = self._roots(root)
            for video in (video_root / "alpha" / "scene one.mp4", video_root / "beta" / "scene one.mkv"):
                video.parent.mkdir(parents=True, exist_ok=True)
                video.write_bytes(b"video")
            waiting = unmatched / "scene one.funscript"
            waiting.parent.mkdir(parents=True, exist_ok=True)
            waiting.write_text("{}", encoding="utf-8")

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            assert result.ambiguous_paths == [str(Path("unmatched_scripts", "scene one.funscript"))]
            assert waiting.exists()


class TestScriptsSync(unittest.TestCase):
    def test_moves_script_to_parallel_video_subdirectory(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            video_path = video_root / "2D" / "AI" / "1_sorted" / "src" / "portrait" / "clip.mp4"
            old_script_path = script_root / "unsorted" / "clip.funscript"
            video_path.parent.mkdir(parents=True, exist_ok=True)
            old_script_path.parent.mkdir(parents=True, exist_ok=True)
            video_path.write_bytes(b"video")
            old_script_path.write_text("{}", encoding="utf-8")

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            expected = script_root / "2D" / "AI" / "1_sorted" / "src" / "portrait" / "clip.funscript"
            assert result.moved == 1
            assert expected.exists()
            assert not old_script_path.exists()
            assert not (script_root / "unsorted").exists()

    def test_leaves_script_when_video_match_is_ambiguous(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            first = video_root / "2D" / "AI" / "1_sorted" / "src_a" / "portrait" / "clip.mp4"
            second = video_root / "VR" / "site" / "clip.mkv"
            script_path = script_root / "unsorted" / "clip.funscript"
            first.parent.mkdir(parents=True, exist_ok=True)
            second.parent.mkdir(parents=True, exist_ok=True)
            script_path.parent.mkdir(parents=True, exist_ok=True)
            first.write_bytes(b"video-a")
            second.write_bytes(b"video-b")
            script_path.write_text("{}", encoding="utf-8")

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            assert result.ambiguous == 1
            assert script_path.exists()

    def test_the_popup_names_a_script_that_matches_more_than_one_video(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            for video in (video_root / "alpha" / "clip.mp4", video_root / "beta" / "clip.mkv"):
                video.parent.mkdir(parents=True, exist_ok=True)
                video.write_bytes(b"video")
            script_path = script_root / "unsorted" / "clip.funscript"
            script_path.parent.mkdir(parents=True, exist_ok=True)
            script_path.write_text("{}", encoding="utf-8")

            with (
                library_overrides(video_root, script_root),
                patch("tasks.scripts_sync.show_error") as show_error,
            ):
                scripts_sync.run(show_popup=True)

            _title, message = show_error.call_args.args
            assert message == "This funscript matches more than one video:\n" + str(Path("unsorted", "clip.funscript"))

    def test_the_popup_names_a_script_whose_place_another_script_holds(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            video = video_root / "alpha" / "clip.mp4"
            video.parent.mkdir(parents=True, exist_ok=True)
            video.write_bytes(b"video")
            holder = script_root / "alpha" / "clip.funscript"
            stray = script_root / "unsorted" / "clip.funscript"
            for script_path, actions in ((holder, "[1]"), (stray, "[2]")):
                script_path.parent.mkdir(parents=True, exist_ok=True)
                script_path.write_text(f'{{"actions":{actions}}}', encoding="utf-8")

            with (
                library_overrides(video_root, script_root),
                patch("tasks.scripts_sync.show_error") as show_error,
            ):
                scripts_sync.run(show_popup=True)

            _title, message = show_error.call_args.args
            assert message == "This funscript can't move into place, because a different script is already there:\n" + str(Path("unsorted", "clip.funscript"))
            assert show_error.call_args.kwargs["links"] == []

    def test_ai_script_ignores_duplicate_non_ai_video_match(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            ai_video = video_root / "kino" / "2D" / "AI" / "portrait" / "provider3" / "clip_topaz.mp4"
            non_ai_duplicate = video_root / "2D" / "non_AI" / "parked" / "portrait" / "provider3" / "clip_topaz.mp4"
            script_path = script_root / "kino" / "2D" / "AI" / "portrait" / "provider3" / "clip_topaz.funscript"
            ai_video.parent.mkdir(parents=True, exist_ok=True)
            non_ai_duplicate.parent.mkdir(parents=True, exist_ok=True)
            script_path.parent.mkdir(parents=True, exist_ok=True)
            ai_video.write_bytes(b"ai-video")
            non_ai_duplicate.write_bytes(b"duplicate")
            script_path.write_text("{}", encoding="utf-8")

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            assert result.ambiguous == 0
            assert result.already_aligned == 1
            assert script_path.exists()

    def test_non_ai_script_ignores_ai_video_match(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            non_ai_video = video_root / "2D" / "non_AI" / "site" / "0 unsorted" / "clip.mp4"
            ai_video = video_root / "2D" / "AI" / "1_sorted" / "site" / "portrait" / "clip.mp4"
            script_path = script_root / "2D" / "non_AI" / "site" / "0 unsorted" / "clip.funscript"
            non_ai_video.parent.mkdir(parents=True, exist_ok=True)
            ai_video.parent.mkdir(parents=True, exist_ok=True)
            script_path.parent.mkdir(parents=True, exist_ok=True)
            non_ai_video.write_bytes(b"non-ai-video")
            ai_video.write_bytes(b"ai-video")
            script_path.write_text("{}", encoding="utf-8")

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            assert result.ambiguous == 0
            assert result.already_aligned == 1
            assert script_path.exists()

    def test_counts_script_as_already_aligned(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            video_path = video_root / "2D" / "AI" / "clip.mp4"
            script_path = script_root / "2D" / "AI" / "clip.funscript"
            video_path.parent.mkdir(parents=True, exist_ok=True)
            script_path.parent.mkdir(parents=True, exist_ok=True)
            video_path.write_bytes(b"video")
            script_path.write_text("{}", encoding="utf-8")

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            assert result.already_aligned == 1
            assert script_path.exists()

    def test_shows_popup_when_unmatched_scripts_remain(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            script_path = script_root / "unsorted" / "clip.funscript"
            script_path.parent.mkdir(parents=True, exist_ok=True)
            script_path.write_text("{}", encoding="utf-8")

            with (
                library_overrides(video_root, script_root),
                patch("tasks.scripts_sync.show_error") as show_error,
            ):
                result = scripts_sync.run(show_popup=True)

            assert not result.ok
            assert result.unmatched == 1
            show_error.assert_called_once()

    def test_the_popup_for_one_unmatched_script_says_that_and_nothing_else(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            script_path = script_root / "VR" / "finished" / "scene one.funscript"
            script_path.parent.mkdir(parents=True, exist_ok=True)
            script_path.write_text("{}", encoding="utf-8")

            with (
                library_overrides(video_root, script_root),
                patch("tasks.scripts_sync.show_error") as show_error,
            ):
                scripts_sync.run(show_popup=True)

            _title, message = show_error.call_args.args
            assert message == "This funscript matches no video:\nscene one.funscript"

    def test_the_popup_lists_every_unmatched_script_in_order(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            for folder, name in (("alpha", "scene two"), ("beta", "scene one")):
                script_path = script_root / folder / f"{name}.funscript"
                script_path.parent.mkdir(parents=True, exist_ok=True)
                script_path.write_text("{}", encoding="utf-8")

            with (
                library_overrides(video_root, script_root),
                patch("tasks.scripts_sync.show_error") as show_error,
            ):
                scripts_sync.run(show_popup=True)

            _title, message = show_error.call_args.args
            assert message == "These funscripts match no video:\nscene one.funscript\nscene two.funscript"

    def test_copies_ai_script_from_sorted_to_outbox_version(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            sorted_video = video_root / "2D" / "AI" / "1_sorted" / "src" / "portrait" / "clip.mp4"
            outbox_video = video_root / "kino" / "2D" / "AI" / "portrait" / "src" / "clip_topaz.mp4"
            sorted_script = script_root / "2D" / "AI" / "1_sorted" / "src" / "portrait" / "clip.funscript"
            sorted_video.parent.mkdir(parents=True, exist_ok=True)
            outbox_video.parent.mkdir(parents=True, exist_ok=True)
            sorted_script.parent.mkdir(parents=True, exist_ok=True)
            sorted_video.write_bytes(b"video")
            outbox_video.write_bytes(b"upscaled")
            sorted_script.write_text('{"actions":[1]}', encoding="utf-8")

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            outbox_script = script_root / "kino" / "2D" / "AI" / "portrait" / "src" / "clip_topaz.funscript"
            assert result.copied_variants == 1
            assert outbox_script.exists()
            assert outbox_script.read_text(encoding="utf-8") == sorted_script.read_text(encoding="utf-8")

    def test_copies_ai_script_from_outbox_to_sorted_version(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            sorted_video = video_root / "2D" / "AI" / "1_sorted" / "src" / "landscape" / "clip.mp4"
            outbox_video = video_root / "kino" / "2D" / "AI" / "landscape" / "src" / "clip_topaz.mp4"
            outbox_script = script_root / "kino" / "2D" / "AI" / "landscape" / "src" / "clip_topaz.funscript"
            sorted_video.parent.mkdir(parents=True, exist_ok=True)
            outbox_video.parent.mkdir(parents=True, exist_ok=True)
            outbox_script.parent.mkdir(parents=True, exist_ok=True)
            sorted_video.write_bytes(b"video")
            outbox_video.write_bytes(b"upscaled")
            outbox_script.write_text('{"actions":[2]}', encoding="utf-8")

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            sorted_script = script_root / "2D" / "AI" / "1_sorted" / "src" / "landscape" / "clip.funscript"
            assert result.copied_variants == 1
            assert sorted_script.exists()
            assert sorted_script.read_text(encoding="utf-8") == outbox_script.read_text(encoding="utf-8")

    def test_copies_processed_script_to_unprocessed_version_within_source_bucket(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            original_video = video_root / "2D" / "non_AI" / "lagoon" / "0 unsorted" / "clip.mp4"
            processed_video = video_root / "2D" / "non_AI" / "lagoon" / "3_good_to_go" / "processed" / "clip_apo8_iris2.mp4"
            processed_script = script_root / "2D" / "non_AI" / "lagoon" / "3_good_to_go" / "processed" / "clip_apo8_iris2.funscript"
            original_video.parent.mkdir(parents=True, exist_ok=True)
            processed_video.parent.mkdir(parents=True, exist_ok=True)
            processed_script.parent.mkdir(parents=True, exist_ok=True)
            original_video.write_bytes(b"video")
            processed_video.write_bytes(b"processed")
            processed_script.write_text('{"actions":[3]}', encoding="utf-8")

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            original_script = script_root / "2D" / "non_AI" / "lagoon" / "0 unsorted" / "clip.funscript"
            assert result.copied_variants == 1
            assert original_script.exists()
            assert original_script.read_text(encoding="utf-8") == processed_script.read_text(encoding="utf-8")

    def test_two_differing_sibling_scripts_leave_the_version_unscripted(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            studio = video_root / "2D" / "non_AI" / "studio"
            studio.mkdir(parents=True)
            (studio / "clip.mp4").write_bytes(b"original")
            (studio / "clip_apo8_iris2.mp4").write_bytes(b"variant")
            (studio / "clip_topaz.mp4").write_bytes(b"unscripted variant")
            scripts = script_root / "2D" / "non_AI" / "studio"
            scripts.mkdir(parents=True)
            (scripts / "clip.funscript").write_text('{"actions":[1]}', encoding="utf-8")
            (scripts / "clip_apo8_iris2.funscript").write_text('{"actions":[2]}', encoding="utf-8")

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            assert result.ambiguous_variant_groups == 1
            assert result.copied_variants == 0
            assert not (scripts / "clip_topaz.funscript").exists()

    def test_versions_of_a_video_that_has_no_script_anywhere_copy_nothing(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            studio = video_root / "2D" / "non_AI" / "studio"
            studio.mkdir(parents=True)
            (studio / "clip.mp4").write_bytes(b"original")
            (studio / "clip_apo8_iris2.mp4").write_bytes(b"variant")

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            assert result.copied_variants == 0
            assert result.ambiguous_variant_groups == 0

    def test_two_identical_sibling_scripts_are_enough_to_script_the_third_version(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            studio = video_root / "2D" / "non_AI" / "studio"
            studio.mkdir(parents=True)
            for name in ("clip", "clip_apo8_iris2", "clip_topaz"):
                (studio / f"{name}.mp4").write_bytes(name.encode())
            scripts = script_root / "2D" / "non_AI" / "studio"
            scripts.mkdir(parents=True)
            for name in ("clip", "clip_apo8_iris2"):
                (scripts / f"{name}.funscript").write_text('{"actions":[1]}', encoding="utf-8")

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            assert result.copied_variants == 1
            assert (scripts / "clip_topaz.funscript").read_text(encoding="utf-8") == '{"actions":[1]}'

    def test_reports_version_copy_error_without_crashing(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            sorted_video = video_root / "2D" / "AI" / "1_sorted" / "src" / "portrait" / "clip.mp4"
            outbox_video = video_root / "kino" / "2D" / "AI" / "portrait" / "src" / "clip_topaz.mp4"
            sorted_script = script_root / "2D" / "AI" / "1_sorted" / "src" / "portrait" / "clip.funscript"
            sorted_video.parent.mkdir(parents=True, exist_ok=True)
            outbox_video.parent.mkdir(parents=True, exist_ok=True)
            sorted_script.parent.mkdir(parents=True, exist_ok=True)
            sorted_video.write_bytes(b"video")
            outbox_video.write_bytes(b"upscaled")
            sorted_script.write_text('{"actions":[1]}', encoding="utf-8")

            with (
                library_overrides(video_root, script_root),
                patch("tasks.scripts_sync.shutil.copy2", side_effect=PermissionError("denied")),
            ):
                result = scripts_sync.run()

            outbox_script = script_root / "kino" / "2D" / "AI" / "portrait" / "src" / "clip_topaz.funscript"
            assert result.variant_copy_errors == 1
            assert result.copied_variants == 0
            assert not result.ok
            assert not outbox_script.exists()

    def test_the_popup_names_a_script_that_failed_to_copy_to_another_version(self):
        with workspace_temp_dir() as root:
            video_root = root / "videos"
            script_root = root / "scripts"
            sorted_video = video_root / "2D" / "AI" / "1_sorted" / "src" / "portrait" / "clip.mp4"
            outbox_video = video_root / "kino" / "2D" / "AI" / "portrait" / "src" / "clip_topaz.mp4"
            sorted_script = script_root / "2D" / "AI" / "1_sorted" / "src" / "portrait" / "clip.funscript"
            for path in (sorted_video, outbox_video, sorted_script):
                path.parent.mkdir(parents=True, exist_ok=True)
            sorted_video.write_bytes(b"video")
            outbox_video.write_bytes(b"upscaled")
            sorted_script.write_text('{"actions":[1]}', encoding="utf-8")

            with (
                library_overrides(video_root, script_root),
                patch("tasks.scripts_sync.shutil.copy2", side_effect=PermissionError("denied")),
                patch("tasks.scripts_sync.show_error") as show_error,
            ):
                scripts_sync.run(show_popup=True)

            _title, message = show_error.call_args.args
            assert message == "This funscript failed to copy to another version of its video:\n" + str(Path("2D", "AI", "1_sorted", "src", "portrait", "clip.funscript"))


class TestOneVideoSentDownTwoLanes(unittest.TestCase):
    AI = Path("2D", "AI")

    def test_its_script_goes_to_the_copy_in_the_lane_it_arrived_with(self):
        with workspace_temp_dir() as root:
            video_root, script_root = root / "videos", root / "scripts"
            arrived = script_root / self.AI / "0_inbox" / "lane_a" / "clip.funscript"
            _write(video_root / self.AI / "1_sorted" / "lane_a" / "landscape" / "clip.mp4",
                   video_root / self.AI / "1_sorted" / "lane_b" / "landscape" / "clip.mp4",
                   arrived)

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            assert result.ambiguous == 0
            assert result.moved == 1
            assert not arrived.exists()
            assert (script_root / self.AI / "1_sorted" / "lane_a" / "landscape" / "clip.funscript").is_file()

    def test_the_script_its_upscale_was_given_stays_with_that_lanes_upscale(self):
        with workspace_temp_dir() as root:
            video_root, script_root = root / "videos", root / "scripts"
            upscaled = Path("kino", "2D", "AI", "landscape")
            given = script_root / upscaled / "lane_a" / "clip_topaz.funscript"
            _write(video_root / upscaled / "lane_a" / "clip_topaz.mp4",
                   video_root / upscaled / "lane_b" / "clip_topaz.mp4",
                   given)

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            assert result.ambiguous == 0
            assert result.already_aligned == 1
            assert given.is_file()

    def test_the_script_of_an_upscale_sent_to_kinos_trash_stays_where_the_upscale_comes_back_to(self):
        with workspace_temp_dir() as root:
            video_root, script_root = root / "videos", root / "scripts"
            given = script_root / "kino" / self.AI / "portrait" / "lane_a" / "clip_topaz.funscript"
            _write(video_root / self.AI / "1_sorted" / "lane_a" / "portrait" / "clip.mp4",
                   video_root / "kino" / "trash" / "clip_topaz__dup1.mp4",
                   given)

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            assert result.unmatched_paths == []
            assert result.already_aligned == 1
            assert given.is_file()

    def test_a_script_from_a_lane_holding_neither_copy_still_waits_for_a_person(self):
        with workspace_temp_dir() as root:
            video_root, script_root = root / "videos", root / "scripts"
            arrived = script_root / self.AI / "0_inbox" / "lane_c" / "clip.funscript"
            _write(video_root / self.AI / "1_sorted" / "lane_a" / "landscape" / "clip.mp4",
                   video_root / self.AI / "1_sorted" / "lane_b" / "landscape" / "clip.mp4",
                   arrived)

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            assert result.ambiguous == 1
            assert arrived.is_file()


class TestFollowRetiredVideos(unittest.TestCase):
    def _tree(self, root):
        video_root = root / "videos"
        script_root = root / "scripts"
        archive_root = root / "archive"
        for path in (video_root, script_root, archive_root):
            path.mkdir(parents=True, exist_ok=True)
        return video_root, script_root, archive_root

    def test_orphan_script_rehomes_to_surviving_upscaled_version(self):
        with workspace_temp_dir() as root:
            video_root, script_root, archive_root = self._tree(root)
            version = video_root / "2D" / "non_AI" / "studio" / "3 done" / "processed" / "scene one_apo8_iris2.mp4"
            archived = archive_root / "2D" / "non_AI" / "studio" / "2 retired" / "scene one.mp4"
            orphan = script_root / "2D" / "non_AI" / "studio" / "2 retired" / "scene one.funscript"
            for path in (version, archived):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"video")
            orphan.parent.mkdir(parents=True, exist_ok=True)
            orphan.write_text('{"actions":[1]}', encoding="utf-8")

            with library_overrides(video_root, script_root,
                                    NONAI_RETIRED_ROOT=archive_root):
                result = scripts_sync.run()

            rehomed = script_root / "2D" / "non_AI" / "studio" / "3 done" / "processed" / "scene one_apo8_iris2.funscript"
            assert result.ok
            assert result.rehomed_to_variants == 1
            assert result.followed_to_archive == 1
            assert not orphan.exists()
            assert rehomed.read_text(encoding="utf-8") == '{"actions":[1]}'
            assert archived.with_suffix(".funscript").read_text(encoding="utf-8") == '{"actions":[1]}'

    def test_orphan_follows_archive_when_version_already_scripted(self):
        with workspace_temp_dir() as root:
            video_root, script_root, archive_root = self._tree(root)
            version = video_root / "2D" / "non_AI" / "studio" / "3 done" / "processed" / "scene one_apo8_iris2.mp4"
            version_script = script_root / "2D" / "non_AI" / "studio" / "3 done" / "processed" / "scene one_apo8_iris2.funscript"
            archived = archive_root / "2D" / "non_AI" / "studio" / "2 retired" / "scene one.mp4"
            orphan = script_root / "2D" / "non_AI" / "studio" / "2 retired" / "scene one.funscript"
            for path in (version, archived):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"video")
            version_script.parent.mkdir(parents=True, exist_ok=True)
            version_script.write_text('{"actions":[7]}', encoding="utf-8")
            orphan.parent.mkdir(parents=True, exist_ok=True)
            orphan.write_text('{"actions":[1]}', encoding="utf-8")

            with library_overrides(video_root, script_root,
                                    NONAI_RETIRED_ROOT=archive_root):
                result = scripts_sync.run()

            assert result.rehomed_to_variants == 0
            assert result.followed_to_archive == 1
            assert version_script.read_text(encoding="utf-8") == '{"actions":[7]}'
            assert not orphan.exists()

    def test_a_script_follows_a_video_someone_archived_by_hand_rather_than_failing_every_run(self):
        with workspace_temp_dir() as root:
            video_root, script_root, archive_root = self._tree(root)
            archived_video = archive_root / "2D" / "non_AI" / "studio" / "2 retired" / "scene one.mp4"
            script_path = script_root / "2D" / "non_AI" / "studio" / "2 retired" / "scene one.funscript"
            archived_video.parent.mkdir(parents=True, exist_ok=True)
            script_path.parent.mkdir(parents=True, exist_ok=True)
            archived_video.write_bytes(b"video")
            script_path.write_text('{"actions":[1]}', encoding="utf-8")

            with library_overrides(video_root, script_root,
                                    NONAI_RETIRED_ROOT=archive_root):
                result = scripts_sync.run()

            followed = archived_video.with_suffix(".funscript")
            assert result.ok
            assert result.unmatched == 0
            assert result.followed_to_archive == 1
            assert not script_path.exists()
            assert followed.read_text(encoding="utf-8") == '{"actions":[1]}'

    def test_discards_the_identical_duplicate_left_under_another_folder(self):
        with workspace_temp_dir() as root:
            video_root, script_root, archive_root = self._tree(root)
            archived_video = archive_root / "2D" / "non_AI" / "studio" / "2 retired" / "scene one.mp4"
            first = script_root / "2D" / "non_AI" / "studio" / "1 to do" / "scene one.funscript"
            second = script_root / "2D" / "non_AI" / "studio" / "2 retired" / "scene one.funscript"
            archived_video.parent.mkdir(parents=True, exist_ok=True)
            archived_video.write_bytes(b"video")
            for path in (first, second):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('{"actions":[1]}', encoding="utf-8")

            with library_overrides(video_root, script_root,
                                    NONAI_RETIRED_ROOT=archive_root):
                result = scripts_sync.run()

            assert result.ok
            assert result.followed_to_archive == 1
            assert result.discarded_duplicates == 1
            assert not first.exists()
            assert not second.exists()
            assert archived_video.with_suffix(".funscript").exists()

    def test_keeps_a_differing_duplicate_and_calls_it_a_collision(self):
        with workspace_temp_dir() as root:
            video_root, script_root, archive_root = self._tree(root)
            archived_video = archive_root / "2D" / "non_AI" / "studio" / "2 retired" / "scene one.mp4"
            archived_script = archived_video.with_suffix(".funscript")
            script_path = script_root / "2D" / "non_AI" / "studio" / "1 to do" / "scene one.funscript"
            archived_video.parent.mkdir(parents=True, exist_ok=True)
            archived_video.write_bytes(b"video")
            archived_script.write_text('{"actions":[9]}', encoding="utf-8")
            script_path.parent.mkdir(parents=True, exist_ok=True)
            script_path.write_text('{"actions":[1]}', encoding="utf-8")

            with library_overrides(video_root, script_root,
                                    NONAI_RETIRED_ROOT=archive_root):
                result = scripts_sync.run()

            assert not result.ok
            assert result.collisions == 1
            assert result.collision_paths == [str(Path("2D", "non_AI", "studio", "1 to do", "scene one.funscript"))]
            assert result.followed_to_archive == 0
            assert script_path.exists()
            assert archived_script.read_text(encoding="utf-8") == '{"actions":[9]}'

    def test_a_script_two_archived_videos_share_a_name_with_waits_for_a_person(self):
        with workspace_temp_dir() as root:
            video_root, script_root, archive_root = self._tree(root)
            script_path = script_root / "2D" / "non_AI" / "studio" / "scene one.funscript"
            script_path.parent.mkdir(parents=True, exist_ok=True)
            script_path.write_text("{}", encoding="utf-8")
            for bucket in ("alpha", "beta"):
                video = archive_root / bucket / "scene one.mp4"
                video.parent.mkdir(parents=True, exist_ok=True)
                video.write_bytes(b"video")

            with library_overrides(video_root, script_root,
                                    NONAI_RETIRED_ROOT=archive_root):
                result = scripts_sync.run()

            assert result.unmatched == 1
            assert result.followed_to_archive == 0
            assert (root / "unmatched_scripts" / "scene one.funscript").exists()

    def test_a_failed_move_leaves_the_script_unmatched_rather_than_crashing(self):
        with workspace_temp_dir() as root:
            video_root, script_root, archive_root = self._tree(root)
            archived_video = archive_root / "scene one.mp4"
            script_path = script_root / "2D" / "non_AI" / "studio" / "scene one.funscript"
            archived_video.write_bytes(b"video")
            script_path.parent.mkdir(parents=True, exist_ok=True)
            script_path.write_text("{}", encoding="utf-8")

            with library_overrides(video_root, script_root,
                                    NONAI_RETIRED_ROOT=archive_root), patch("tasks.scripts_sync.shutil.move", side_effect=OSError("denied")):
                result = scripts_sync.run()

            assert not result.ok
            assert result.unmatched == 1
            assert script_path.exists()

    def test_does_not_walk_the_archive_when_every_script_matched(self):
        with workspace_temp_dir() as root:
            video_root, script_root, archive_root = self._tree(root)
            video_path = video_root / "2D" / "AI" / "clip.mp4"
            script_path = script_root / "2D" / "AI" / "clip.funscript"
            video_path.parent.mkdir(parents=True, exist_ok=True)
            script_path.parent.mkdir(parents=True, exist_ok=True)
            video_path.write_bytes(b"video")
            script_path.write_text("{}", encoding="utf-8")

            with library_overrides(video_root, script_root,
                                    NONAI_RETIRED_ROOT=archive_root), patch("tasks.scripts_sync._index_archived_videos") as index_archived:
                result = scripts_sync.run()

            assert result.already_aligned == 1
            index_archived.assert_not_called()

    def test_with_no_archive_set_the_script_waits_in_unmatched_scripts(self):
        with workspace_temp_dir() as root:
            video_root, script_root, _ = self._tree(root)
            script_path = script_root / "2D" / "non_AI" / "studio" / "scene one.funscript"
            script_path.parent.mkdir(parents=True, exist_ok=True)
            script_path.write_text("{}", encoding="utf-8")

            with library_overrides(video_root, script_root):
                result = scripts_sync.run()

            assert result.unmatched == 1
            assert (root / "unmatched_scripts" / "scene one.funscript").exists()

    def test_an_archive_not_made_yet_on_a_drive_that_is_there_holds_nothing_back(self):
        with workspace_temp_dir() as root:
            video_root, script_root = root / "videos", root / "scripts"
            _write(script_root / "2D" / "non_AI" / "studio" / "scene one.funscript")

            with library_overrides(video_root, script_root, NONAI_RETIRED_ROOT=root / "archive"):
                result = scripts_sync.run()

            assert (result.unmatched, result.not_checked) == (1, 0)
            assert (root / "unmatched_scripts" / "scene one.funscript").exists()

    def test_a_script_matching_no_video_stays_put_with_no_popup_while_the_archive_cannot_be_reached(self):
        with workspace_temp_dir() as root:
            video_root, script_root = root / "videos", root / "scripts"
            archive_root = a_drive_that_is_not_there() / "archive"
            script_path = script_root / "2D" / "non_AI" / "studio" / "2 retired" / "scene one.funscript"
            _write(script_path)

            with (
                library_overrides(video_root, script_root, NONAI_RETIRED_ROOT=archive_root),
                patch("tasks.scripts_sync.show_error") as show_error,
            ):
                result = scripts_sync.run(show_popup=True)

            show_error.assert_not_called()
            assert script_path.exists()
            assert (result.not_checked, result.unreachable) == (1, [str(archive_root)])


class TestScriptsSyncResultSurface(unittest.TestCase):
    def test_the_result_carries_only_what_a_reader_consults(self):
        assert {f.name for f in dataclasses.fields(scripts_sync.ScriptsSyncResult)} == {"moved", "already_aligned", "unmatched", "ambiguous", "collisions", "copied_variants", "ambiguous_variant_groups", "variant_copy_errors", "rehomed_to_variants", "followed_to_archive", "followed_renames", "discarded_duplicates", "not_checked", "unreachable", "unmatched_paths", "ambiguous_paths", "collision_paths", "variant_copy_error_paths"}


class TestAsksTheDiskNoQuestionPerScript(unittest.TestCase):
    def test_many_versions_are_scripted_without_asking_about_any_script_one_by_one(self):
        with workspace_temp_dir() as root:
            video_root, script_root = root / "videos", root / "scripts"
            sorted_folder = Path("2D", "AI", "1_sorted", "src", "portrait")
            enhanced_folder = Path("kino", "2D", "AI", "portrait", "src")
            for number in range(5):
                _write(video_root / sorted_folder / f"clip {number}.mp4",
                       video_root / enhanced_folder / f"clip {number}_topaz.mp4",
                       script_root / sorted_folder / f"clip {number}.funscript")
            asked = []
            real_exists, real_is_file = Path.exists, Path.is_file

            with library_overrides(video_root, script_root), \
                    patch.object(Path, "exists", lambda path, *a, **k: asked.append(path) or real_exists(path, *a, **k)), \
                    patch.object(Path, "is_file", lambda path, *a, **k: asked.append(path) or real_is_file(path, *a, **k)):
                result = scripts_sync.run()

            assert result.copied_variants == 5
            assert not [path for path in asked if path.suffix == ".funscript"]


class TestAVideoRenamedByHand(unittest.TestCase):
    FOLDER = Path("2D", "non_AI", "studio", "full")

    def _library(self, root: Path, durations: dict[str, float]):
        video_root, script_root, metadata = root / "videos", root / "scripts", root / "metadata"
        for name in durations:
            _write(video_root / self.FOLDER / name)
        return video_root, script_root, metadata

    def _record(self, metadata: Path, stem: str, seconds: float, video_id: str) -> Path:
        path = metadata / self.FOLDER / f"{stem}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({VIDEO_BLOCK: {VIDEO_DURATION_FIELD: seconds}, ID_KEY: video_id}),
                        encoding="utf-8")
        return path

    def _run(self, root: Path, durations: dict[str, float]):
        video_root, script_root, metadata = root / "videos", root / "scripts", root / "metadata"
        with library_overrides(video_root, script_root, METADATA_DIR=metadata, VIDEO_SEARCH_ROOT=root):
            return scripts_sync.run(duration=lambda video: durations[video.name])

    def test_its_funscript_and_record_take_its_new_name(self):
        with workspace_temp_dir() as root:
            durations = {"scene renamed.mp4": 1234.5, "something new.mp4": 99.25}
            _, script_root, metadata = self._library(root, durations)
            _write(script_root / self.FOLDER / "scene old.funscript")
            self._record(metadata, "scene old", 1234.5, "made-up-id")

            result = self._run(root, durations)

            assert (script_root / self.FOLDER / "scene renamed.funscript").is_file()
            assert json.loads((metadata / self.FOLDER / "scene renamed.json").read_text(encoding="utf-8"))[ID_KEY] == "made-up-id"
            assert not (metadata / self.FOLDER / "scene old.json").exists()
            assert result.ok
            assert result.unmatched_paths == []

    def test_its_generated_mark_takes_its_new_name_too(self):
        with workspace_temp_dir() as root:
            durations = {"scene renamed.mp4": 1234.5}
            _, script_root, metadata = self._library(root, durations)
            _write(script_root / self.FOLDER / "scene old.funscript",
                   root / "generated" / self.FOLDER / "scene old.generated")
            self._record(metadata, "scene old", 1234.5, "made-up-id")

            self._run(root, durations)

            assert (root / "generated" / self.FOLDER / "scene renamed.generated").is_file()
            assert not (root / "generated" / self.FOLDER / "scene old.generated").exists()

    def test_a_new_video_of_another_length_beside_it_is_not_taken_for_it(self):
        with workspace_temp_dir() as root:
            durations = {"something new.mp4": 99.25}
            _, script_root, metadata = self._library(root, durations)
            _write(script_root / self.FOLDER / "scene old.funscript")
            self._record(metadata, "scene old", 1234.5, "made-up-id")

            result = self._run(root, durations)

            assert result.unmatched_paths == ["scene old.funscript"]
            assert (metadata / self.FOLDER / "scene old.json").is_file()

    def test_two_videos_of_its_length_leave_it_for_a_person(self):
        with workspace_temp_dir() as root:
            durations = {"scene a.mp4": 1234.5, "scene b.mp4": 1234.5}
            _, script_root, metadata = self._library(root, durations)
            _write(script_root / self.FOLDER / "scene old.funscript")
            self._record(metadata, "scene old", 1234.5, "made-up-id")

            result = self._run(root, durations)

            assert result.unmatched_paths == ["scene old.funscript"]

    def test_a_video_that_already_has_its_own_funscript_is_not_taken_for_it(self):
        with workspace_temp_dir() as root:
            durations = {"scene other.mp4": 1234.5}
            _, script_root, metadata = self._library(root, durations)
            _write(script_root / self.FOLDER / "scene old.funscript",
                   script_root / self.FOLDER / "scene other.funscript")
            self._record(metadata, "scene old", 1234.5, "made-up-id")

            result = self._run(root, durations)

            assert result.unmatched_paths == ["scene old.funscript"]

    def test_with_no_record_of_how_long_it_ran_the_funscript_waits_for_a_person(self):
        with workspace_temp_dir() as root:
            durations = {"scene renamed.mp4": 1234.5}
            _, script_root, _ = self._library(root, durations)
            _write(script_root / self.FOLDER / "scene old.funscript")

            result = self._run(root, durations)

            assert result.unmatched_paths == ["scene old.funscript"]
