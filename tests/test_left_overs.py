from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from app_support import video_kind

from tests.temp_helpers import LaneLibrary, make_video, write_sidecar
from util import left_overs, library_as_it_was
from util.library_as_it_was import AsItWas, PlannedElsewhere
from util.library_reorganization import TWO_WANT_ONE_HOME, Left, Move, Plan


def _as_it_was(root: Path) -> AsItWas:
    lanes = LaneLibrary(root)
    return AsItWas(library=root, non_ai_videos=lanes.library / "2D" / "non_AI", ai_originals=lanes.sorted_dir,
                   ai_enhanced=lanes.library / "kino" / "2D" / "AI", made_by_origenerator="origenerator")


def _filed(was: AsItWas, elsewhere: PlannedElsewhere = library_as_it_was.NOTHING_PLANNED_ELSEWHERE) -> Plan:
    return left_overs.filed(library_as_it_was.plan_of(was, elsewhere), was)


def _moved(plan: Plan, file: Path) -> Move:
    [move] = [move for move in plan.moves if move.source == file]
    return move


def test_a_still_beside_origenerators_videos_goes_to_its_app_data_under_the_workflow_folder_it_sat_in(tmp_path):
    was = _as_it_was(tmp_path)
    still = make_video(tmp_path / "videos/videos/origenerator/a_workflow/made_00001.png")

    plan = _filed(was)

    assert _moved(plan, still) == Move(
        still, tmp_path / "app_data/origenerator/video_stills/a_workflow/made_00001.png", "kept in app_data", 5)
    assert plan.left == ()


_A_WORKFLOWS = "videos/2D/portrait/AI/origenerator/a_workflow"


def test_a_second_funscript_of_a_video_origenerator_planned_goes_to_the_funscripts_trash_beside_its_trash(tmp_path):
    was = _as_it_was(tmp_path)
    video = make_video(tmp_path / "videos/videos/origenerator/a_workflow/made_00001.mp4")
    older = make_video(tmp_path / "videos/scripts/origenerator/made_00001.funscript")

    plan = _filed(was, PlannedElsewhere({video: tmp_path / "items/originals" / _A_WORKFLOWS / video.name}))

    assert _moved(plan, older) == Move(
        older, tmp_path / "funscripts/trash" / _A_WORKFLOWS / "made_00001.funscript", "funscripts", 5)


_NO_VIDEOS = "videos/2D/unspecified_geometry/AI/origenerator"


def test_origenerators_funscripts_whose_video_is_not_found_go_to_the_funscripts_trash_under_their_folder_or_other(
        tmp_path):
    was = _as_it_was(tmp_path)
    loose = make_video(tmp_path / "videos/scripts/origenerator/made_00001.funscript")
    in_a_folder = make_video(tmp_path / "videos/scripts/origenerator/a_workflow/made_00002.funscript")
    beside_the_videos = make_video(tmp_path / "videos/videos/origenerator/a_workflow/made_00003.funscript")

    plan = _filed(was)

    trash = tmp_path / "funscripts/trash" / _NO_VIDEOS
    assert {(move.source, move.home) for move in plan.moves} == {
        (loose, trash / "other/made_00001.funscript"), (in_a_folder, trash / "a_workflow/made_00002.funscript"),
        (beside_the_videos, trash / "a_workflow/made_00003.funscript")}
    assert plan.left == ()


def test_an_origenerator_record_whose_video_is_not_found_goes_to_the_metadata_trash_under_its_folder(tmp_path):
    was = _as_it_was(tmp_path)
    record = make_video(tmp_path / "videos/metadata/origenerator/a_workflow/made_00001.json")

    plan = _filed(was)

    assert _moved(plan, record) == Move(
        record, tmp_path / "metadata/trash" / _NO_VIDEOS / "a_workflow/made_00001.json", "records", 5)


def test_a_funscript_or_its_backup_kept_apart_goes_to_its_videos_funscripts_trash_or_to_funestras_app_data_if_none_is_found(
        tmp_path):
    was = _as_it_was(tmp_path)
    video = make_video(was.non_ai_videos / "a source/video one.mp4")
    write_sidecar(was.filing.record_of(video), {"video": {"type": video_kind.FULL_LENGTH, "orientation": "landscape"}})
    set_apart = make_video(tmp_path / "videos/scripts/a made-up folder/video one.funscript")
    backup = make_video(tmp_path / "videos/scripts/scripts/2D/non_AI/a source/video one.funscript.bak2")
    lost = make_video(tmp_path / "videos/scripts/a made-up folder/video two.funscript")

    plan = _filed(was)

    trash = tmp_path / "funscripts/trash/videos/2D/landscape/non_AI/full/a source"
    assert {(move.source, move.home) for move in plan.moves if move.kind == "funscripts"} == {
        (set_apart, trash / "video one.funscript"), (backup, trash / "video one.funscript.bak2")}
    assert _moved(plan, lost) == Move(
        lost, tmp_path / "app_data/funestra/funscripts_set_apart/a made-up folder/video two.funscript",
        "kept in app_data", 5)
    assert plan.left == ()


