from __future__ import annotations

import io
import itertools
import json
from pathlib import Path

import pytest
from app_support import funscript, haglio_settings, processes, video_kind
from app_support.json_store import read_json_or_empty
from app_support.pcloud.places import library_in_pcloud
from app_support.recorded_geometry import RECORDED_GEOMETRY

import config
import move_library
from tests.temp_helpers import LaneLibrary, make_video, write_sidecar
from util import library_as_it_was, library_reorganization, run_lock


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setenv(haglio_settings.SETTINGS_ENV, str(tmp_path / "made-up settings/settings.json"))
    made_up = LaneLibrary(tmp_path / "library")
    with made_up.config(LIBRARY_ROOT=tmp_path / "library", LOCAL_STATE_DIR=tmp_path / "evolver's own state",
                        PIPELINE_LOCK_FILE=tmp_path / "evolver's own state/pipeline.lock"):
        yield made_up


class StandInForPcloud:
    def __init__(self):
        self.waited_for = 0
        self.takes_along: Path | None = None
        self.cuts_short: Path | None = None

    def wait_until_caught_up(self) -> None:
        self.waited_for += 1
        if self.takes_along is not None:
            self.takes_along.unlink()
        if self.cuts_short is not None:
            self.cuts_short.write_bytes(b"")


def _said(*argv: str, pcloud: StandInForPcloud | None = None, apps_running=list) -> tuple[int, dict]:
    said = io.StringIO()
    code = move_library.main(list(argv), out=said, pcloud=pcloud or StandInForPcloud(),
                             now=itertools.count(step=7).__next__, apps_running=apps_running)
    return code, json.loads(said.getvalue())


IN_BATCHES_OF_A_HUNDRED = (move_library.CARRY_OUT, "100")


def _a_full_video(library: LaneLibrary):
    video = make_video(library.non_ai / "a source/video one.mp4")
    write_sidecar(library.metadata / "2D/non_AI/a source/video one.json",
                  {"video": {"type": video_kind.FULL_LENGTH, RECORDED_GEOMETRY: "landscape"}})
    return video


def test_asked_for_nothing_it_tells_the_plan_in_counts_and_touches_no_file(library, tmp_path):
    video = _a_full_video(library)
    stray = make_video(library.search_root / "a folder nothing plans/odd.txt")
    there_before = sorted(tmp_path.rglob("*"))

    code, said = _said()

    assert (code, said) == (0, {"to move": {"originals non_AI videos": 1, "records": 1},
                                "cuts tied to the video they were cut from": {},
                                "spare copies to delete": {}, "marks to write into records": {},
                                "left where it is": {"nothing plans a home for it": 1},
                                "staying where it is": {},
                                "radio's videos": {"to move": 0, "places": 0},
                                "moved within pCloud": 0, "folders kept only in pCloud once moved": []})
    assert sorted(tmp_path.rglob("*")) == there_before
    assert (video.exists(), stray.exists()) == (True, True)


def test_what_origenerator_planned_is_counted_with_the_rest_and_a_file_it_names_no_home_for_is_left(library, tmp_path):
    made, old = (make_video(tmp_path / "library/images/origenerator" / name) for name in ("made_00001.png", "old.png"))
    home = tmp_path / "library/items/originals/images/2D/portrait/AI/origenerator/a_workflow/made_00001.png"
    its_plan = tmp_path / "evolver's own state" / move_library.ORIGENERATORS_PLAN
    its_plan.parent.mkdir(parents=True)
    its_plan.write_text(json.dumps({"moves": [[str(made), str(home)]], "with no home": [str(old)]}), encoding="utf-8")

    _code, said = _said()

    assert (said["to move"], said["left where it is"]) == (
        {"originals AI images": 1}, {library_as_it_was.ORIGENERATOR_NAMES_NO_HOME: 1})


def test_a_left_over_file_with_a_home_by_its_kind_is_counted_among_the_moves(library, tmp_path):
    make_video(library.origenerator / "a_workflow/made_00001.png")

    _code, said = _said()

    assert (said["to move"], said["left where it is"]) == ({"kept in app_data": 1}, {})


