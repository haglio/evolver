from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pytest
from app_support.testing import give_the_trash_a_place_in_pcloud

import check_correspondence
from tests.gallery_fakes import a_gallery_of
from tests.temp_helpers import (
    LaneLibrary,
    make_video,
    override_config,
    touch_video,
    workspace_temp_dir,
    write_sidecar,
)
from util import lanes, sidecar, trash_folders

GENAU_SOURCE = "example-loop-clips"


@contextmanager
def _library():
    with workspace_temp_dir() as root:
        lib = LaneLibrary(root)
        with lib.config(genau_source=GENAU_SOURCE, LIBRARY_ROOT=root):
            yield lib


def _sorted(lib: LaneLibrary, source: str, geometry: str, name: str) -> Path:
    return touch_video(lib.sorted_dir / source / geometry / name)


def _kino(lib: LaneLibrary, source: str, geometry: str, name: str) -> Path:
    return touch_video(lib.kino_upscales / geometry / source / name)


def _sent(prompt_id: str, name: str, **columns) -> dict:
    return {"prompt_id": prompt_id,
            "output_files": json.dumps([{"filename": name, "subfolder": "video"}]),
            "genau_exported_at": "2026-01-02 03:04:05", "genau_unsent_at": None,
            "trimmed_from": None, **columns}


def _sent_to_genau(lib: LaneLibrary, name: str, **columns) -> None:
    a_gallery_of(lib.gallery_db, [_sent("made-1", name, **columns)])


def _flick(lib: LaneLibrary, name: str) -> Path:
    return touch_video(lib.genau_flicks / "2D" / "AI" / name)


class TestTheUpscalesName:
    @pytest.mark.parametrize(
        ("sorted_file", "expected"),
        [
            (Path("clip.mp4"), "clip_topaz.mp4"),
            (Path("clip_apo8_gcg5.mp4"), "clip_apo8_gcg5_topaz.mp4"),
            (Path("a.mkv"), "a_topaz.mkv"),
        ],
    )
    def test_appends_topaz_before_extension(self, sorted_file, expected):
        assert check_correspondence.upscale_name(sorted_file) == expected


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

    def test_not_ok_on_a_missing_flick(self):
        result = check_correspondence.CorrespondenceResult(
            sorted_count=0, upscale_count=0, missing_flicks=["loop_topaz.mp4"])
        assert not result.ok


class TestTheKinoLane:
    def test_each_sorted_video_has_its_upscale_in_kinos_folder(self):
        with _library() as lib:
            _sorted(lib, "sourceA", "landscape", "clip-a.mp4")
            _sorted(lib, "sourceB", "portrait", "clip-b_apo8_gcg5.mp4")
            _kino(lib, "sourceA", "landscape", "clip-a_topaz.mp4")
            _kino(lib, "sourceB", "portrait", "clip-b_apo8_gcg5_topaz.mp4")

            result = check_correspondence.run(show_popup=False)

            assert result.ok
            assert (result.sorted_count, result.upscale_count) == (2, 2)

    def test_an_upscale_missing_from_kinos_folder_is_reported_and_can_show_the_popup(self):
        with _library() as lib, patch("util.alert.show_error") as show_error:
            _sorted(lib, "sourceA", "landscape", "clip-a.mp4")
            _kino(lib, "sourceA", "landscape", "clip-b_topaz.mp4")
            _kino(lib, "sourceA", "landscape", "clip-b_topaz_cfr.mp4")

            result = check_correspondence.run(show_popup=True)

            assert not result.ok
            assert len(result.orphan_upscales) == 2
            assert result.orphan_sorted == [str(Path("sourceA") / "landscape" / "clip-a.mp4")]
            show_error.assert_called_once()

    def test_an_upscale_in_kinos_trash_still_counts_as_made(self):
        with _library() as lib:
            _sorted(lib, "sourceA", "landscape", "clip-a.mp4")
            touch_video(lib.trash / "clip-a_topaz.mp4")

            assert check_correspondence.run().ok

    def test_two_upscales_sharing_a_name_are_reported(self):
        with _library() as lib:
            for geometry in ("landscape", "portrait"):
                _sorted(lib, "sourceA", geometry, "clip-a.mp4")
                _kino(lib, "sourceA", geometry, "clip-a_topaz.mp4")

            result = check_correspondence.run(show_popup=False)

            assert not result.ok
            paths = result.duplicates["clip-a_topaz.mp4"]
            assert any("landscape" in p for p in paths)
            assert any("portrait" in p for p in paths)
            assert (result.orphan_upscales, result.orphan_sorted) == ([], [])

    def test_a_partial_upscale_is_not_counted(self):
        with _library() as lib:
            _sorted(lib, "sourceA", "landscape", "clip-a.mp4")
            _kino(lib, "sourceA", "landscape", "clip-a_topaz.mp4")
            _kino(lib, "sourceA", "landscape", "clip-a.partial.deadbeef.mp4")

            result = check_correspondence.run(show_popup=False)

            assert result.ok
            assert result.upscale_count == 1


