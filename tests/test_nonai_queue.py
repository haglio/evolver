from __future__ import annotations

import json
import os
import unittest
from collections import Counter
from unittest import mock

from app_support import haglio_settings, library_layout

from tasks import nonai_queue
from tests.gallery_fakes import a_gallery_of, kept_at
from tests.temp_helpers import (
    ORIGINAL,
    make_video,
    non_ai_enhanced,
    non_ai_originals,
    override_config,
    workspace_temp_dir,
)
from tests.temp_helpers import (
    nonai_library_overrides as library_overrides,
)


def queue_files(root, overrides, *, pin_list=None):
    return {
        "skip_list": overrides["NONAI_SKIP_LIST"],
        "pin_list": pin_list or root / "next.txt",
        "watch_stats_file": overrides["FUN_TIME_WATCH_STATS_FILE"],
    }


class TestCollectCandidates(unittest.TestCase):
    def test_finds_the_originals_with_no_enhanced_version_only(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)

            unsorted_video = make_video(non_ai / "lagoon" / "a.mp4")
            flagged_video = make_video(non_ai / "other" / "b.mp4")
            make_video(non_ai / "lagoon" / "done.mp4")
            make_video(non_ai_enhanced(overrides) / "lagoon" / "done_iris2.mp4")

            with override_config(**overrides):
                queued_videos = nonai_queue.collect_queued_videos(**queue_files(root, overrides))

            assert Counter(c.path for c in queued_videos) == Counter([flagged_video, unsorted_video])

    def test_pinned_videos_lead_the_queue_in_the_order_listed(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)
            pins = root / "next.txt"

            make_video(non_ai / "lagoon" / "a.mp4")
            second = make_video(non_ai / "other" / "y.mp4")
            first = make_video(non_ai / "lagoon" / "z.mp4")
            pins.write_text(
                f"{ORIGINAL}lagoon/z.mp4\n{ORIGINAL}other/y.mp4\n", encoding="utf-8"
            )

            with override_config(**overrides):
                queued_videos = nonai_queue.collect_queued_videos(
                    **queue_files(root, overrides, pin_list=pins))

            assert [c.path for c in queued_videos][:2] == [first, second]

    def test_a_pin_is_how_a_video_already_processed_is_asked_for_again_under_newer_settings(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)
            pins = root / "next.txt"

            original = make_video(non_ai / "lagoon" / "scene.mp4")
            make_video(
                non_ai_enhanced(overrides) / "lagoon" / "scene_topaz.mp4"
            )
            pins.write_text(f"{ORIGINAL}lagoon/scene.mp4\n", encoding="utf-8")

            with override_config(**overrides):
                queued_videos = nonai_queue.collect_queued_videos(
                    **queue_files(root, overrides, pin_list=pins))

            assert [c.path for c in queued_videos] == [original]

    def test_excludes_originals_that_already_have_a_processed_version(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)

            make_video(non_ai / "other" / "kina.mp4")
            make_video(non_ai / "other" / "kina_apo8_prob4.mp4")
            make_video(non_ai / "other" / "lily.mp4")
            make_video(non_ai_enhanced(overrides) / "other" / "lily_iris2.mp4")
            fresh = make_video(non_ai / "other" / "fresh.mp4")

            with override_config(**overrides):
                queued_videos = nonai_queue.collect_queued_videos(**queue_files(root, overrides))

            assert [c.path for c in queued_videos] == [fresh]

    def test_excludes_what_the_skip_list_names(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)

            make_video(non_ai / "other" / "hopeless.mp4")
            fresh = make_video(non_ai / "other" / "fresh.mp4")
            overrides["NONAI_SKIP_LIST"].write_text(
                f"{ORIGINAL}other/hopeless.mp4\tfailed twice\n", encoding="utf-8"
            )

            with override_config(**overrides):
                queued_videos = nonai_queue.collect_queued_videos(**queue_files(root, overrides))

            assert [c.path for c in queued_videos] == [fresh]

    def test_counts_kept_under_a_videos_gallery_item_rank_it(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)
            plain = make_video(non_ai / "lagoon" / "a plain one.mp4")
            watched = make_video(non_ai / "lagoon" / "b watched.mp4")
            overrides["FUN_TIME_WATCH_STATS_FILE"].write_text(json.dumps({
                "watched-item": {"completions": 4, "skips": 0, "locks": 1},
            }), encoding="utf-8")
            a_gallery_of(overrides["ORIGENERATOR_DB_PATH"], [kept_at("watched-item", watched)])

            settings = root / "settings.json"
            settings.write_text(json.dumps({"library_root": str(root), "library_reorganized": True}), encoding="utf-8")

            with override_config(**overrides), mock.patch.dict(os.environ, {haglio_settings.SETTINGS_ENV: str(settings)}):
                queued_videos = nonai_queue.collect_queued_videos(**queue_files(root, overrides))

            assert [c.path for c in queued_videos] == [watched, plain]

    def test_watch_scores_outrank_a_funscript_the_librarys_own_only_sign_of_interest(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)

            watched = make_video(non_ai / "lagoon" / "watched.mp4")
            scripted = make_video(non_ai / "lagoon" / "scripted.mp4")
            plain = make_video(non_ai / "lagoon" / "plain.mp4")
            disliked = make_video(non_ai / "lagoon" / "disliked.mp4")
            script = library_layout.funscript_of(scripted)
            script.parent.mkdir(parents=True)
            script.write_text("{}", encoding="utf-8")
            overrides["FUN_TIME_WATCH_STATS_FILE"].write_text(json.dumps({
                str(watched).lower(): {"completions": 4, "skips": 0, "locks": 1},
                str(disliked).lower(): {"completions": 0, "skips": 3, "locks": 0},
            }), encoding="utf-8")

            with override_config(**overrides):
                queued_videos = nonai_queue.collect_queued_videos(**queue_files(root, overrides))

            assert [c.path for c in queued_videos] == [watched, scripted, plain, disliked]

    def test_orders_funscripted_then_the_rest(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)

            plain = make_video(non_ai / "lagoon" / "aaa plain.mp4")
            scripted = make_video(non_ai / "lagoon" / "zzz scripted.mp4")
            script = library_layout.funscript_of(scripted)
            script.parent.mkdir(parents=True)
            script.write_text("{}", encoding="utf-8")

            with override_config(**overrides):
                queued_videos = nonai_queue.collect_queued_videos(**queue_files(root, overrides))

            assert [c.path for c in queued_videos] == [scripted, plain]


