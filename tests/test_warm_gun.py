from __future__ import annotations

import json
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from app_support import library_layout
from app_support.flick_folder import flat_flicks_in

import config
from tests.temp_helpers import override_config, touch_video, workspace_temp_dir
from util import lanes, run_reads, warm_gun
from util.warm_gun import Event


@contextmanager
def _genaus_flicks_folder():
    with workspace_temp_dir() as root:
        flicks = root / "genau" / "flicks"
        flat_flicks_in(flicks).mkdir(parents=True)
        with override_config(GENAU_DIR=flicks.parent):
            yield flicks


def _journal(path: Path, lines: list) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join((json.dumps(line) if not isinstance(line, str) else line) + "\n" for line in lines),
        encoding="utf-8",
    )
    return path


class TestReadJournals(unittest.TestCase):
    def test_each_journal_is_read_apart_in_time_order(self):
        with workspace_temp_dir() as root:
            _journal(root / "a.jsonl", [
                {"t": 20, "event": "skip", "path": "1_sorted/provider2/portrait/b.mp4"},
                {"t": 10, "event": "completion", "path": "1_sorted/provider2/portrait/a.mp4"},
            ])
            _journal(root / "b.jsonl", [{"t": 15, "event": "lock", "path": "genau/clips/loop.mp4"}])

            assert warm_gun.read_journals([root]) == {"a.jsonl": [Event(10, "completion", "1_sorted/provider2/portrait/a.mp4"), Event(20, "skip", "1_sorted/provider2/portrait/b.mp4")], "b.jsonl": [Event(15, "lock", "genau/clips/loop.mp4")]}, "each computer uploads its whole file in its own order, so a file is what arrives in time order"

    def test_a_line_twice_in_a_journal_counts_once(self):
        with workspace_temp_dir() as root:
            line = {"t": 10, "event": "completion", "path": "1_sorted/provider2/portrait/a.mp4"}
            _journal(root / "phone.jsonl", [line, line])

            assert len(warm_gun.read_journals([root])["phone.jsonl"]) == 1, "the phone uploads its whole history each time"

    def test_the_same_journal_reached_through_two_folders_is_one_journal(self):
        with workspace_temp_dir() as root:
            line = {"t": 10, "event": "completion", "path": "1_sorted/provider2/portrait/a.mp4"}
            _journal(root / "library" / "phone.jsonl", [line])
            _journal(root / "outbox" / "phone.jsonl", [line])

            assert warm_gun.read_journals([root / "library", root / "outbox"]) == {"phone.jsonl": [Event(10, "completion", "1_sorted/provider2/portrait/a.mp4")]}

    def test_a_line_that_is_not_a_record_is_skipped(self):
        with workspace_temp_dir() as root:
            _journal(root / "a.jsonl", [
                "{not json",
                {"t": "soon", "event": "skip", "path": "x.mp4"},
                {"event": "skip", "path": "x.mp4"},
                {"t": 3, "event": "skip", "path": ""},
                "[1, 2]",
                {"t": 4, "event": "skip", "path": "1_sorted/provider2/portrait/a.mp4"},
            ])

            assert warm_gun.read_journals([root]) == {"a.jsonl": [Event(4, "skip", "1_sorted/provider2/portrait/a.mp4")]}

    def test_no_folder_means_no_journals(self):
        with workspace_temp_dir() as root:
            assert warm_gun.read_journals([root / "absent"]) == {}