class TestTheGenauLane:
    def test_a_flick_whose_sorted_copy_was_retired_is_no_orphan(self):
        with _library() as lib:
            _flick(lib, "loop_1_topaz.mp4")

            assert check_correspondence.run().ok

    def test_a_flick_sharing_its_name_with_a_kino_upscale_is_no_duplicate(self):
        with _library() as lib:
            _sorted(lib, "sourceA", "landscape", "clip-a.mp4")
            _kino(lib, "sourceA", "landscape", "clip-a_topaz.mp4")
            _flick(lib, "clip-a_topaz.mp4")

            result = check_correspondence.run()

            assert result.ok
            assert (result.upscale_count, result.upscale_flicks) == (1, 1)

    def test_the_genau_lanes_copies_are_counted_apart_from_the_videos(self):
        with _library() as lib:
            _sorted(lib, "sourceA", "landscape", "clip-a.mp4")
            _kino(lib, "sourceA", "landscape", "clip-a_topaz.mp4")
            _sorted(lib, GENAU_SOURCE, "portrait", "loop_2.mp4")
            _sorted(lib, GENAU_SOURCE, "portrait", "loop_3.mp4")
            _flick(lib, "loop_2_topaz.mp4")
            _flick(lib, "loop_3_topaz.mp4")
            _flick(lib, "loop_4_topaz.mp4")

            result = check_correspondence.run()

            assert ((result.sorted_count, result.sorted_flicks), (result.upscale_count, result.upscale_flicks)) == (
                (1, 2), (1, 3))

    def test_a_flick_in_genaus_folder_and_its_trash_is_a_duplicate_flick(self):
        with _library() as lib:
            _flick(lib, "loop_5_topaz.mp4")
            touch_video(lib.genau_trash / "loop_5_topaz.mp4")

            result = check_correspondence.run()

            assert (list(result.duplicates), list(result.duplicate_flicks)) == ([], ["loop_5_topaz.mp4"])

    def test_a_sorted_flicks_upscale_counts_only_where_genau_plays_it(self):
        with _library() as lib:
            _sorted(lib, GENAU_SOURCE, "landscape", "loop_1.mp4")
            _kino(lib, GENAU_SOURCE, "landscape", "loop_1_topaz.mp4")

            result = check_correspondence.run()

            assert result.orphan_sorted == []
            assert result.orphan_sorted_flicks == [str(Path(GENAU_SOURCE) / "landscape" / "loop_1.mp4")]
            assert result.orphan_upscales == [
                str(Path("videos") / "videos" / "kino" / "2D" / "AI" / "landscape" / GENAU_SOURCE / "loop_1_topaz.mp4")]

    def test_a_flick_sent_to_genau_and_gone_from_genaus_folder_is_reported_by_its_gallery_row(self):
        with _library() as lib:
            _sent_to_genau(lib, "loop_1.mp4")

            result = check_correspondence.run()

            assert not result.ok
            assert result.missing_flicks == [
                str(Path("videos") / "videos" / "genau" / "flicks" / "2D" / "AI" / "loop_1_topaz.mp4")]

    def test_a_flick_there_under_the_name_its_sound_copy_gave_it_is_not_missing(self):
        with _library() as lib:
            _sent_to_genau(lib, "loop_1-audio.mp4")
            _flick(lib, "loop_1-audio_topaz.mp4")

            assert check_correspondence.run().ok

    def test_a_flick_sent_to_genaus_trash_is_not_missing(self):
        with _library() as lib:
            _sent_to_genau(lib, "loop_1.mp4")
            flick = _flick(lib, "loop_1_topaz.mp4")
            flick.replace(touch_video(lanes.in_trash(flick)))

            assert check_correspondence.run().ok

    def test_a_flick_replaced_in_genaus_folder_by_its_cut_is_not_missing(self):
        with _library() as lib:
            a_gallery_of(lib.gallery_db, [
                _sent("made-1", "loop_1.mp4"),
                _sent("cut-1", "loop_2-audio_stroke.mp4", trimmed_from="made-1")])
            _flick(lib, "loop_2-audio_stroke_topaz.mp4")

            assert check_correspondence.run().ok

    def test_a_cut_delivered_under_the_name_of_the_flick_it_was_cut_from_is_not_missing(self):
        with _library() as lib:
            a_gallery_of(lib.gallery_db, [
                _sent("made-1", "loop_1.mp4"),
                _sent("cut-1", "loop_2-audio_stroke.mp4", trimmed_from="made-1")])
            _flick(lib, "loop_1-audio_stroke_topaz.mp4")

            assert check_correspondence.run().ok

    def test_a_flick_and_its_cut_both_gone_from_genaus_folder_are_both_missing(self):
        with _library() as lib:
            a_gallery_of(lib.gallery_db, [
                _sent("made-1", "loop_1.mp4"),
                _sent("cut-1", "loop_2-audio_stroke.mp4", trimmed_from="made-1"),
                _sent("made-3", "loop_3.mp4")])
            _flick(lib, "loop_3_topaz.mp4")

            result = check_correspondence.run()

            delivered = Path("videos") / "videos" / "genau" / "flicks" / "2D" / "AI"
            assert result.missing_flicks == [str(delivered / "loop_1_topaz.mp4"),
                                             str(delivered / "loop_2-audio_stroke_topaz.mp4")]

    def test_a_flick_evolver_deleted_for_good_from_genaus_trash_is_not_missing(self):
        with _library() as lib:
            _sent_to_genau(lib, "loop_1.mp4")
            flick = _flick(lib, "loop_1_topaz.mp4")
            flick.replace(touch_video(lanes.in_trash(flick)))
            [marked] = trash_folders.marked_as(trash_folders.videos_in_trash())

            trash_folders.delete_permanently(marked)

            assert check_correspondence.run().ok

    def test_a_flick_sent_before_it_was_upscaled_is_not_missing(self):
        with _library() as lib:
            _sorted(lib, GENAU_SOURCE, "landscape", "loop_1.mp4")
            _sent_to_genau(lib, "loop_1.mp4")

            result = check_correspondence.run()

            assert result.missing_flicks == []

    def test_a_video_unsent_from_genau_is_not_missing(self):
        with _library() as lib:
            _sent_to_genau(lib, "loop_1.mp4", genau_unsent_at="2026-01-03 04:05:06")

            assert check_correspondence.run().ok

    def test_a_video_never_sent_to_genau_is_not_missing(self):
        with _library() as lib:
            a_gallery_of(lib.gallery_db, [{"prompt_id": "made-1", "output_files": json.dumps(
                [{"filename": "loop_1.mp4"}]), "genau_exported_at": None}])

            assert check_correspondence.run().ok

    def test_an_old_sidecar_left_by_a_flick_no_longer_says_it_is_missing(self):
        with _library() as lib:
            write_sidecar(sidecar.sidecar_path(lib.genau_flicks / "2D" / "AI" / "loop_1_topaz.mp4"),
                          {"video": {"seed": "1"}})

            assert check_correspondence.run().ok

    def test_a_gallery_that_cannot_be_read_reports_no_flick_missing(self):
        with _library() as lib:
            lib.gallery_db.write_bytes(b"not a database, made up for this test")

            result = check_correspondence.run()

            assert result.missing_flicks == []