def test_a_non_ai_videos_generated_mark_whose_video_is_not_found_goes_to_the_metadata_trash_of_its_kind(tmp_path):
    was = _as_it_was(tmp_path)
    mark = make_video(tmp_path / "videos/scripts/generated/2D/non_AI/a source/clips/3_done/video gone.generated")

    plan = _filed(was)

    assert _moved(plan, mark) == Move(
        mark, tmp_path / "metadata/trash/videos/2D/unspecified_geometry/non_AI/clips/a source/video gone.generated",
        "records", 5)


def _with_genau(root: Path) -> AsItWas:
    lanes = LaneLibrary(root)
    return replace(_as_it_was(root), genau=library_as_it_was.GenauAsItWas(
        flicks=lanes.genau_flicks, sounds=lanes.genau_audio, sessions=root / "cutter/sessions", kept_among="flicks"))


def test_an_unfinished_encode_among_genaus_cuts_goes_to_the_trash_beside_its_cut_or_to_genaumachers_trash(tmp_path):
    was = _with_genau(tmp_path)
    cut = make_video(was.genau.flicks / "2D/non_AI/cut one.mp4")
    write_sidecar(was.filing.record_of(cut), {"video": {"type": video_kind.EXCERPT, "orientation": "portrait"}})
    of_a_cut, of_none = (make_video(was.genau.flicks / "2D/non_AI" / f"cut {which}.partial.0123abcd")
                         for which in ("one", "gone"))

    plan = _filed(was)

    trash = tmp_path / "items/trash/flicks/2D"
    assert (_moved(plan, of_a_cut), _moved(plan, of_none)) == (
        Move(of_a_cut, trash / "portrait/non_AI/genaumacher/other/cut one.partial.0123abcd",
             "trash non_AI flicks", 5),
        Move(of_none, trash / "unspecified_geometry/non_AI/genaumacher/other/cut gone.partial.0123abcd",
             "trash non_AI flicks", 5))


def test_a_genau_sound_whose_cut_is_not_found_goes_to_the_audio_trash_of_genaumachers_cuts(tmp_path):
    was = _with_genau(tmp_path)
    sound = make_video(was.genau.sounds / "cut gone.mp3")

    plan = _filed(was)

    assert _moved(plan, sound) == Move(
        sound, tmp_path / "audio/trash/flicks/2D/unspecified_geometry/non_AI/genaumacher/other/cut gone.mp3",
        "sounds", 5)


def test_an_unfinished_encode_beside_a_non_ai_video_goes_to_the_items_trash_beside_that_videos_trash_place(tmp_path):
    was = _as_it_was(tmp_path)
    video = make_video(was.non_ai_videos / "a source/video one.mp4")
    write_sidecar(was.filing.record_of(video), {"video": {"type": video_kind.EXCERPT, "orientation": "portrait"}})
    unfinished = make_video(was.non_ai_videos / "a source/video one.partial.0123abcd")

    plan = _filed(was)

    assert _moved(plan, unfinished) == Move(
        unfinished, tmp_path / "items/trash/videos/2D/portrait/non_AI/clips/a source/video one.partial.0123abcd",
        "trash non_AI videos", 5)


def test_a_left_over_file_gone_since_the_library_was_read_is_neither_moved_nor_left(tmp_path):
    was = _as_it_was(tmp_path)
    video = make_video(was.non_ai_videos / "a source/video one.mp4")
    write_sidecar(was.filing.record_of(video), {"video": {"type": video_kind.EXCERPT, "orientation": "portrait"}})
    unfinished = make_video(was.non_ai_videos / "a source/video one.partial.0123abcd")
    read = library_as_it_was.plan_of(was, library_as_it_was.NOTHING_PLANNED_ELSEWHERE)
    unfinished.unlink()

    plan = left_overs.filed(read, was)

    assert unfinished not in {move.source for move in plan.moves} | {stays.path for stays in plan.left}