def test_left_over_files_that_differ_and_want_one_home_are_both_counted_among_the_moves(library, tmp_path):
    video = _a_full_video(library)
    for folder, holds in (("one folder", b"one"), ("another folder", b"another")):
        make_video(tmp_path / "library/videos/scripts" / folder / f"{video.stem}.funscript").write_bytes(holds)

    _code, said = _said()

    assert (said["to move"], said["left where it is"]) == (
        {"originals non_AI videos": 1, "records": 1, "funscripts": 2}, {})


def test_asked_to_carry_out_it_moves_the_library_and_says_that_nothing_is_unproved(library, tmp_path):
    video = _a_full_video(library)

    code, said = _said(*IN_BATCHES_OF_A_HUNDRED)

    assert (code, said) == (0, {"not proved": {}, "seconds each batch took": [7]})
    assert not video.exists()
    assert (tmp_path / "library/items/originals/videos/2D/landscape/non_AI/full/a source/video one.mp4").is_file()
    assert (tmp_path / "evolver's own state/library_move_plan.json").is_file()


def test_once_everything_moved_is_proved_it_says_in_the_shared_settings_that_the_library_is_reorganized(library):
    _a_full_video(library)
    said_before = haglio_settings.library_is_reorganized()

    _said(*IN_BATCHES_OF_A_HUNDRED)

    assert (said_before, haglio_settings.library_is_reorganized()) == (False, True)


def test_while_a_moved_file_is_not_proved_the_shared_settings_do_not_say_the_library_is_reorganized(library, tmp_path):
    _a_full_video(library)
    pcloud = StandInForPcloud()
    pcloud.cuts_short = tmp_path / "library/items/originals/videos/2D/landscape/non_AI/full/a source/video one.mp4"

    code, said = _said(*IN_BATCHES_OF_A_HUNDRED, pcloud=pcloud)

    assert (code, said["not proved"]) == (1, {library_reorganization.NOT_THE_SIZE_IT_WAS: 1})
    assert not haglio_settings.library_is_reorganized()


def test_a_later_proof_that_finds_everything_in_its_home_says_the_library_is_reorganized(library, tmp_path):
    _a_full_video(library)
    home = tmp_path / "library/items/originals/videos/2D/landscape/non_AI/full/a source/video one.mp4"
    whole = make_video(tmp_path / "a copy kept aside.mp4").read_bytes()
    pcloud = StandInForPcloud()
    pcloud.cuts_short = home
    _said(*IN_BATCHES_OF_A_HUNDRED, pcloud=pcloud)
    home.write_bytes(whole)

    code, said = _said(move_library.PROVE)

    assert (code, said, haglio_settings.library_is_reorganized()) == (0, {"not proved": {}}, True)


def test_asked_to_carry_out_while_anything_would_be_left_it_moves_nothing_and_says_what_is_left(library):
    video = _a_full_video(library)
    make_video(library.search_root / "a folder nothing plans/odd.txt")

    code, said = _said(*IN_BATCHES_OF_A_HUNDRED)

    assert (code, said) == (1, {"left where it is": {"nothing plans a home for it": 1},
                                "seconds each batch took": []})
    assert video.exists()


def test_carrying_out_makes_every_folder_of_the_layout_for_what_it_filed_even_the_empty_ones(library, tmp_path):
    _a_full_video(library)

    _said(*IN_BATCHES_OF_A_HUNDRED)

    assert (tmp_path / "library/items/enhanced/videos/2D/portrait/non_AI/full/a source").is_dir()
    assert (tmp_path / "library/funscripts/trash/videos/VR").is_dir()


def test_asked_to_prove_it_checks_the_kept_plan_again_and_moves_nothing(library, tmp_path):
    _a_full_video(library)
    _said(*IN_BATCHES_OF_A_HUNDRED)
    taken_along = tmp_path / "library/items/originals/videos/2D/landscape/non_AI/full/a source/video one.mp4"
    taken_along.unlink()
    there_before = sorted(tmp_path.rglob("*"))

    code, said = _said(move_library.PROVE)

    assert (code, said) == (1, {"not proved": {library_reorganization.NOT_IN_ITS_HOME: 1}})
    assert sorted(tmp_path.rglob("*")) == there_before