class TestManifestEntries(unittest.TestCase):
    def test_a_missing_list_is_empty_rather_than_an_error(self):
        with workspace_temp_dir() as root:
            assert nonai_queue.listed_videos(root / "none.txt") == []

    def test_a_note_past_a_tab_is_the_users_own_and_not_part_of_the_path(self):
        with workspace_temp_dir() as root:
            path = root / "skip.txt"
            path.write_text(
                f"{ORIGINAL}lagoon/a.mp4\tfailed twice\n\n{ORIGINAL}other/b.mp4\n",
                encoding="utf-8",
            )

            assert nonai_queue.listed_videos(path) == [f"{ORIGINAL}lagoon/a.mp4", f"{ORIGINAL}other/b.mp4"]


class TestPinAhead(unittest.TestCase):
    def test_the_videos_lead_the_pin_list_in_the_order_given(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            for name in ("a.mp4", "b.mp4"):
                make_video(non_ai_originals(overrides) / "lagoon" / name)
            pins = root / "next.txt"

            with override_config(**overrides):
                nonai_queue.pin_ahead(pins, [f"{ORIGINAL}lagoon/b.mp4", f"{ORIGINAL}lagoon/a.mp4"])

            assert nonai_queue.listed_videos(pins) == [f"{ORIGINAL}lagoon/b.mp4", f"{ORIGINAL}lagoon/a.mp4"]

    def test_the_pins_already_there_follow_in_their_order_with_their_notes(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            for name in ("a.mp4", "b.mp4", "c.mp4"):
                make_video(non_ai_originals(overrides) / "lagoon" / name)
            pins = root / "next.txt"
            pins.write_text(f"{ORIGINAL}lagoon/a.mp4\tfor the weekend\n"
                            f"{ORIGINAL}lagoon/c.mp4\tredo under v2\n", encoding="utf-8")

            with override_config(**overrides):
                nonai_queue.pin_ahead(pins, [f"{ORIGINAL}lagoon/b.mp4", f"{ORIGINAL}lagoon/c.mp4"])

            assert pins.read_text(encoding="utf-8").splitlines() == [f"{ORIGINAL}lagoon/b.mp4", f"{ORIGINAL}lagoon/c.mp4\tredo under v2", f"{ORIGINAL}lagoon/a.mp4\tfor the weekend"]

    def test_a_pin_whose_video_has_left_is_dropped_before_it_pins_whatever_comes_by_that_name(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")
            pins = root / "next.txt"
            pins.write_text(f"{ORIGINAL}lagoon/done.mp4\n", encoding="utf-8")

            with override_config(**overrides):
                nonai_queue.pin_ahead(pins, [f"{ORIGINAL}lagoon/a.mp4"])

            assert nonai_queue.listed_videos(pins) == [f"{ORIGINAL}lagoon/a.mp4"]


class TestAddToSkipManifest(unittest.TestCase):
    def test_appends_the_relative_path_and_the_reason(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            video = make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")
            skip_list = root / "skip.txt"
            skip_list.write_text(f"{ORIGINAL}other/b.mp4\tearlier\n", encoding="utf-8")

            with override_config(**overrides):
                nonai_queue.add_to_skip_list(skip_list, video, "already tagged")

            assert skip_list.read_text(encoding="utf-8").splitlines() == [f"{ORIGINAL}other/b.mp4\tearlier", f"{ORIGINAL}lagoon/a.mp4\talready tagged"]


if __name__ == "__main__":
    unittest.main()
