from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from app_support import funscript, library_layout, video_kind

from tests.temp_helpers import LaneLibrary, make_video, write_sidecar
from util import library_as_it_was, library_reorganization
from util.library_as_it_was import AsItWas
from util.library_reorganization import Left, Mark, Move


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


def test_non_ai_videos_whose_records_name_no_kind_or_no_shape_stop_the_planning_with_their_count(tmp_path):
    was = _as_it_was(tmp_path)
    _recorded(was, make_video(was.non_ai_videos / "a source/one.mp4"), kind="", shape="portrait")
    _recorded(was, make_video(was.non_ai_videos / "a source/two.mp4"), kind=video_kind.EXCERPT, shape="")

    with pytest.raises(library_as_it_was.RecordsNameNoKindOrNoShape, match="of 2 non-AI videos"):
        library_as_it_was.plan_of(was)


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


def test_a_file_origenerator_planned_a_home_for_goes_there_and_a_video_takes_its_record_along(tmp_path):
    was = _as_it_was(tmp_path)
    video = make_video(tmp_path / "videos/videos/origenerator/video/made_00001.mp4")
    record = make_video(was.filing.record_of(video))
    image = make_video(tmp_path / "images/origenerator/made_00002.png")
    filed = "2D/landscape/AI/origenerator/a_workflow"
    homes = {video: tmp_path / "items/originals/videos" / filed / "made_00001.mp4",
             image: tmp_path / "items/originals/images" / filed / "made_00002.png"}

    plan = library_as_it_was.plan_of(was, library_as_it_was.PlannedElsewhere(homes))

    assert set(plan.moves) == {
        Move(video, homes[video], "originals AI videos", 5),
        Move(record, tmp_path / "metadata/originals/videos" / filed / "made_00001.json", "records", 5),
        Move(image, homes[image], "originals AI images", 5)}
    assert plan.left == ()


def test_a_file_origenerator_planned_that_is_no_longer_there_is_not_planned(tmp_path):
    was = _as_it_was(tmp_path)
    gone = {tmp_path / "images/origenerator" / name: tmp_path / "items/originals/images/2D/portrait/AI/origenerator"
            / "a_workflow" / name for name in ("deleted long ago.png", "deleted long ago.mp4")}

    plan = library_as_it_was.plan_of(was, library_as_it_was.PlannedElsewhere(gone))

    assert (plan.moves, plan.left) == ((), ())


def test_a_funscript_and_a_file_for_the_app_data_folder_that_origenerator_planned_are_told_by_where_they_go(tmp_path):
    was = _as_it_was(tmp_path)
    funscript = make_video(tmp_path / "videos/scripts/origenerator/video/made_00001.mp4.funscript")
    clip = make_video(tmp_path / "videos/videos/a folder/of clips/made-up station/clip one.mp4")
    homes = {funscript: tmp_path / "funscripts/non_trash/videos/2D/landscape/AI/origenerator/a_workflow/made_00001.funscript",
             clip: tmp_path / "app_data/origenerator/radio/made-up station/clip one.mp4"}

    plan = library_as_it_was.plan_of(was, library_as_it_was.PlannedElsewhere(homes))

    assert set(plan.moves) == {Move(funscript, homes[funscript], "funscripts", 5),
                               Move(clip, homes[clip], "kept in app_data", 5)}


def test_the_mark_of_a_generated_funscript_is_planned_into_its_videos_record_and_is_no_longer_left(tmp_path):
    was = _as_it_was(tmp_path)
    video = make_video(was.non_ai_videos / "a source/3_done/video one.mp4")
    _recorded(was, video, kind=video_kind.FULL_LENGTH, shape="landscape")
    script = make_video(was.filing.script_of(video))
    mark = make_video(funscript.generated_mark_of(
        script, scripts_tree=funscript.scripts_tree_in(tmp_path / "videos"),
        marks_tree=funscript.generated_marks_tree_in(tmp_path / "videos")))

    plan = library_as_it_was.with_generated_marks_into_records(library_as_it_was.plan_of(was), was)

    assert (plan.marks, plan.left) == ((Mark(
        mark, tmp_path / "metadata/originals/videos/2D/landscape/non_AI/full/a source/video one.json",
        "funscript_generated"),), ())