def test_asked_to_carry_out_without_a_batch_size_it_refuses_and_moves_nothing(library):
    video = _a_full_video(library)

    code, said = _said(move_library.CARRY_OUT)

    assert (code, said) == (1, {"refused": move_library.NO_BATCH_SIZE})
    assert video.exists()



def test_carried_out_in_batches_it_waits_for_pcloud_after_each_and_says_how_long_each_took(library):
    video = _a_full_video(library)
    pcloud = StandInForPcloud()

    code, said = _said(move_library.CARRY_OUT, "1", pcloud=pcloud)

    assert (code, said, pcloud.waited_for) == (0, {"not proved": {}, "seconds each batch took": [7, 7]}, 2)
    assert not video.exists()


def test_told_how_many_batches_to_stop_after_it_stops_there_and_a_later_run_finishes(library):
    video = _a_full_video(library)

    first = _said(move_library.CARRY_OUT, "1", "1")
    record_still_there = (library.metadata / "2D/non_AI/a source/video one.json").exists()
    second = _said(move_library.CARRY_OUT, "1")

    assert first == (1, {"stopped after": "1 batches", "seconds each batch took": [7]})
    assert (video.exists(), record_still_there) == (False, True)
    assert second == (0, {"not proved": {}, "seconds each batch took": [7]})


def test_a_file_pcloud_takes_along_during_a_batch_stops_the_move_at_that_batch(library):
    _a_full_video(library)
    pcloud = StandInForPcloud()
    pcloud.takes_along = library.metadata / "2D/non_AI/a source/video one.json"

    code, said = _said(move_library.CARRY_OUT, "1", pcloud=pcloud)

    assert (code, said) == (1, {"stopped after": {"neither where it was nor in its home": 1},
                                "seconds each batch took": [7]})


@pytest.mark.parametrize("sizes", [["many"], ["0"], ["5", "1", "1"]])
def test_asked_to_carry_out_with_a_batch_size_it_cannot_use_it_refuses(library, sizes):
    assert _said(move_library.CARRY_OUT, *sizes) == (1, {"refused": move_library.NO_BATCH_SIZE})


def test_carried_out_a_generated_funscripts_mark_is_written_into_its_videos_record_and_the_mark_is_gone(
        library, tmp_path):
    video = _a_full_video(library)
    trees = tmp_path / "library/videos"
    script = make_video(funscript.script_of(video, library=trees / "videos",
                                            scripts_tree=funscript.scripts_tree_in(trees)))
    mark = make_video(funscript.generated_mark_of(
        script, scripts_tree=funscript.scripts_tree_in(trees), marks_tree=funscript.generated_marks_tree_in(trees)))

    code, said = _said(*IN_BATCHES_OF_A_HUNDRED)

    record = tmp_path / "library/metadata/originals/videos/2D/landscape/non_AI/full/a source/video one.json"
    assert (code, said["not proved"], mark.exists(), read_json_or_empty(record).get("funscript_generated")) == (
        0, {}, False, True)


def test_carried_out_a_vr_video_kept_outside_the_library_is_filed_among_the_vr_videos(library, tmp_path):
    vr_videos = tmp_path / "kept outside the library/VR"
    video = make_video(vr_videos / "a source/video one.mp4")
    write_sidecar(library.metadata / "VR/a source/video one.json", {"video": {"type": video_kind.FULL_LENGTH}})

    with library.config(LIBRARY_ROOT=tmp_path / "library", LOCAL_STATE_DIR=tmp_path / "evolver's own state",
                        VR_VIDEO_DIR=vr_videos):
        code, said = _said(*IN_BATCHES_OF_A_HUNDRED)

    filed = "originals/videos/VR/equirect_180_sbs/non_AI/full/a source"
    assert (code, said["not proved"], video.exists()) == (0, {}, False)
    assert (tmp_path / "library/items" / filed / "video one.mp4").is_file()
    assert (tmp_path / "library/metadata" / filed / "video one.json").is_file()


