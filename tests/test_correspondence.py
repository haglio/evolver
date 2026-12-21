from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from app_support.testing import give_the_trash_a_place_in_pcloud

import check_correspondence
from tests.temp_helpers import ReorganizedLibrary, make_video, override_config, workspace_temp_dir

FROM_A_SITE = "videos/2D/landscape/AI/external_site/a_site"
FROM_A_SITE_IN_PORTRAIT = "videos/2D/portrait/AI/external_site/a_site"
CUT = "flicks/2D/landscape/non_AI/genaumacher/other"


@contextmanager
def _library():
    with workspace_temp_dir() as root:
        lib = ReorganizedLibrary(root)
        with lib.config():
            yield lib


class TestCorrespondenceResult:
    def test_ok_with_nothing_unmatched(self):
        assert check_correspondence.CorrespondenceResult(sorted_count=5, upscale_count=7).ok

    def test_not_ok_on_an_upscale_without_its_sorted_video(self):
        result = check_correspondence.CorrespondenceResult(
            sorted_count=1, upscale_count=1, orphan_upscales=["stray.mp4"])
        assert not result.ok

    def test_not_ok_on_duplicates(self):
        result = check_correspondence.CorrespondenceResult(
            sorted_count=2, upscale_count=2, duplicates={"clip_topaz.mp4": ["a", "b"]})
        assert not result.ok


class TestWhatTheCheckFinds:
    def test_an_enhanced_video_without_its_original_is_reported_and_can_show_the_popup(self):
        with _library() as lib, patch("util.alert.show_error") as show_error:
            lib.filed("originals", FROM_A_SITE, "clip-a.mp4")
            lib.filed("enhanced", FROM_A_SITE, "clip-b_topaz.mp4")
            lib.filed("enhanced", FROM_A_SITE, "clip-b_topaz_cfr.mp4")

            result = check_correspondence.run(lib.items, show_popup=True)

            assert not result.ok
            assert len(result.orphan_upscales) == 2
            show_error.assert_called_once()

    def test_two_enhanced_videos_sharing_a_name_are_reported(self):
        with _library() as lib:
            for place in (FROM_A_SITE, FROM_A_SITE_IN_PORTRAIT):
                lib.filed("originals", place, "clip-a.mp4")
                lib.filed("enhanced", place, "clip-a_topaz.mp4")

            result = check_correspondence.run(lib.items)

            assert not result.ok
            paths = result.duplicates["clip-a_topaz.mp4"]
            assert any("landscape" in p for p in paths)
            assert any("portrait" in p for p in paths)
            assert result.orphan_upscales == []

    def test_a_partial_upscale_is_not_counted(self):
        with _library() as lib:
            lib.filed("originals", FROM_A_SITE, "clip-a.mp4")
            lib.filed("enhanced", FROM_A_SITE, "clip-a_topaz.mp4")
            lib.filed("enhanced", FROM_A_SITE, "clip-a.partial.deadbeef.mp4")

            result = check_correspondence.run(lib.items)

            assert result.ok
            assert result.upscale_count == 1


class TestTheExitCodeAShellOrScheduledTaskReads:
    def test_a_clean_tree_reports_ok_and_exits_zero(self, capsys):
        with _library() as lib:
            lib.filed("originals", FROM_A_SITE, "clip-a.mp4")
            lib.filed("enhanced", FROM_A_SITE, "clip-a_topaz.mp4")

            exit_code = check_correspondence.main()

        out = capsys.readouterr().out
        assert exit_code == 0
        assert "[OK]" in out

    def test_a_mismatched_tree_names_the_unmatched_and_exits_one(self, capsys):
        with _library() as lib:
            lib.filed("originals", FROM_A_SITE, "clip-a.mp4")
            lib.filed("enhanced", FROM_A_SITE, "clip-b_topaz.mp4")

            exit_code = check_correspondence.main()

        out = capsys.readouterr().out
        assert exit_code == 1
        assert "Enhanced videos in Kino's folder: 1" in out
        assert "Enhanced videos without their `1_sorted` video: 1" in out
        assert "clip-b_topaz.mp4" in out
        assert "[FAIL]" in out

    def test_the_flicks_are_counted_and_named_apart_in_the_word_genau_shows(self, capsys):
        with _library() as lib, patch("config.GENAU_FLICK_WORDS", ("loopy", "loopies")):
            lib.filed("originals", FROM_A_SITE, "clip-a.mp4")
            lib.filed("originals", CUT, "loop_7.mp4")
            lib.filed("enhanced", CUT, "loop_7_topaz.mp4")
            lib.filed("trash", CUT, "loop_7_topaz.mp4")

            check_correspondence.main()

        out = capsys.readouterr().out
        assert [line for line in out.splitlines() if "loop" in line and ".mp4" not in line] == [
            "Evolver found `1_sorted` and enhanced videos or loopies that do not match.",
            "`1_sorted` loopies: 1",
            "Enhanced loopies in Genau's folder: 2",
            "Enhanced loopy names in more than one place: 1",
        ]