def test_a_vr_video_kept_only_in_pcloud_is_planned_where_pcloud_shows_the_library_with_its_record_and_funscript_here(
        tmp_path):
    library, drive = tmp_path / "this computer/library", tmp_path / "a pcloud drive"
    in_pcloud = drive.joinpath(*library.parts[1:])
    was = replace(_as_it_was(library), vr_videos=in_pcloud / "videos/videos/VR", pcloud_drives=(drive,))
    video = make_video(was.vr_videos / "a source/video one_180_lr.mp4")
    as_the_library_names_it = was.filing.items / "VR/a source" / video.name
    record = _recorded(was, as_the_library_names_it, kind=video_kind.EXCERPT, shape="")
    script = make_video(was.filing.script_of(as_the_library_names_it))

    plan = library_as_it_was.plan_of(was)

    filed = "videos/VR/equirect_180_sbs/non_AI/clips/a source"
    assert ({(move.source, move.home) for move in plan.moves}, plan.left) == ({
        (video, in_pcloud / "items/originals" / filed / "video one_180_lr.mp4"),
        (record, library / "metadata/originals" / filed / "video one_180_lr.json"),
        (script, library / "funscripts/non_trash" / filed / "video one_180_lr.funscript")}, ())


def test_a_vr_video_whose_record_names_no_kind_stops_the_planning_too(tmp_path):
    was = replace(_as_it_was(tmp_path), vr_videos=tmp_path / "videos/videos/VR")
    make_video(was.vr_videos / "a source/video one.mp4")

    with pytest.raises(library_as_it_was.RecordsNameNoKindOrNoShape, match="of 1 non-AI videos"):
        library_as_it_was.plan_of(was)


def test_the_library_is_where_the_pcloud_drive_holding_a_folder_shows_it(tmp_path):
    drive, another = tmp_path / "a pcloud drive", tmp_path / "another pcloud drive"
    library = Path(tmp_path.anchor) / "a folder" / "library"

    shown = library_as_it_was.library_as_shown_on_the_drive_of(
        drive / "a folder/library/videos/VR", library, pcloud_drives=(another, drive))

    assert shown == drive / "a folder/library"


@pytest.mark.parametrize("folder", [None, Path("a folder on no pcloud drive")])
def test_a_folder_on_no_pcloud_drive_has_no_library_shown_beside_it(tmp_path, folder):
    assert library_as_it_was.library_as_shown_on_the_drive_of(
        folder, tmp_path / "library", pcloud_drives=(tmp_path / "a pcloud drive",)) is None


def test_a_vr_video_whose_record_holds_a_projection_he_chose_is_planned_into_that_projections_folder(tmp_path):
    was = replace(_as_it_was(tmp_path), vr_videos=tmp_path / "videos/videos/VR")
    video = make_video(was.vr_videos / "a source/video one_180_lr.mp4")
    write_sidecar(was.filing.record_of(was.filing.items / "VR/a source" / video.name),
                  {"video": {"type": video_kind.FULL_LENGTH}, "vr": {"projection": "fisheye_190_sbs"}})

    plan = library_as_it_was.plan_of(was)

    assert tmp_path / "items/originals/videos/VR/fisheye_190_sbs/non_AI/full/a source/video one_180_lr.mp4" in {
        move.home for move in plan.moves}


def test_a_video_origenerator_made_for_genau_stays_for_origenerator_to_place_too(tmp_path):
    was = replace(_as_it_was(tmp_path), made_for_genau="a genau source")
    made_for_genau = make_video(was.ai_originals / "a genau source/portrait/made_00001.mp4")

    assert library_as_it_was.plan_of(was).left == (Left(made_for_genau, library_as_it_was.ORIGENERATORS_TO_PLACE),)