def test_genaus_cuts_are_planned_from_its_folder_with_their_sounds_and_told_by_how_each_was_tied_to_its_video(
        library, tmp_path):
    cut = make_video(library.genau_flicks / "2D/non_AI/cut one.mp4")
    write_sidecar(library.metadata / "genau/flicks/2D/non_AI/cut one.json", {"video": {RECORDED_GEOMETRY: "portrait"}})
    make_video(library.genau_audio / "cut one.mp3")

    with LaneLibrary(tmp_path / "library").config(GENAUMACHER_SESSIONS_DIR=tmp_path / "cutter/sessions",
                                                  GENAU_FLICK_WORDS=("flick", "flicks")):
        code, said = _said()

    assert (code, said["to move"], said["cuts tied to the video they were cut from"]) == (
        0, {"originals non_AI flicks": 1, "records": 1, "sounds": 1}, {"not at all": 1})
    assert cut.exists()


@pytest.fixture
def non_ai_videos_only_in_pcloud(library, tmp_path, monkeypatch):
    drive = tmp_path / "a pcloud drive"
    monkeypatch.setattr(move_library, "where_pcloud_drive_shows_pcloud", lambda: (drive,))
    in_pcloud = drive.joinpath(*(tmp_path / "library").parts[1:])
    _name_kept_only_in_pcloud(library.non_ai, tmp_path)
    write_sidecar(library.metadata / "2D/non_AI/a source/video one.json",
                  {"video": {"type": video_kind.FULL_LENGTH, RECORDED_GEOMETRY: "landscape"}})
    make_video(in_pcloud / "videos/videos/2D/non_AI/a source/video one.mp4")
    return in_pcloud


def _name_kept_only_in_pcloud(folder: Path, tmp_path) -> None:
    settings = Path(haglio_settings.settings_file())
    named = read_json_or_empty(settings).get("pcloud", {}).get("folders", {})
    write_sidecar(settings, {**haglio_settings.EXAMPLE, "library_root": str(tmp_path / "library"), "pcloud": {
        "folders": {**named, str(folder): library_in_pcloud(folder, pcloud_drives=())}}})


_FILED_ONLY_IN_PCLOUD = "items"


def test_asked_for_nothing_it_lists_the_folders_kept_only_in_pcloud_once_moved_and_counts_what_moves_within_it(
        library, tmp_path, non_ai_videos_only_in_pcloud):
    _code, said = _said()

    assert (said["to move"], said["moved within pCloud"], said["folders kept only in pCloud once moved"]) == (
        {"originals non_AI videos": 1, "records": 1}, 1,
        [[str(tmp_path / "library" / _FILED_ONLY_IN_PCLOUD), str(non_ai_videos_only_in_pcloud / _FILED_ONLY_IN_PCLOUD)]])


def test_asked_to_carry_out_before_the_settings_name_the_folders_kept_only_in_pcloud_it_refuses_and_moves_nothing(
        library, tmp_path, non_ai_videos_only_in_pcloud):
    video = non_ai_videos_only_in_pcloud / "videos/videos/2D/non_AI/a source/video one.mp4"

    code, said = _said(*IN_BATCHES_OF_A_HUNDRED)

    assert (code, said["refused"], said["folders kept only in pCloud once moved"], video.is_file()) == (
        1, move_library.THE_SETTINGS_DO_NOT_NAME_THEM,
        [[str(tmp_path / "library" / _FILED_ONLY_IN_PCLOUD), str(non_ai_videos_only_in_pcloud / _FILED_ONLY_IN_PCLOUD)]],
        True)


def test_carried_out_once_the_settings_name_them_a_video_kept_only_in_pcloud_moves_within_pcloud_and_is_proved(
        library, tmp_path, non_ai_videos_only_in_pcloud):
    _name_kept_only_in_pcloud(tmp_path / "library" / _FILED_ONLY_IN_PCLOUD, tmp_path)

    code, said = _said(*IN_BATCHES_OF_A_HUNDRED)

    filed = "videos/2D/landscape/non_AI/full/a source"
    assert (code, said["not proved"]) == (0, {})
    assert (non_ai_videos_only_in_pcloud / "items/originals" / filed / "video one.mp4").is_file()
    assert (tmp_path / "library/metadata/originals" / filed / "video one.json").is_file()
    assert not (tmp_path / "library/items/originals" / filed / "video one.mp4").exists()