class TestTheExitCodeAShellOrScheduledTaskReads:
    def test_a_clean_tree_reports_ok_and_exits_zero(self, capsys):
        with _library() as lib:
            _sorted(lib, "sourceA", "landscape", "clip-a.mp4")
            _kino(lib, "sourceA", "landscape", "clip-a_topaz.mp4")

            exit_code = check_correspondence.main()

        out = capsys.readouterr().out
        assert exit_code == 0
        assert "[OK]" in out

    def test_a_mismatched_tree_names_the_unmatched_and_exits_one(self, capsys):
        with _library() as lib:
            _sorted(lib, "sourceA", "landscape", "clip-a.mp4")
            _kino(lib, "sourceA", "landscape", "clip-b_topaz.mp4")

            exit_code = check_correspondence.main()

        out = capsys.readouterr().out
        assert exit_code == 1
        assert "Enhanced videos in Kino's folder: 1" in out
        assert "Enhanced videos without their `1_sorted` video: 1" in out
        assert "clip-b_topaz.mp4" in out
        assert "`1_sorted` videos without their enhanced video: 1" in out
        assert "[FAIL]" in out

    def test_a_missing_flick_is_named_in_the_word_genau_shows(self, capsys):
        with _library() as lib, patch("config.GENAU_FLICK_WORDS", ("loopy", "loopies")):
            _sent_to_genau(lib, "loop_1.mp4")

            check_correspondence.main()

        out = capsys.readouterr().out
        assert "Genau loopies missing from Genau's folder: 1" in out
        assert "Genau flicks" not in out

    def test_the_genau_lanes_copies_are_counted_and_named_apart_in_the_word_genau_shows(self, capsys):
        with _library() as lib, patch("config.GENAU_FLICK_WORDS", ("loopy", "loopies")):
            _sorted(lib, "sourceA", "landscape", "clip-a.mp4")
            _sorted(lib, GENAU_SOURCE, "portrait", "loop_6.mp4")
            _flick(lib, "loop_7_topaz.mp4")
            touch_video(lib.genau_trash / "loop_7_topaz.mp4")

            check_correspondence.main()

        out = capsys.readouterr().out
        assert [line for line in out.splitlines() if "loop" in line and ".mp4" not in line] == [
            "Evolver found `1_sorted` and enhanced videos or loopies that do not match.",
            "`1_sorted` loopies: 1",
            "Enhanced loopies in Genau's folder: 2",
            "`1_sorted` loopies without their enhanced loopy: 1",
            "Enhanced loopy names in more than one place: 1",
        ]