def test_an_enhanced_version_without_its_original_is_named_and_an_original_with_none_is_not(
        tmp_path):
    from_a_site = "videos/2D/portrait/AI/external_site/a_site"
    cut = "flicks/2D/landscape/non_AI/genaumacher/other"
    items = tmp_path / "items"
    make_video(items / "originals" / from_a_site / "video one.mp4")
    make_video(items / "enhanced" / from_a_site / "video one_topaz.mp4")
    make_video(items / "trash" / from_a_site / "video one_topaz.mp4")
    make_video(items / "enhanced" / from_a_site / "video two_topaz.mp4")
    make_video(items / "originals" / from_a_site / "video three.mp4")
    make_video(items / "originals" / cut / "flick one.mov")
    make_video(items / "enhanced" / cut / "flick one_topaz.mp4")
    make_video(items / "originals" / cut / "flick two.mp4")
    make_video(items / "enhanced/videos/2D/landscape/non_AI/full/other/video four_apo8_iris2.mp4")

    with override_config(LIBRARY_ROOT=tmp_path, GENAU_SOURCE="example-loop-clips"):
        result = check_correspondence.run(items)

    def in_the(stage: str, place: str, name: str) -> str:
        return str(Path("items", stage, place, name))

    assert result.orphan_upscales == [in_the("enhanced", from_a_site, "video two_topaz.mp4")]
    assert result.duplicates == {"video one_topaz.mp4": [in_the("enhanced", from_a_site, "video one_topaz.mp4"),
                                                         in_the("trash", from_a_site, "video one_topaz.mp4")]}
    assert (result.sorted_count, result.upscale_count, result.sorted_flicks, result.upscale_flicks) == (2, 3, 2, 1)


def test_a_video_deleted_with_its_enhanced_version_matches(tmp_path):
    deleted = "videos/2D/portrait/AI/origenerator/other"
    items = tmp_path / "items"
    make_video(items / "trash" / deleted / "video one.mp4")
    make_video(items / "trash" / deleted / "video one_topaz.mp4")

    with override_config(LIBRARY_ROOT=tmp_path, GENAU_SOURCE="example-loop-clips"):
        result = check_correspondence.run(items)

    assert (result.ok, result.upscale_count) == (True, 1)


def test_an_enhanced_flick_outlives_its_original(tmp_path):
    items = tmp_path / "items"
    make_video(items / "enhanced/flicks/2D/portrait/AI/origenerator/other/loop one_topaz.mp4")
    make_video(items / "enhanced/flicks/2D/landscape/non_AI/genaumacher/other/Jane Doe_topaz.mp4")

    with override_config(LIBRARY_ROOT=tmp_path, GENAU_SOURCE="example-loop-clips"):
        result = check_correspondence.run(items)

    assert (result.ok, result.upscale_flicks) == (True, 2)


def test_an_original_named_like_a_processed_video_has_its_enhanced_version_found(
        tmp_path):
    from_a_site = "videos/2D/landscape/AI/external_site/a_site"
    items = tmp_path / "items"
    make_video(items / "originals" / from_a_site / "video one_apo8_iris2.mp4")
    make_video(items / "enhanced" / from_a_site / "video one_apo8_iris2_topaz.mp4")

    with override_config(LIBRARY_ROOT=tmp_path, GENAU_SOURCE="example-loop-clips"):
        result = check_correspondence.run(items)

    assert (result.ok, result.sorted_count, result.upscale_count) == (True, 1, 1)


def test_a_flick_whose_enhanced_version_waits_in_the_trash_in_pcloud_is_not_missing_it(tmp_path, monkeypatch):
    cut = "flicks/2D/landscape/non_AI/genaumacher/other"
    make_video(tmp_path / "items/originals" / cut / "flick one.mp4")
    in_pcloud = give_the_trash_a_place_in_pcloud(tmp_path, monkeypatch)
    make_video(in_pcloud / "items/trash" / cut / "flick one_topaz.mp4")

    with override_config(LIBRARY_ROOT=tmp_path, GENAU_SOURCE="example-loop-clips"):
        result = check_correspondence.run(tmp_path / "items")

    assert (result.ok, result.upscale_flicks) == (True, 1)


def test_an_ai_original_never_enhanced_is_no_mismatch(tmp_path):
    made_here = "videos/2D/portrait/AI/origenerator/other"
    items = tmp_path / "items"
    make_video(items / "originals" / made_here / "video one.mp4")
    make_video(items / "originals/flicks/2D/portrait/AI/origenerator/other/loop one.mp4")

    with override_config(LIBRARY_ROOT=tmp_path, GENAU_SOURCE="example-loop-clips"):
        result = check_correspondence.run(items)

    assert (result.ok, result.sorted_count, result.sorted_flicks) == (True, 1, 1)