def test_the_radios_videos_kept_only_in_pcloud_are_counted_by_the_folder_the_library_names_them_in(
        library, non_ai_videos_only_in_pcloud):
    settings = Path(haglio_settings.settings_file())
    write_sidecar(settings, {**read_json_or_empty(settings),
                             haglio_settings.RADIO_VIDEOS: "videos/videos/2D/non_AI/a source"})

    _code, said = _said()

    assert said["radio's videos"] == {"to move": 1, "places": 1}


def _radio_clips(library: LaneLibrary, tmp_path, *shapes: str) -> list[Path]:
    settings = tmp_path / "made-up settings/settings.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(json.dumps({"library_root": str(tmp_path / "library"),
                                    haglio_settings.RADIO_VIDEOS: "videos/videos/2D/non_AI/a source/clips"}),
                        encoding="utf-8")
    clips = []
    for index, shape in enumerate(shapes):
        clips.append(make_video(library.non_ai / f"a source/clips/clip {index}.mp4"))
        write_sidecar(library.metadata / f"2D/non_AI/a source/clips/clip {index}.json",
                      {"video": {"type": video_kind.EXCERPT, RECORDED_GEOMETRY: shape}})
    return clips


def test_once_the_move_is_proved_the_radios_setting_names_the_place_its_videos_were_filed_in(library, tmp_path):
    _radio_clips(library, tmp_path, "landscape", "landscape")

    _said(*IN_BATCHES_OF_A_HUNDRED)

    assert haglio_settings.load()[haglio_settings.RADIO_VIDEOS] == \
        "items/originals/videos/2D/landscape/non_AI/clips/a source"


def test_asked_for_nothing_it_counts_the_radios_videos_and_the_places_the_move_files_them_in(library, tmp_path):
    _radio_clips(library, tmp_path, "landscape", "portrait")

    _code, said = _said()

    assert said["radio's videos"] == {"to move": 2, "places": 2}


def test_asked_to_carry_out_a_plan_that_files_the_radios_videos_in_two_places_it_refuses_and_moves_nothing(
        library, tmp_path):
    clips = _radio_clips(library, tmp_path, "landscape", "portrait")

    code, said = _said(*IN_BATCHES_OF_A_HUNDRED)

    assert (code, said["refused"]) == (1, "the move files what ambient_audio_dir names in 2 places")
    assert all(clip.exists() for clip in clips)
    assert not haglio_settings.library_is_reorganized()


_HOME_OF_THE_FULL_VIDEO = "library/items/originals/videos/2D/landscape/non_AI/full/a source/video one.mp4"


def test_asked_to_stage_it_gives_each_item_its_home_as_well_and_leaves_the_library_as_the_apps_know_it(
        library, tmp_path):
    video = _a_full_video(library)
    pcloud = StandInForPcloud()

    code, said = _said(move_library.STAGE, "100", pcloud=pcloud)

    assert (code, said, pcloud.waited_for) == (0, {"staged": 1, "seconds each batch took": [7]}, 1)
    assert video.samefile(tmp_path / _HOME_OF_THE_FULL_VIDEO)
    assert ((library.metadata / "2D/non_AI/a source/video one.json").exists(),
            (tmp_path / "evolver's own state/library_move_plan.json").exists(),
            haglio_settings.library_is_reorganized()) == (True, False, False)


def test_staged_a_library_is_planned_as_it_was_before_and_staging_again_stages_nothing_more(library):
    _a_full_video(library)
    planned_before = _said()
    _said(move_library.STAGE, "100")

    assert (_said(), _said(move_library.STAGE, "100")) == (
        planned_before, (0, {"staged": 0, "seconds each batch took": []}))