def test_what_belongs_to_a_name_two_videos_have_goes_to_the_trash_beside_the_first_of_them(tmp_path):
    was = _as_it_was(tmp_path)
    first, second = (make_video(was.non_ai_videos / source / "video one.mp4") for source in ("a source", "b source"))
    for video in (first, second):
        write_sidecar(was.filing.record_of(video),
                      {"video": {"type": video_kind.EXCERPT, "orientation": "portrait"}})
    set_apart = make_video(tmp_path / "videos/scripts/a made-up folder/video one.funscript")

    plan = _filed(was)

    assert _moved(plan, set_apart).home == (
        tmp_path / "funscripts/trash/videos/2D/portrait/non_AI/clips/a source/video one.funscript")
    assert plan.left == ()


def test_an_unfinished_encode_of_an_ai_video_that_is_not_found_goes_to_the_trash_of_the_place_its_folders_give(
        tmp_path):
    was = _as_it_was(tmp_path)
    of_origenerators = make_video(was.ai_enhanced / "portrait/origenerator/made_00001_topaz.partial.0123abcd")
    of_a_sites = make_video(was.ai_originals / "a_site/landscape/video one.partial.0123abcd")

    plan = _filed(was)

    trash = tmp_path / "items/trash/videos/2D"
    assert (_moved(plan, of_origenerators).home, _moved(plan, of_a_sites).home) == (
        trash / "portrait/AI/origenerator/other/made_00001_topaz.partial.0123abcd",
        trash / "landscape/AI/external_site/a_site/video one.partial.0123abcd")


def test_an_unfinished_encode_kept_only_in_pcloud_goes_to_the_trash_beside_its_video_within_pcloud(tmp_path):
    library, drive = tmp_path / "this computer/library", tmp_path / "a pcloud drive"
    in_pcloud = drive.joinpath(*library.parts[1:])
    was = _as_it_was(library)
    kept_in = in_pcloud / was.non_ai_videos.relative_to(library)
    was = replace(was, pcloud_drives=(drive,), kept_only_in_pcloud={was.non_ai_videos: kept_in})
    make_video(kept_in / "a source/video one.mp4")
    write_sidecar(was.filing.record_of(was.non_ai_videos / "a source/video one.mp4"),
                  {"video": {"type": video_kind.EXCERPT, "orientation": "portrait"}})
    unfinished = make_video(kept_in / "a source/video one.partial.0123abcd")

    plan = _filed(was)

    assert _moved(plan, unfinished) == Move(
        unfinished, in_pcloud / "items/trash/videos/2D/portrait/non_AI/clips/a source/video one.partial.0123abcd",
        "trash non_AI videos", 5)


def test_a_project_goes_to_the_app_data_of_the_tool_that_wrote_it_with_the_files_of_a_folder_only_it_wrote_in(
        tmp_path):
    was = _as_it_was(tmp_path)
    projects = tmp_path / "videos/scripts/projects"
    files = {name: make_video(projects / name) for name in (
        "project one.ofsp", "project one.funscript", "folder one/project two.fgnproj",
        "folder one/project two/frames.msgpack", "folder two/project three.fgnproj", "folder two/story.scripture")}

    plan = _filed(was)

    app_data = tmp_path / "app_data"
    assert {move.source: move.home for move in plan.moves} == {
        files["project one.ofsp"]: app_data / "ofs/projects/project one.ofsp",
        files["project one.funscript"]: app_data / "ofs/projects/project one.funscript",
        files["folder one/project two.fgnproj"]: app_data / "fungen/projects/folder one/project two.fgnproj",
        files["folder one/project two/frames.msgpack"]: app_data / "fungen/projects/folder one/project two/frames.msgpack",
        files["folder two/project three.fgnproj"]: app_data / "fungen/projects/folder two/project three.fgnproj",
        files["folder two/story.scripture"]: app_data / "scripture/projects/folder two/story.scripture"}
    assert plan.left == ()


def test_a_file_in_a_project_folder_two_tools_wrote_in_goes_with_the_first_of_those_tools_by_name(tmp_path):
    was = _as_it_was(tmp_path)
    folder = tmp_path / "videos/scripts/projects/a folder"
    whose, *_projects = (make_video(folder / name) for name in (
        "whose.funscript", "story.scripture", "project.fgnproj", "another.ofsp"))

    plan = _filed(was)

    assert _moved(plan, whose).home == tmp_path / "app_data/fungen/projects/a folder/whose.funscript"
    assert plan.left == ()


def test_a_file_in_a_project_folder_no_tools_project_is_in_stays_where_it_is(tmp_path):
    was = _as_it_was(tmp_path)
    whose = make_video(tmp_path / "videos/scripts/projects/a folder/whose.funscript")

    assert _filed(was).left == (Left(whose, left_overs.THE_TOOL_THAT_WROTE_IT_IS_NOT_KNOWN),)


