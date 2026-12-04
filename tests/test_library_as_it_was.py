from __future__ import annotations

from pathlib import Path

from app_support import library_layout, video_kind

from tests.temp_helpers import LaneLibrary, make_video, write_sidecar
from util import library_as_it_was, library_reorganization
from util.library_as_it_was import AsItWas
from util.library_reorganization import Left, Move


def _as_it_was(root: Path) -> AsItWas:
    lanes = LaneLibrary(root)
    return AsItWas(library=root, non_ai_videos=lanes.library / "2D" / "non_AI", ai_originals=lanes.sorted_dir,
                   ai_enhanced=lanes.library / "kino" / "2D" / "AI", made_by_origenerator="origenerator")


def _recorded(was: AsItWas, video: Path, *, kind: str, shape: str) -> Path:
    record = was.filing.record_of(video)
    write_sidecar(record, {"video": {"type": kind, "orientation": shape}})
    return record


def test_a_non_ai_video_goes_where_its_record_says_with_its_record_and_its_funscript(tmp_path):
    was = _as_it_was(tmp_path)
    video = make_video(was.non_ai_videos / "a source/3_done/video one.mp4")
    record = _recorded(was, video, kind=video_kind.FULL_LENGTH, shape="landscape")
    funscript = make_video(was.filing.script_of(video))

    plan = library_as_it_was.plan_of(was)

    filed = "videos/2D/landscape/non_AI/full/a source"
    assert set(plan.moves) == {
        Move(video, tmp_path / "items/originals" / filed / "video one.mp4", "originals non_AI videos", 5),
        Move(record, tmp_path / "metadata/originals" / filed / "video one.json", "records", record.stat().st_size),
        Move(funscript, tmp_path / "funscripts/non_trash" / filed / "video one.funscript", "funscripts", 5),
    }
    assert plan.left == ()


def test_a_non_ai_video_whose_record_names_no_kind_or_no_shape_stays_and_is_counted(tmp_path):
    was = _as_it_was(tmp_path)
    no_kind, no_shape = (make_video(was.non_ai_videos / "a source" / name) for name in ("one.mp4", "two.mp4"))
    records = [_recorded(was, no_kind, kind="", shape="portrait"),
               _recorded(was, no_shape, kind=video_kind.EXCERPT, shape="")]

    plan = library_as_it_was.plan_of(was)

    assert plan.moves == ()
    assert plan.counts()["left where it is"] == {
        library_as_it_was.ITS_RECORD_NAMES_NO_KIND: 1, library_as_it_was.ITS_RECORD_NAMES_NO_SHAPE: 1,
        library_as_it_was.NOTHING_PLANS_IT: len(records)}


def test_a_sites_ai_video_and_its_enhanced_version_go_under_the_site_and_origenerators_stay_for_it(tmp_path):
    was = _as_it_was(tmp_path)
    original = make_video(was.ai_originals / "a site/portrait/video one.mp4")
    enhanced = make_video(was.ai_enhanced / "portrait/a site/video one_topaz.mp4")
    origenerators = make_video(was.ai_originals / "origenerator/portrait/made_00001.mp4")

    plan = library_as_it_was.plan_of(was)

    filed = "videos/2D/portrait/AI/external_site/a site"
    assert set(plan.moves) == {
        Move(original, tmp_path / "items/originals" / filed / "video one.mp4", "originals AI videos", 5),
        Move(enhanced, tmp_path / "items/enhanced" / filed / "video one_topaz.mp4", "enhanced AI videos", 5)}
    assert plan.left == (Left(origenerators, library_as_it_was.ORIGENERATORS_TO_PLACE),)


def test_an_enhanced_non_ai_video_goes_among_the_enhanced_and_the_one_funscript_of_the_pair_moves_once(tmp_path):
    was = _as_it_was(tmp_path)
    original = make_video(was.non_ai_videos / "a source/2_retired/video one.mp4")
    enhanced = make_video(was.non_ai_videos / "a source/3_done/processed/video one_apo8_iris2.mp4")
    for video in (original, enhanced):
        _recorded(was, video, kind=video_kind.EXCERPT, shape="portrait")
    funscript = make_video(was.filing.script_of(original))

    plan = library_as_it_was.plan_of(was)

    filed = "videos/2D/portrait/non_AI/clips/a source"
    assert {move.home for move in plan.moves if move.kind != "records"} == {
        tmp_path / "items/originals" / filed / "video one.mp4",
        tmp_path / "items/enhanced" / filed / "video one_apo8_iris2.mp4",
        tmp_path / "funscripts/non_trash" / filed / "video one.funscript"}
    assert [move.source for move in plan.moves if move.kind == "funscripts"] == [funscript]
    assert plan.left == ()


def test_a_made_up_library_moves_whole_and_nothing_is_left_in_the_folders_it_had(tmp_path):
    was = _as_it_was(tmp_path / "library")
    full = make_video(was.non_ai_videos / "a source/video one.mp4")
    clip = make_video(was.non_ai_videos / "another source/3_done/processed/video two_apo8_iris2.mp4")
    _recorded(was, full, kind=video_kind.FULL_LENGTH, shape="landscape")
    _recorded(was, clip, kind=video_kind.EXCERPT, shape="portrait")
    make_video(was.filing.script_of(full))
    make_video(was.ai_originals / "a site/landscape/video three.mp4")
    make_video(was.ai_enhanced / "landscape/a site/video three_topaz.mp4")
    there_before = sorted((file.name, file.stat().st_size) for file in (tmp_path / "library").rglob("*") if file.is_file())

    unproved = library_reorganization.moved_and_proved(tmp_path / "plan.json", lambda: library_as_it_was.plan_of(was))

    library = tmp_path / "library"
    assert unproved == []
    assert [file for file in (library / "videos").rglob("*") if file.is_file()] == []
    assert sorted((file.name, file.stat().st_size) for file in library.rglob("*") if file.is_file()) == there_before
    assert all(library_layout.place_filed_at(file) is not None for file in library.rglob("*") if file.is_file())
