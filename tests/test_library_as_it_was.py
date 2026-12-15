from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from app_support import cut_sessions, funscript, library_layout, video_kind
from app_support.recorded_geometry import RECORDED_GEOMETRY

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
    write_sidecar(record, {"video": {"type": kind, RECORDED_GEOMETRY: shape}})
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


def test_a_sites_ai_video_and_its_enhanced_version_go_under_the_site(tmp_path):
    was = _as_it_was(tmp_path)
    original = make_video(was.ai_originals / "a site/portrait/video one.mp4")
    enhanced = make_video(was.ai_enhanced / "portrait/a site/video one_topaz.mp4")

    plan = library_as_it_was.plan_of(was)

    filed = "videos/2D/portrait/AI/external_site/a site"
    assert set(plan.moves) == {
        Move(original, tmp_path / "items/originals" / filed / "video one.mp4", "originals AI videos", 5),
        Move(enhanced, tmp_path / "items/enhanced" / filed / "video one_topaz.mp4", "enhanced AI videos", 5)}
    assert plan.left == ()


def test_a_copy_of_origenerators_video_that_origenerator_plans_no_home_for_is_filed_with_origenerators(tmp_path):
    was = replace(_as_it_was(tmp_path), made_for_genau="a genau source")
    sorted_copy = make_video(was.ai_originals / "origenerator/portrait/made_00001.mp4")
    enhanced = make_video(was.ai_enhanced / "landscape/origenerator/made_00002_topaz.mp4")
    made_for_genau = make_video(was.ai_originals / "a genau source/portrait/made_00003.mp4")

    plan = library_as_it_was.plan_of(was)

    assert {(move.source, move.home) for move in plan.moves} == {
        (sorted_copy, tmp_path / "items/originals/videos/2D/portrait/AI/origenerator/other/made_00001.mp4"),
        (enhanced, tmp_path / "items/enhanced/videos/2D/landscape/AI/origenerator/other/made_00002_topaz.mp4"),
        (made_for_genau, tmp_path / "items/originals/videos/2D/portrait/AI/origenerator/other/made_00003.mp4")}
    assert plan.left == ()


def test_a_sites_enhanced_video_in_kinos_trash_goes_to_the_trash_where_its_original_goes_with_its_funscript(tmp_path):
    was = replace(_as_it_was(tmp_path), ai_enhanced_trash=LaneLibrary(tmp_path).trash)
    make_video(was.ai_originals / "a site/portrait/video one.mp4")
    trashed = make_video(was.ai_enhanced_trash / "video one_topaz.mp4")
    funscript = make_video(was.filing.script_of(trashed))
    lost = make_video(was.ai_enhanced_trash / "video two_topaz.mp4")

    plan = library_as_it_was.plan_of(was)

    filed = "videos/2D/portrait/AI/external_site/a site"
    assert {move for move in plan.moves if move.source in (trashed, funscript)} == {
        Move(trashed, tmp_path / "items/trash" / filed / "video one_topaz.mp4", "trash AI videos", 5),
        Move(funscript, tmp_path / "funscripts/trash" / filed / "video one.funscript", "funscripts", 5)}
    assert plan.left == (Left(lost, library_as_it_was.ITS_ORIGINAL_HAS_NO_HOME_PLANNED),)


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
    kept = make_video(tmp_path / "videos/a made-up folder/made_00001.mp4")
    homes = {funscript: tmp_path / "funscripts/non_trash/videos/2D/landscape/AI/origenerator/a_workflow/made_00001.funscript",
             kept: tmp_path / "app_data/origenerator/a made-up folder/made_00001.mp4"}

    plan = library_as_it_was.plan_of(was, library_as_it_was.PlannedElsewhere(homes))

    assert set(plan.moves) == {Move(funscript, homes[funscript], "funscripts", 5),
                               Move(kept, homes[kept], "kept in app_data", 5)}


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


def _with_non_ai_videos_only_in_pcloud(tmp_path: Path) -> tuple[AsItWas, Path]:
    library, drive = tmp_path / "this computer/library", tmp_path / "a pcloud drive"
    in_pcloud = drive.joinpath(*library.parts[1:])
    was = _as_it_was(library)
    return replace(was, pcloud_drives=(drive,), kept_only_in_pcloud={
        was.non_ai_videos: in_pcloud / was.non_ai_videos.relative_to(library)}), in_pcloud


def test_a_non_ai_video_kept_only_in_pcloud_moves_within_pcloud_and_its_record_and_funscript_move_here(tmp_path):
    was, in_pcloud = _with_non_ai_videos_only_in_pcloud(tmp_path)
    as_the_library_names_it = was.non_ai_videos / "a source/3_done/video one.mp4"
    video = make_video(was.kept_only_in_pcloud[was.non_ai_videos] / "a source/3_done/video one.mp4")
    record = _recorded(was, as_the_library_names_it, kind=video_kind.FULL_LENGTH, shape="landscape")
    script = make_video(was.filing.script_of(as_the_library_names_it))

    plan = library_as_it_was.plan_of(was)

    filed = "videos/2D/landscape/non_AI/full/a source"
    assert (set(plan.moves), plan.left) == ({
        Move(video, in_pcloud / "items/originals" / filed / "video one.mp4", "originals non_AI videos", 5),
        Move(record, was.library / "metadata/originals" / filed / "video one.json", "records", record.stat().st_size),
        Move(script, was.library / "funscripts/non_trash" / filed / "video one.funscript", "funscripts", 5)}, ())