def test_asked_to_switch_a_staged_library_it_moves_what_was_not_staged_and_says_the_library_is_reorganized(
        library, tmp_path):
    video = _a_full_video(library)
    _said(move_library.STAGE, "100")

    code, said = _said(move_library.SWITCH, "100")

    assert (code, said) == (0, {"not proved": {}, "seconds each batch took": [7]})
    assert (video.samefile(tmp_path / _HOME_OF_THE_FULL_VIDEO),
            (library.metadata / "2D/non_AI/a source/video one.json").exists(),
            haglio_settings.library_is_reorganized()) == (True, False, True)


@pytest.mark.parametrize("command", [move_library.SWITCH, move_library.CARRY_OUT])
def test_asked_to_move_files_the_apps_use_while_one_of_those_apps_runs_it_refuses_and_moves_nothing(library, command):
    video = _a_full_video(library)

    code, said = _said(command, "100", apps_running=lambda: ["a made-up app"])

    assert (code, said) == (1, {"refused": move_library.AN_APP_THAT_USES_THE_LIBRARY_IS_RUNNING,
                                "running": ["a made-up app"], "seconds each batch took": []})
    assert video.exists()


def test_asked_to_switch_while_evolvers_pipeline_runs_it_refuses_and_moves_nothing(library):
    video = _a_full_video(library)

    with run_lock.held(config.PIPELINE_LOCK_FILE):
        code, said = _said(move_library.SWITCH, "100")

    assert (code, said, video.exists()) == (1, {
        "refused": move_library.AN_APP_THAT_USES_THE_LIBRARY_IS_RUNNING, "running": ["Evolver's pipeline"],
        "seconds each batch took": []}, True)


def test_the_apps_it_looks_for_are_his_programs_running_out_of_the_venvs_of_the_apps_that_use_the_library(
        monkeypatch):
    asked_about = []

    def one_of_his_running(venvs):
        asked_about.extend(venv.parent.name for venv in venvs)
        return [processes.Process(pid=1, ppid=0, name="python.exe", exe="a made-up app.exe", cmdline="", started=0.0)]

    monkeypatch.setattr(move_library.production_update, "running_from", one_of_his_running)

    assert (move_library.apps_that_use_the_library_running(), asked_about) == (
        ["a made-up app.exe"], ["fun_time", "origenerator", "genaumacher", "scripture"])


def test_asked_to_finish_before_the_apps_were_switched_it_refuses_and_removes_nothing(library):
    video = _a_full_video(library)
    _said(move_library.STAGE, "100")

    code, said = _said(move_library.FINISH, "100")

    assert (code, said, video.exists()) == (
        1, {"refused": move_library.THE_APPS_ARE_NOT_SWITCHED_YET, "seconds each batch took": []}, True)


def test_asked_to_finish_once_switched_it_removes_each_old_name_even_while_an_app_runs_and_then_the_proof_passes(
        library, tmp_path):
    video = _a_full_video(library)
    _said(move_library.STAGE, "100")
    _said(move_library.SWITCH, "100")
    proved_before = _said(move_library.PROVE)

    finished = _said(move_library.FINISH, "100", apps_running=lambda: ["a made-up app"])

    assert (proved_before, finished) == ((1, {"not proved": {library_reorganization.NOT_IN_ITS_HOME: 1}}),
                                         (0, {"not proved": {}, "seconds each batch took": [7]}))
    assert (video.exists(), (tmp_path / _HOME_OF_THE_FULL_VIDEO).is_file(), _said(move_library.PROVE)) == (
        False, True, (0, {"not proved": {}}))


def test_asked_to_stage_once_the_switch_has_begun_it_refuses(library):
    _a_full_video(library)
    _said(move_library.SWITCH, "100")

    assert _said(move_library.STAGE, "100") == (
        1, {"refused": move_library.THE_SWITCH_HAS_BEGUN, "seconds each batch took": []})


def test_finishing_and_proving_leave_the_radios_setting_naming_the_place_the_switch_filed_its_videos_in(
        library, tmp_path):
    _radio_clips(library, tmp_path, "landscape", "landscape")
    for command in (move_library.STAGE, move_library.SWITCH, move_library.FINISH):
        _said(command, "100")
    _said(move_library.PROVE)

    assert haglio_settings.load()[haglio_settings.RADIO_VIDEOS] == \
        "items/originals/videos/2D/landscape/non_AI/clips/a source"