class TestLibraryVideo(unittest.TestCase):
    def test_a_sorted_clip_is_the_upscale_fun_time_plays(self):
        with override_config(KINO_DIR=Path("C:/lib/kino")):
            assert warm_gun.library_video("1_sorted/provider2/portrait/clip a.mp4") == Path("C:/lib/kino/2D/AI/portrait/provider2/clip a_topaz.mp4")

    def test_a_non_ai_video_sits_under_the_non_ai_root(self):
        with override_config(NON_AI_DIR=Path("C:/lib/2D/non_AI")):
            assert warm_gun.library_video("non_AI/bucket/scenes/scene one.mp4") == Path("C:/lib/2D/non_AI/bucket/scenes/scene one.mp4")

    def test_a_delivered_flick_sits_in_genaus_folder(self):
        with _genaus_flicks_folder() as flicks:
            assert warm_gun.library_video(r"genau\flicks\flick_topaz.mp4") == flicks / "flick_topaz.mp4"

    def test_a_flick_in_genaus_folders_sits_at_that_place_under_them(self):
        with _genaus_flicks_folder() as flicks:
            assert warm_gun.library_video("genau/flicks/2D/AI/flick_topaz.mp4") == flicks / "2D" / "AI" / "flick_topaz.mp4"

    def test_a_flick_the_phone_files_under_its_own_name_for_genaus_folder_is_found_in_it(self):
        with _genaus_flicks_folder() as flicks:
            assert warm_gun.library_video("genau/clips/2D/AI/flick_topaz.mp4") == flicks / "2D" / "AI" / "flick_topaz.mp4"

    def test_a_flick_the_phone_named_before_genaus_folders_split_is_found_where_it_went(self):
        with _genaus_flicks_folder() as flicks:
            moved = touch_video(flicks / "2D" / "AI" / "flick_topaz.mp4")

            assert warm_gun.library_video("genau/clips/flick_topaz.mp4") == moved

    def test_a_flick_is_nobody_s_while_no_folder_in_genaus_has_their_shape(self):
        with workspace_temp_dir() as root, override_config(GENAU_DIR=root / "genau"):
            assert warm_gun.library_video("genau/clips/2D/AI/flick_topaz.mp4") is None

    def test_an_upscale_another_app_names_by_its_place_under_the_library_is_that_upscale(self):
        with override_config(LIBRARY_ROOT=Path("C:/lib"), KINO_DIR=Path("C:/lib/kino"),
                             GENAU_DIR=Path("C:/lib/no genau here")):
            assert warm_gun.library_video("kino/2D/AI/portrait/provider2/clip a_topaz.mp4") == Path("C:/lib/kino/2D/AI/portrait/provider2/clip a_topaz.mp4")

    def test_an_upscale_the_phone_saw_in_the_retired_outbox_is_that_upscale_in_kinos_folder(self):
        with override_config(LIBRARY_ROOT=Path("C:/lib"), KINO_DIR=Path("C:/lib/kino"),
                             GENAU_DIR=Path("C:/lib/no genau here")):
            assert warm_gun.library_video(
                "videos/videos/2D/AI/2_outbox/upscaled_by_orientation/portrait/provider2/clip a_topaz.mp4"
            ) == Path("C:/lib/kino/2D/AI/portrait/provider2/clip a_topaz.mp4")

    def test_a_flick_the_phone_saw_in_the_retired_outbox_is_that_flick_in_genaus_folder(self):
        with _genaus_flicks_folder():
            assert warm_gun.library_video(
                f"videos/videos/2D/AI/2_outbox/upscaled_by_orientation/portrait/{config.GENAU_SOURCE}/loop_topaz.mp4"
            ) == lanes.genau_delivery_dir() / "loop_topaz.mp4"

    def test_a_lane_this_library_has_no_folder_for_is_nobody_s(self):
        for path in ("VR/finished/scene.mp4", "1_sorted/short.mp4", "genau/audio/track.mp4", "non_AI", ""):
            with self.subTest(path=path):
                assert warm_gun.library_video(path) is None


@contextmanager
def _a_reorganized_library():
    with workspace_temp_dir() as root, override_config(
            LIBRARY_ROOT=root, FILING=library_layout.Filing(root, reorganized=True)):
        yield root