def test_the_folders_kept_only_in_pcloud_once_moved_are_the_highest_ones_nothing_kept_here_is_filed_under(tmp_path):
    was, in_pcloud = _with_non_ai_videos_only_in_pcloud(tmp_path)
    was = replace(was, vr_videos=in_pcloud / "videos/videos/VR")
    make_video(was.kept_only_in_pcloud[was.non_ai_videos] / "a source/video one.mp4")
    _recorded(was, was.non_ai_videos / "a source/video one.mp4", kind=video_kind.FULL_LENGTH, shape="landscape")
    make_video(was.vr_videos / "a source/video two_180_lr.mp4")
    _recorded(was, was.filing.items / "VR/a source/video two_180_lr.mp4", kind=video_kind.EXCERPT, shape="")
    make_video(was.ai_originals / "a site/landscape/video three.mp4")

    folders = library_as_it_was.folders_kept_only_in_pcloud_once_moved(library_as_it_was.plan_of(was), was)

    assert folders == {
        was.library / "items/originals/videos/2D/landscape/non_AI":
            in_pcloud / "items/originals/videos/2D/landscape/non_AI",
        was.library / "items/originals/videos/VR": in_pcloud / "items/originals/videos/VR"}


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


def _with_genau(root: Path) -> AsItWas:
    lanes = LaneLibrary(root)
    return replace(_as_it_was(root), genau=library_as_it_was.GenauAsItWas(
        flicks=lanes.genau_flicks, sounds=lanes.genau_audio, sessions=root / "cutter/sessions", kept_among="flicks"))


def _cut_from(was: AsItWas, cut: str, video: dict) -> None:
    write_sidecar(was.genau.sessions / f"{cut}.json", {"fps": 30, **video})


def test_a_cut_goes_with_its_record_and_sound_under_the_source_of_the_video_its_session_names_by_id(tmp_path):
    was = _with_genau(tmp_path)
    video = make_video(was.non_ai_videos / "a source/3_done/video one.mp4")
    write_sidecar(was.filing.record_of(video), {"id": "an id", "video": {"type": video_kind.FULL_LENGTH,
                                                                          RECORDED_GEOMETRY: "landscape"}})
    cut = make_video(was.genau.flicks / "2D/non_AI/cut one_topaz.mp4")
    record = _recorded(was, cut, kind=video_kind.EXCERPT, shape="portrait")
    sound = make_video(was.genau.sounds / "cut one_topaz.mp3")
    _cut_from(was, "cut one", {"video_id": "an id"})

    plan = library_as_it_was.plan_of(was)

    filed = "flicks/2D/portrait/non_AI/genaumacher/a source"
    assert {move for move in plan.moves if "video one" not in move.source.name} == {
        Move(cut, tmp_path / "items/enhanced" / filed / "cut one_topaz.mp4", "enhanced non_AI flicks", 5),
        Move(record, tmp_path / "metadata/enhanced" / filed / "cut one_topaz.json", "records", record.stat().st_size),
        Move(sound, tmp_path / "audio/non_trash" / filed / "cut one.mp3", "sounds", 5)}
    assert plan.left == ()


def test_a_cut_whose_video_is_found_only_by_its_file_name_or_not_at_all_is_told_and_the_lost_one_goes_under_other(
        tmp_path):
    was = _with_genau(tmp_path)
    video = make_video(was.non_ai_videos / "a source/video one.mp4")
    _recorded(was, video, kind=video_kind.FULL_LENGTH, shape="landscape")
    for cut, video_named in (("cut one", {"video_path": "D:/moved since/video one.mp4"}),
                             ("cut two", {"video_path": "D:/moved since/a video with no record.mp4"}),
                             ("cut three", None)):
        _recorded(was, make_video(was.genau.flicks / f"2D/non_AI/{cut}.mp4"), kind=video_kind.EXCERPT,
                  shape="landscape")
        if video_named is not None:
            _cut_from(was, cut, video_named)

    plan = library_as_it_was.plan_of(was)

    folder = tmp_path / "items/originals/flicks/2D/landscape/non_AI/genaumacher"
    assert {move.home for move in plan.moves if move.source.parent == was.genau.flicks / "2D/non_AI"} == {
        folder / "a source/cut one.mp4", folder / "other/cut two.mp4", folder / "other/cut three.mp4"}
    assert sorted(plan.ties) == [cut_sessions.FOUND_BY_ITS_FILE_NAME,
                                 *[cut_sessions.NOT_FOUND] * 2]


