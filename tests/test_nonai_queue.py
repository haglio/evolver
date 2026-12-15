from __future__ import annotations

import json
import os
import unittest
from collections import Counter
from unittest import mock

from app_support import haglio_settings

from tasks import nonai_queue
from tests.temp_helpers import (
    make_video,
    override_config,
    workspace_temp_dir,
    write_sidecar,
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
    def test_finds_unprocessed_videos_in_triage_dirs_only(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = overrides["NON_AI_DIR"]

            unsorted_video = make_video(non_ai / "lagoon" / "0 unsorted" / "a.mp4")
            flagged_video = make_video(non_ai / "other" / "1 could use work" / "b.mp4")
            make_video(non_ai / "lagoon" / "2 do not need work" / "retired.mp4")
            make_video(non_ai / "lagoon" / "3_good_to_go" / "processed" / "done_iris2.mp4")

            with override_config(**overrides):
                queued_videos = nonai_queue.collect_queued_videos(**queue_files(root, overrides))

            assert Counter(c.path for c in queued_videos) == Counter([flagged_video, unsorted_video])

    def test_a_video_still_to_be_trimmed_by_hand_is_kept_from_an_encode_that_would_bake_it_in(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = overrides["NON_AI_DIR"]

            ready = make_video(non_ai / "lagoon" / "1 could use work" / "ready.mp4")
            make_video(
                non_ai / "lagoon" / "1 could use work"
                / "1_originals_needing_trimming" / "not yet.mp4"
            )

            with override_config(**overrides):
                queued_videos = nonai_queue.collect_queued_videos(**queue_files(root, overrides))

            assert [c.path for c in queued_videos] == [ready]

    def test_finds_videos_in_a_triage_dirs_upscale_ready_substages(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = overrides["NON_AI_DIR"]
            work = non_ai / "lagoon" / "1 could use work"

            good = make_video(
                work / "2_originals_good_trimwise_but_need_enhancing" / "good.mp4"
            )
            trimmed = make_video(
                work / "3_trimmed_from_originals_but_still_need_enhancing" / "trimmed.mp4"
            )
            make_video(work / "1_originals_needing_trimming" / "not yet.mp4")

            with override_config(**overrides):
                queued_videos = nonai_queue.collect_queued_videos(**queue_files(root, overrides))

            assert sorted(c.path for c in queued_videos) == [good, trimmed]

    def test_pinned_videos_lead_the_queue_in_the_order_listed(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = overrides["NON_AI_DIR"]
            pins = root / "next.txt"

            make_video(non_ai / "lagoon" / "1 could use work" / "a.mp4")
            second = make_video(non_ai / "other" / "0 unsorted" / "y.mp4")
            first = make_video(non_ai / "lagoon" / "0 unsorted" / "z.mp4")
            pins.write_text(
                "lagoon/0 unsorted/z.mp4\nother/0 unsorted/y.mp4\n", encoding="utf-8"
            )

            with override_config(**overrides):
                queued_videos = nonai_queue.collect_queued_videos(
                    **queue_files(root, overrides, pin_list=pins))

            assert [c.path for c in queued_videos][:2] == [first, second]

    def test_a_pin_is_how_a_video_already_processed_is_asked_for_again_under_newer_settings(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = overrides["NON_AI_DIR"]
            pins = root / "next.txt"

            original = make_video(non_ai / "lagoon" / "1 could use work" / "scene.mp4")
            make_video(
                non_ai / "lagoon" / "3_good_to_go" / "processed" / "scene_topaz.mp4"
            )
            pins.write_text("lagoon/1 could use work/scene.mp4\n", encoding="utf-8")

            with override_config(**overrides):
                queued_videos = nonai_queue.collect_queued_videos(
                    **queue_files(root, overrides, pin_list=pins))

            assert [c.path for c in queued_videos] == [original]

    def test_excludes_originals_that_already_have_a_processed_version(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = overrides["NON_AI_DIR"]

            make_video(non_ai / "other" / "0 unsorted" / "kina.mp4")
            make_video(non_ai / "other" / "0 unsorted" / "kina_apo8_prob4.mp4")
            make_video(non_ai / "other" / "0 unsorted" / "lily.mp4")
            make_video(non_ai / "other" / "3 good to go" / "processed" / "lily_iris2.mp4")
            fresh = make_video(non_ai / "other" / "0 unsorted" / "fresh.mp4")

            with override_config(**overrides):
                queued_videos = nonai_queue.collect_queued_videos(**queue_files(root, overrides))

            assert [c.path for c in queued_videos] == [fresh]

    def test_excludes_what_the_skip_list_names(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = overrides["NON_AI_DIR"]

            make_video(non_ai / "other" / "0 unsorted" / "hopeless.mp4")
            fresh = make_video(non_ai / "other" / "0 unsorted" / "fresh.mp4")
            overrides["NONAI_SKIP_LIST"].write_text(
                "other/0 unsorted/hopeless.mp4\tfailed twice\n", encoding="utf-8"
            )

            with override_config(**overrides):
                queued_videos = nonai_queue.collect_queued_videos(**queue_files(root, overrides))

            assert [c.path for c in queued_videos] == [fresh]

    def test_counts_kept_under_a_videos_id_rank_it(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = overrides["NON_AI_DIR"]
            plain = make_video(non_ai / "lagoon" / "0 unsorted" / "a plain one.mp4")
            watched = make_video(non_ai / "lagoon" / "0 unsorted" / "b watched.mp4")
            overrides["FUN_TIME_WATCH_STATS_FILE"].write_text(json.dumps({
                "id-of-the-watched-one": {"completions": 4, "skips": 0, "locks": 1},
            }), encoding="utf-8")
            write_sidecar(overrides["METADATA_DIR"] / "2D" / "non_AI" / "lagoon" / "0 unsorted" / "b watched.json",
                          {"id": "id-of-the-watched-one"})

            settings = root / "settings.json"
            settings.write_text(json.dumps({"library_root": str(root), "library_reorganized": True}), encoding="utf-8")

            with override_config(**overrides), mock.patch.dict(os.environ, {haglio_settings.SETTINGS_ENV: str(settings)}):
                queued_videos = nonai_queue.collect_queued_videos(**queue_files(root, overrides))

            assert [c.path for c in queued_videos] == [watched, plain]

    def test_watch_scores_outrank_a_funscript_the_librarys_own_only_sign_of_interest(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = overrides["NON_AI_DIR"]

            watched = make_video(non_ai / "lagoon" / "0 unsorted" / "watched.mp4")
            scripted = make_video(non_ai / "lagoon" / "0 unsorted" / "scripted.mp4")
            plain = make_video(non_ai / "lagoon" / "0 unsorted" / "plain.mp4")
            disliked = make_video(non_ai / "lagoon" / "0 unsorted" / "disliked.mp4")
            script = (overrides["SCRIPT_LIBRARY_DIR"] / "2D" / "non_AI" / "lagoon"
                      / "0 unsorted" / "scripted.funscript")
            script.parent.mkdir(parents=True)
            script.write_text("{}", encoding="utf-8")
            overrides["FUN_TIME_WATCH_STATS_FILE"].write_text(json.dumps({
                str(watched).lower(): {"completions": 4, "skips": 0, "locks": 1},
                str(disliked).lower(): {"completions": 0, "skips": 3, "locks": 0},
            }), encoding="utf-8")

            with override_config(**overrides):
                queued_videos = nonai_queue.collect_queued_videos(**queue_files(root, overrides))

            assert [c.path for c in queued_videos] == [watched, scripted, plain, disliked]

    def test_orders_flagged_then_funscripted_then_the_rest(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = overrides["NON_AI_DIR"]

            plain = make_video(non_ai / "lagoon" / "0 unsorted" / "aaa plain.mp4")
            scripted = make_video(non_ai / "lagoon" / "0 unsorted" / "zzz scripted.mp4")
            flagged = make_video(non_ai / "lagoon" / "1 could use work" / "flagged.mp4")
            script = (overrides["SCRIPT_LIBRARY_DIR"] / "2D" / "non_AI" / "lagoon"
                      / "0 unsorted" / "zzz scripted.funscript")
            script.parent.mkdir(parents=True)
            script.write_text("{}", encoding="utf-8")

            with override_config(**overrides):
                queued_videos = nonai_queue.collect_queued_videos(**queue_files(root, overrides))

            assert [c.path for c in queued_videos] == [flagged, scripted, plain]


class TestManifestEntries(unittest.TestCase):
    def test_a_missing_list_is_empty_rather_than_an_error(self):
        with workspace_temp_dir() as root:
            assert nonai_queue.listed_videos(root / "none.txt") == []

    def test_a_note_past_a_tab_is_the_users_own_and_not_part_of_the_path(self):
        with workspace_temp_dir() as root:
            path = root / "skip.txt"
            path.write_text(
                "lagoon/0 unsorted/a.mp4\tfailed twice\n\nother/0 unsorted/b.mp4\n",
                encoding="utf-8",
            )

            assert nonai_queue.listed_videos(path) == ["lagoon/0 unsorted/a.mp4", "other/0 unsorted/b.mp4"]


class TestPinAhead(unittest.TestCase):
    def test_the_videos_lead_the_pin_list_in_the_order_given(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            for name in ("a.mp4", "b.mp4"):
                make_video(overrides["NON_AI_DIR"] / "lagoon" / "0 unsorted" / name)
            pins = root / "next.txt"

            with override_config(**overrides):
                nonai_queue.pin_ahead(pins, ["lagoon/0 unsorted/b.mp4", "lagoon/0 unsorted/a.mp4"])

            assert nonai_queue.listed_videos(pins) == ["lagoon/0 unsorted/b.mp4", "lagoon/0 unsorted/a.mp4"]

    def test_the_pins_already_there_follow_in_their_order_with_their_notes(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            for name in ("a.mp4", "b.mp4", "c.mp4"):
                make_video(overrides["NON_AI_DIR"] / "lagoon" / "0 unsorted" / name)
            pins = root / "next.txt"
            pins.write_text("lagoon/0 unsorted/a.mp4\tfor the weekend\n"
                            "lagoon/0 unsorted/c.mp4\tredo under v2\n", encoding="utf-8")

            with override_config(**overrides):
                nonai_queue.pin_ahead(pins, ["lagoon/0 unsorted/b.mp4", "lagoon/0 unsorted/c.mp4"])

            assert pins.read_text(encoding="utf-8").splitlines() == ["lagoon/0 unsorted/b.mp4", "lagoon/0 unsorted/c.mp4\tredo under v2", "lagoon/0 unsorted/a.mp4\tfor the weekend"]

    def test_a_pin_whose_video_has_left_is_dropped_before_it_pins_whatever_comes_by_that_name(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            make_video(overrides["NON_AI_DIR"] / "lagoon" / "0 unsorted" / "a.mp4")
            pins = root / "next.txt"
            pins.write_text("lagoon/0 unsorted/done.mp4\n", encoding="utf-8")

            with override_config(**overrides):
                nonai_queue.pin_ahead(pins, ["lagoon/0 unsorted/a.mp4"])

            assert nonai_queue.listed_videos(pins) == ["lagoon/0 unsorted/a.mp4"]


class TestAddToSkipManifest(unittest.TestCase):
    def test_appends_the_relative_path_and_the_reason(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            video = make_video(overrides["NON_AI_DIR"] / "lagoon" / "0 unsorted" / "a.mp4")
            skip_list = root / "skip.txt"
            skip_list.write_text("other/0 unsorted/b.mp4\tearlier\n", encoding="utf-8")

            with override_config(**overrides):
                nonai_queue.add_to_skip_list(skip_list, video, "already tagged")

            assert skip_list.read_text(encoding="utf-8").splitlines() == ["other/0 unsorted/b.mp4\tearlier", "lagoon/0 unsorted/a.mp4\talready tagged"]


if __name__ == "__main__":
    unittest.main()