class TestLibraryVideoInAReorganizedLibrary(unittest.TestCase):
    def test_a_path_from_before_the_library_was_reorganized_is_the_video_of_that_name_where_it_is_now(self):
        with _a_reorganized_library() as root:
            touch_video(root / "items/originals/videos/2D/portrait/AI/origenerator/a-model/clip a.mp4")
            enhanced = touch_video(root / "items/enhanced/videos/2D/portrait/AI/origenerator/a-model/clip a_topaz.mp4")
            for named in ("1_sorted/origenerator/portrait/clip a.mp4",
                          "videos/videos/2D/AI/2_outbox/upscaled_by_orientation/portrait/origenerator/clip a_topaz.mp4"):
                with self.subTest(named=named):
                    assert warm_gun.library_video(named) == enhanced

    def test_an_ai_original_the_phone_plays_is_counted_on_the_enhanced_copy_that_holds_its_record(self):
        with _a_reorganized_library() as root:
            played = "items/originals/videos/2D/portrait/AI/external_site/provider2/clip a.mp4"
            touch_video(root / played)

            assert warm_gun.library_video(played) == root.joinpath(
                "items/enhanced/videos/2D/portrait/AI/external_site/provider2/clip a_topaz.mp4")
            assert warm_gun.played_video(played) == root / played

    def test_a_non_ai_original_and_an_enhanced_flick_are_the_items_the_phone_names(self):
        with _a_reorganized_library() as root:
            for named in ("items/originals/videos/2D/landscape/non_AI/full/bucket/scene one.mp4",
                          "items/enhanced/loops/2D/portrait/AI/origenerator/a-model/loop_topaz.mp4"):
                with self.subTest(named=named):
                    item = touch_video(root / named)

                    assert warm_gun.library_video(named) == item

    def test_a_flick_and_a_video_that_share_a_name_are_told_apart_by_where_the_phone_played_them(self):
        with _a_reorganized_library() as root:
            flick = touch_video(root / "items/enhanced/loops/2D/portrait/AI/origenerator/other/clip a_topaz.mp4")
            video = touch_video(root / "items/enhanced/videos/2D/portrait/AI/external_site/provider2/clip a_topaz.mp4")

            assert warm_gun.library_video("1_sorted/provider2/portrait/clip a.mp4") == video
            for named in ("genau/clips/2D/AI/clip a_topaz.mp4", "genau/clips/clip a_topaz.mp4",
                          f"1_sorted/{config.GENAU_SOURCE}/portrait/clip a.mp4",
                          "items/enhanced/loops/2D/portrait/AI/origenerator/a-model/clip a_topaz.mp4"):
                with self.subTest(named=named):
                    assert warm_gun.library_video(named) == flick

    def test_a_name_from_before_the_sound_mark_and_the_trailing_underscore_went_is_the_video_s_name_today(self):
        with _a_reorganized_library() as root:
            folder = root / "items/enhanced/loops/2D/landscape/AI/origenerator/a-model"
            renamed = {"genau/clips/2D/AI/loop_1-audio_topaz.mp4": touch_video(folder / "loop_1_topaz.mp4"),
                       "genau/clips/2D/AI/loop_2-audio_cut_topaz.mp4": touch_video(folder / "loop_2_cut_topaz.mp4"),
                       "1_sorted/origenerator/landscape/loop_3_.mp4": touch_video(folder / "loop_3_topaz.mp4")}

            assert {named: warm_gun.library_video(named) for named in renamed} == renamed

    def test_videos_whose_names_differ_only_by_their_number_are_told_apart(self):
        with _a_reorganized_library() as root:
            folder = root / "items/enhanced/videos/2D/landscape/non_AI/clips/bucket"
            numbered = {f"non_AI/bucket/clips/scene one{number}.mp4":
                        touch_video(folder / f"scene one{number}_apo8_iris2.mp4") for number in ("", " (2)", " (3)")}

            assert {named: warm_gun.library_video(named) for named in numbered} == numbered

    def test_a_non_ai_video_enhanced_or_filed_elsewhere_since_the_phone_played_it_is_the_version_played_today(self):
        with _a_reorganized_library() as root:
            touch_video(root / "items/originals/videos/2D/landscape/non_AI/full/bucket/scene one.mp4")
            enhanced = touch_video(
                root / "items/enhanced/videos/2D/landscape/non_AI/full/bucket/scene one_apo8_iris2.mp4")
            filed_elsewhere = touch_video(root / "items/originals/videos/2D/portrait/non_AI/clips/bucket/scene two.mp4")

            for named, today in (
                    ("non_AI/bucket/full/scene one.mp4", enhanced),
                    ("items/originals/videos/2D/landscape/non_AI/full/bucket/scene one.mp4", enhanced),
                    ("non_AI/bucket/scenes/scene two.mp4", filed_elsewhere),
                    ("items/originals/videos/2D/portrait/non_AI/clips/other/scene two.mp4", filed_elsewhere)):
                with self.subTest(named=named):
                    assert warm_gun.library_video(named) == today

    def test_a_video_in_the_trash_and_a_name_two_videos_share_are_nobody_s(self):
        with _a_reorganized_library() as root:
            touch_video(root / "items/trash/videos/2D/portrait/AI/external_site/provider2/clip a_topaz.mp4")
            for provider in ("provider2", "provider3"):
                touch_video(root / f"items/enhanced/videos/2D/portrait/AI/external_site/{provider}/clip b_topaz.mp4")

            for name in ("clip a", "clip b", "clip c"):
                with self.subTest(name=name):
                    assert warm_gun.library_video(f"1_sorted/provider2/portrait/{name}.mp4") is None

    def test_a_whole_journal_is_resolved_with_one_look_at_the_library(self):
        with _a_reorganized_library() as root, run_reads.one_look(), \
                patch("util.run_reads.videos_in", wraps=run_reads.videos_in) as walks:
            touch_video(root / "items/enhanced/videos/2D/portrait/AI/external_site/provider2/clip 1_topaz.mp4")

            found = [warm_gun.library_video(f"1_sorted/provider2/portrait/clip {n}.mp4") for n in range(5)]

            assert [video is not None for video in found] == [False, True, False, False, False]
            assert walks.call_count == 2, "the originals once and the enhanced once"

    def test_a_path_outside_the_items_tree_is_nobody_s(self):
        with _a_reorganized_library():
            assert warm_gun.library_video("items/originals/videos/clip.mp4") is None
            assert warm_gun.library_video("metadata/originals/videos/2D/portrait/AI/s/p/clip.json") is None


class TestPlayedVideo(unittest.TestCase):
    def test_a_sorted_clip_is_streamed_from_1_sorted_itself(self):
        with override_config(SORTED_DIR=Path("C:/lib/AI/1_sorted")):
            assert warm_gun.played_video("1_sorted/provider2/portrait/clip a.mp4") == Path("C:/lib/AI/1_sorted/provider2/portrait/clip a.mp4")

    def test_every_other_lane_is_played_where_it_is(self):
        with _genaus_flicks_folder() as flicks:
            assert warm_gun.played_video("genau/flicks/flick.mp4") == flicks / "flick.mp4"
        assert warm_gun.played_video("VR/scene.mp4") is None