def test_a_cut_kept_only_in_pcloud_moves_within_pcloud_and_its_record_and_sound_move_here(tmp_path):
    library, drive = tmp_path / "this computer/library", tmp_path / "a pcloud drive"
    in_pcloud = drive.joinpath(*library.parts[1:])
    was = _with_genau(library)
    cuts = was.genau.flicks / "2D/non_AI"
    was = replace(was, pcloud_drives=(drive,), kept_only_in_pcloud={cuts: in_pcloud / cuts.relative_to(library)})
    cut = make_video(was.kept_only_in_pcloud[cuts] / "cut one.mp4")
    record = _recorded(was, cuts / "cut one.mp4", kind=video_kind.EXCERPT, shape="portrait")
    sound = make_video(was.genau.sounds / "cut one.mp3")

    plan = library_as_it_was.plan_of(was)

    filed = "flicks/2D/portrait/non_AI/genaumacher/other"
    assert ({(move.source, move.home) for move in plan.moves}, plan.left) == ({
        (cut, in_pcloud / "items/originals" / filed / "cut one.mp4"),
        (record, library / "metadata/originals" / filed / "cut one.json"),
        (sound, library / "audio/non_trash" / filed / "cut one.mp3")}, ())


def test_a_cut_for_the_headset_goes_among_the_originals_of_the_projection_its_name_gives(tmp_path):
    was = _with_genau(tmp_path)
    cut = make_video(was.genau.flicks / "VR/cut one_180_lr.mp4")
    write_sidecar(was.filing.record_of(cut), {"video": {"type": video_kind.EXCERPT}})

    plan = library_as_it_was.plan_of(was)

    assert [move.home for move in plan.moves if move.source == cut] == [
        tmp_path / "items/originals/flicks/VR/equirect_180_sbs/non_AI/genaumacher/other/cut one_180_lr.mp4"]


def test_a_trashed_cut_goes_to_the_trash(tmp_path):
    was = _with_genau(tmp_path)
    trashed = make_video(was.genau.flicks.parent / "trash/2D/non_AI/cut one_topaz.mp4")
    _recorded(was, trashed, kind=video_kind.EXCERPT, shape="portrait")

    plan = library_as_it_was.plan_of(was)

    assert [move.home for move in plan.moves if move.source == trashed] == [
        tmp_path / "items/trash/flicks/2D/portrait/non_AI/genaumacher/other/cut one_topaz.mp4"]


def test_a_cut_a_model_made_that_origenerator_plans_no_home_for_is_filed_with_origenerators_by_its_measured_shape(
        tmp_path):
    was = _with_genau(tmp_path)
    enhanced = make_video(was.genau.flicks / "2D/AI/made_00001_topaz.mp4")
    never_enhanced = make_video(was.genau.flicks / "2D/AI/made_00002.mp4")
    trashed = make_video(was.genau.flicks.parent / "trash/2D/AI/made_00003_topaz.mp4")
    shapes = {enhanced: "portrait", never_enhanced: "landscape", trashed: "portrait"}

    plan = library_as_it_was.plan_of(was, shape_measured=shapes.get)

    assert {(move.source, move.home) for move in plan.moves} == {
        (enhanced, tmp_path / "items/enhanced/flicks/2D/portrait/AI/origenerator/other/made_00001_topaz.mp4"),
        (never_enhanced, tmp_path / "items/originals/flicks/2D/landscape/AI/origenerator/other/made_00002.mp4"),
        (trashed, tmp_path / "items/trash/flicks/2D/portrait/AI/origenerator/other/made_00003_topaz.mp4")}
    assert plan.left == ()


def test_a_cut_whose_record_names_no_shape_stays_where_it_is(tmp_path):
    was = _with_genau(tmp_path)
    cut = make_video(was.genau.flicks / "2D/non_AI/cut one.mp4")

    assert library_as_it_was.plan_of(was).left == (Left(cut, library_as_it_was.ITS_RECORD_NAMES_NO_SHAPE),)


def test_a_cut_a_model_made_that_origenerator_planned_takes_its_sound_along(tmp_path):
    was = _with_genau(tmp_path)
    cut = make_video(was.genau.flicks / "2D/AI/made_00001_topaz.mp4")
    sound = make_video(was.genau.sounds / "made_00001_topaz.mp3")
    filed = "flicks/2D/portrait/AI/origenerator/a_workflow"
    home = tmp_path / "items/enhanced" / filed / cut.name

    plan = library_as_it_was.plan_of(was, library_as_it_was.PlannedElsewhere({cut: home}))

    assert set(plan.moves) == {Move(cut, home, "enhanced AI flicks", 5),
                               Move(sound, tmp_path / "audio/non_trash" / filed / "made_00001.mp3", "sounds", 5)}


def test_a_video_with_the_name_of_a_cut_leaves_the_cut_its_sound(tmp_path):
    was = _with_genau(tmp_path)
    video = make_video(was.non_ai_videos / "a source/cut one.mp4")
    _recorded(was, video, kind=video_kind.FULL_LENGTH, shape="landscape")
    make_video(was.genau.sounds / "cut one.mp3")

    assert "sounds" not in {move.kind for move in library_as_it_was.plan_of(was).moves}