def test_a_file_loose_in_the_records_folder_stays_by_design_since_origenerator_writes_it_there_for_the_phone(
        tmp_path):
    was = _as_it_was(tmp_path)
    loose = make_video(was.filing.records / "a list for the phone.json")

    plan = _filed(was)

    assert (plan.left, plan.staying) == ((), (Left(loose, left_overs.ORIGENERATOR_WRITES_IT_THERE_FOR_THE_PHONE),))
    assert plan.counts()["staying where it is"] == {left_overs.ORIGENERATOR_WRITES_IT_THERE_FOR_THE_PHONE: 1}


def test_left_over_files_wanting_one_home_both_stay_and_are_told_as_wanting_it(tmp_path):
    was = _as_it_was(tmp_path)
    one, other = (make_video(tmp_path / folder / "a_workflow/made_00001.funscript")
                  for folder in ("videos/scripts/origenerator", "videos/videos/origenerator"))

    plan = _filed(was)

    assert set(plan.left) == {Left(one, TWO_WANT_ONE_HOME), Left(other, TWO_WANT_ONE_HOME)}
    assert {move.source for move in plan.wanting_one_home} == {one, other}
    assert plan.moves == ()


def test_a_funscript_set_apart_from_a_vr_video_kept_on_a_pcloud_drive_goes_to_this_librarys_funscripts_trash(
        tmp_path):
    library, drive = tmp_path / "this computer/library", tmp_path / "a pcloud drive"
    was = replace(_as_it_was(library), vr_videos=drive.joinpath(*library.parts[1:]) / "videos/videos/VR",
                  pcloud_drives=(drive,))
    video = make_video(was.vr_videos / "a source/video one_180_lr.mp4")
    write_sidecar(was.filing.record_of(was.filing.items / "VR/a source" / video.name),
                  {"video": {"type": video_kind.EXCERPT}})
    set_apart = make_video(library / "videos/scripts/a made-up folder/video one_180_lr.funscript")

    assert _moved(_filed(was), set_apart).home == (
        library / "funscripts/trash/videos/VR/equirect_180_sbs/non_AI/clips/a source/video one_180_lr.funscript")


def test_origenerators_files_with_no_video_keep_the_folders_they_sat_in_below_their_workflows(tmp_path):
    was = _as_it_was(tmp_path)
    one, other = (make_video(tmp_path / "videos/metadata/origenerator/a_workflow" / folder / "made_00001.json")
                  for folder in ("run one", "run two"))

    plan = _filed(was)

    trash = tmp_path / "metadata/trash" / _NO_VIDEOS / "a_workflow"
    assert {(move.source, move.home) for move in plan.moves} == {
        (one, trash / "run one/made_00001.json"), (other, trash / "run two/made_00001.json")}


def test_a_generated_mark_of_a_video_left_where_it_is_stays_with_it(tmp_path):
    was = _as_it_was(tmp_path)
    video = make_video(was.ai_originals / "origenerator/portrait/made_00001.mp4")
    mark = make_video(tmp_path / "videos/scripts/generated/2D/AI/1_sorted/origenerator/portrait/made_00001.generated")

    assert Left(mark, left_overs.ITS_VIDEO_STAYS) in _filed(was, PlannedElsewhere({}, frozenset({video}))).left


def test_a_mark_or_record_beside_origenerators_videos_down_the_lanes_with_no_video_goes_to_the_metadata_trash(
        tmp_path):
    was = _as_it_was(tmp_path)
    mark = make_video(tmp_path / "videos/scripts/generated/kino/2D/AI/portrait/origenerator/made_00001.generated")
    record = make_video(tmp_path / "videos/metadata/2D/AI/1_sorted/origenerator/landscape/made_00002.json")

    plan = _filed(was)

    trash = tmp_path / "metadata/trash" / _NO_VIDEOS / "other"
    assert {(move.source, move.home) for move in plan.moves} == {
        (mark, trash / "made_00001.generated"), (record, trash / "made_00002.json")}


def test_a_record_or_funscript_of_a_video_left_where_it_is_stays_with_it(tmp_path):
    was = _as_it_was(tmp_path)
    video = make_video(was.ai_originals / "origenerator/portrait/made_00001.mp4")
    record = make_video(tmp_path / "videos/metadata/origenerator/a_workflow/made_00001.json")
    script = make_video(tmp_path / "videos/scripts/origenerator/made_00001.funscript")

    plan = _filed(was, PlannedElsewhere({}, frozenset({video})))

    assert set(plan.left) == {Left(video, library_as_it_was.ORIGENERATOR_NAMES_NO_HOME),
                              Left(record, left_overs.ITS_VIDEO_STAYS), Left(script, left_overs.ITS_VIDEO_STAYS)}