def test_in_a_reorganized_library_an_enhanced_version_without_its_original_and_an_original_still_waiting_are_named(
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
        result = check_correspondence.run(reorganized_items=items)

    def in_the(stage: str, place: str, name: str) -> str:
        return str(Path("items", stage, place, name))

    assert result.orphan_upscales == [in_the("enhanced", from_a_site, "video two_topaz.mp4")]
    assert result.orphan_sorted == [in_the("originals", from_a_site, "video three.mp4")]
    assert result.orphan_sorted_flicks == [in_the("originals", cut, "flick two.mp4")]
    assert result.duplicates == {"video one_topaz.mp4": [in_the("enhanced", from_a_site, "video one_topaz.mp4"),
                                                         in_the("trash", from_a_site, "video one_topaz.mp4")]}
    assert (result.sorted_count, result.upscale_count, result.sorted_flicks, result.upscale_flicks) == (2, 3, 2, 1)


def test_in_a_reorganized_library_a_video_deleted_with_its_enhanced_version_matches(tmp_path):
    deleted = "videos/2D/portrait/AI/origenerator/other"
    items = tmp_path / "items"
    make_video(items / "trash" / deleted / "video one.mp4")
    make_video(items / "trash" / deleted / "video one_topaz.mp4")

    with override_config(LIBRARY_ROOT=tmp_path, GENAU_SOURCE="example-loop-clips"):
        result = check_correspondence.run(reorganized_items=items)

    assert (result.ok, result.upscale_count) == (True, 1)


def test_in_a_reorganized_library_an_enhanced_flick_outlives_its_original(tmp_path):
    items = tmp_path / "items"
    make_video(items / "enhanced/flicks/2D/portrait/AI/origenerator/other/loop one_topaz.mp4")
    make_video(items / "enhanced/flicks/2D/landscape/non_AI/genaumacher/other/Jane Doe_topaz.mp4")

    with override_config(LIBRARY_ROOT=tmp_path, GENAU_SOURCE="example-loop-clips"):
        result = check_correspondence.run(reorganized_items=items)

    assert (result.ok, result.upscale_flicks) == (True, 2)


def test_in_a_reorganized_library_an_original_named_like_a_processed_video_has_its_enhanced_version_found(
        tmp_path):
    from_a_site = "videos/2D/landscape/AI/external_site/a_site"
    items = tmp_path / "items"
    make_video(items / "originals" / from_a_site / "video one_apo8_iris2.mp4")
    make_video(items / "enhanced" / from_a_site / "video one_apo8_iris2_topaz.mp4")

    with override_config(LIBRARY_ROOT=tmp_path, GENAU_SOURCE="example-loop-clips"):
        result = check_correspondence.run(reorganized_items=items)

    assert (result.ok, result.sorted_count, result.upscale_count) == (True, 1, 1)


def test_a_flick_whose_enhanced_version_waits_in_the_trash_in_pcloud_is_not_missing_it(tmp_path, monkeypatch):
    cut = "flicks/2D/landscape/non_AI/genaumacher/other"
    make_video(tmp_path / "items/originals" / cut / "flick one.mp4")
    in_pcloud = give_the_trash_a_place_in_pcloud(tmp_path, monkeypatch)
    make_video(in_pcloud / "items/trash" / cut / "flick one_topaz.mp4")

    with override_config(LIBRARY_ROOT=tmp_path, GENAU_SOURCE="example-loop-clips"):
        result = check_correspondence.run(reorganized_items=tmp_path / "items")

    assert (result.orphan_sorted_flicks, result.upscale_flicks) == ([], 1)
