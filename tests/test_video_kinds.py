from __future__ import annotations

import unittest
from contextlib import contextmanager
from pathlib import Path

from app_support.video_kind import EXCERPT, FULL_LENGTH, GENAU_FLICK

from tasks import video_kinds
from tests.temp_helpers import ReorganizedLibrary, recorded_kind, workspace_temp_dir, write_sidecar
from util import geometries, sidecar, video_kind

FULL = "videos/2D/portrait/non_AI/full/alpha"
CLIPS = "videos/2D/portrait/non_AI/clips/alpha"
CUT = "flicks/2D/landscape/non_AI/genaumacher/other"
IN_VR = "videos/VR/equirect_180_sbs/non_AI/full/other"


@contextmanager
def _library(**extra):
    with workspace_temp_dir() as root:
        lib = ReorganizedLibrary(root)
        with lib.config(**extra):
            yield lib


def _probe(durations: dict[str, float]):
    return lambda video: durations.get(video.stem)


def _geometries(by_stem: dict[str, str]):
    return lambda video: by_stem.get(video.stem, geometries.UNKNOWN)


def _geometry_unknown(_video):
    return geometries.UNKNOWN


def _unmeasurable(_video):
    return None


def _refuses_to_be_called(video):
    raise AssertionError(f"nothing should have been measured: {video}")


def _scene(lib: ReorganizedLibrary, name: str, place: str = FULL) -> tuple[Path, Path]:
    video = lib.filed("originals", place, f"{name}.mp4")
    return video, sidecar.sidecar_path(video)


def _flick(lib: ReorganizedLibrary, name: str) -> Path:
    return lib.filed("originals", CUT, f"{name}.mp4")


def _kind_of(video: Path) -> str:
    return recorded_kind(sidecar.read(sidecar.sidecar_path(video)))


class TestAnAiVideo(unittest.TestCase):
    def test_no_ai_video_and_no_ai_flick_is_given_a_record_since_the_gallery_is_their_record(self):
        with _library() as lib:
            lib.filed("originals", "videos/2D/portrait/AI/external_site/provider2", "clip_a.mp4")
            lib.filed("enhanced", "videos/2D/portrait/AI/external_site/provider2", "clip_a_topaz.mp4")
            lib.filed("enhanced", "flicks/2D/portrait/AI/origenerator/other", "loop_2_topaz.mp4")

            result = video_kinds.run(probe=_refuses_to_be_called, geometry_probe=_refuses_to_be_called)

            assert not lib.records.exists()
        assert (result.recorded, result.already, result.skipped, result.deferred) == (0, 0, 0, 0)


class TestANonAiVideo(unittest.TestCase):
    def test_an_act_struck_out_while_the_stage_measures_is_still_there_after(self):
        with _library() as lib:
            _video, path = _scene(lib, "clip_c", CLIPS)
            write_sidecar(path, {"video": {"action": "Alpha"}})

            def measure_while_a_viewer_rejects(clip):
                write_sidecar(path, {"video": {"wrong_action": "Alpha"}})
                return 5.0

            video_kinds.run(probe=measure_while_a_viewer_rejects, geometry_probe=_geometry_unknown)

            payload = sidecar.read(path)
        assert payload["video"]["wrong_action"] == "Alpha"
        assert "action" not in payload["video"]
        assert recorded_kind(payload) == EXCERPT

    def test_the_folder_a_video_is_filed_in_says_its_kind_and_its_shape(self):
        with _library() as lib:
            clip = lib.filed("originals", "videos/2D/portrait/non_AI/clips/other", "video one.mp4")
            whole = lib.filed("enhanced", "videos/2D/landscape/non_AI/full/other", "video two_apo8_iris2.mp4")

            result = video_kinds.run(probe=_probe({"video one": 30.0, "video two_apo8_iris2": 1800.0}),
                                     geometry_probe=_refuses_to_be_called)
            recorded = {video: sidecar.read(sidecar.sidecar_path(video)) for video in (clip, whole)}

        assert result.recorded == 2
        assert [recorded_kind(recorded[clip]), recorded_kind(recorded[whole])] == [EXCERPT, FULL_LENGTH]
        assert [video_kind.geometry_of(recorded[clip]), video_kind.geometry_of(recorded[whole])] == [
            "portrait", "landscape"]


class TestAFlickGenaumacherCut(unittest.TestCase):
    def test_it_gets_a_record_of_its_own(self):
        with _library() as lib:
            flick = _flick(lib, "loop_2")

            result = video_kinds.run(probe=_unmeasurable, geometry_probe=_geometry_unknown)

            assert _kind_of(flick) == GENAU_FLICK
            assert (lib.records / "originals" / CUT / "loop_2.json").is_file()
        assert result.recorded == 1


class TestRunningItAgain(unittest.TestCase):
    def test_a_record_already_complete_is_left_alone_and_never_measured(self):
        with _library() as lib:
            _video, path = _scene(lib, "clip_c")
            write_sidecar(path, video_kind.with_geometry(video_kind.timed(
                video_kind.stamped({}, FULL_LENGTH), 240.0), geometries.PORTRAIT))

            result = video_kinds.run(probe=_refuses_to_be_called, geometry_probe=_refuses_to_be_called)

            assert recorded_kind(sidecar.read(path)) == FULL_LENGTH
        assert (result.recorded, result.already) == (0, 1)

    def test_a_kind_recorded_before_running_times_were_kept_is_measured_once(self):
        with _library() as lib:
            _video, path = _scene(lib, "clip_i")
            write_sidecar(path, video_kind.with_geometry(video_kind.stamped({}, FULL_LENGTH), geometries.PORTRAIT))

            first = video_kinds.run(probe=_probe({"clip_i": 240.0}), geometry_probe=_geometry_unknown)
            again = video_kinds.run(probe=_refuses_to_be_called, geometry_probe=_refuses_to_be_called)

            assert video_kind.duration_of(sidecar.read(path)) == 240.0
        assert (first.recorded, again.already) == (1, 1)

    def test_a_second_run_writes_nothing(self):
        with _library() as lib:
            video, _path = _scene(lib, "clip_d")

            video_kinds.run(probe=_probe({video.stem: 6.0}), geometry_probe=_geometry_unknown)
            again = video_kinds.run(probe=_refuses_to_be_called, geometry_probe=_refuses_to_be_called)

        assert (again.recorded, again.already) == (0, 1), "a probe starts a process, and a video never changes length"


class TestKeepingTheRunningTime(unittest.TestCase):
    def test_the_running_time_lands_beside_the_kind(self):
        with _library() as lib:
            video, path = _scene(lib, "Jane-Doe-scene-4")

            video_kinds.run(probe=_probe({video.stem: 1800.0}), geometry_probe=_geometry_unknown)

            payload = sidecar.read(path)
        assert video_kind.duration_of(payload) == 1800.0
        assert recorded_kind(payload) == FULL_LENGTH

    def test_an_excerpt_is_measured_even_though_its_kind_was_free(self):
        with _library() as lib:
            video, path = _scene(lib, "Jane-Doe-scene-5", CLIPS)

            video_kinds.run(probe=_probe({video.stem: 240.0}), geometry_probe=_geometry_unknown)

            payload = sidecar.read(path)
        assert recorded_kind(payload) == EXCERPT
        assert video_kind.duration_of(payload) == 240.0

    def test_measuring_a_free_kind_still_counts_against_the_batch_limit(self):
        with _library(VIDEO_KIND_PROBES_PER_RUN=1) as lib:
            for index in (1, 2):
                _flick(lib, f"loop_{index}")
            measured = []

            video_kinds.run(probe=lambda video: measured.append(video) or 4.0, geometry_probe=_geometry_unknown)

        assert len(measured) == 1

    def test_a_free_kind_still_lands_when_nothing_can_measure_it(self):
        with _library() as lib:
            flick = _flick(lib, "loop_4")

            result = video_kinds.run(probe=_unmeasurable, geometry_probe=_geometry_unknown)

            payload = sidecar.read(sidecar.sidecar_path(flick))
        assert recorded_kind(payload) == GENAU_FLICK
        assert video_kind.duration_of(payload) is None
        assert (result.recorded, result.skipped) == (1, 0)


class TestRecordingTheGeometryOfAFlick(unittest.TestCase):
    def test_it_is_measured_and_lands_beside_its_kind(self):
        with _library() as lib:
            flick = _flick(lib, "loop_5")

            video_kinds.run(probe=_probe({flick.stem: 4.0}),
                            geometry_probe=_geometries({flick.stem: geometries.LANDSCAPE}))

            payload = sidecar.read(sidecar.sidecar_path(flick))
        assert video_kind.geometry_of(payload) == geometries.LANDSCAPE
        assert recorded_kind(payload) == GENAU_FLICK

    def test_it_is_measured_once(self):
        with _library() as lib:
            flick = _flick(lib, "loop_7")

            video_kinds.run(probe=_probe({flick.stem: 4.0}),
                            geometry_probe=_geometries({flick.stem: geometries.LANDSCAPE}))
            again = video_kinds.run(probe=_refuses_to_be_called, geometry_probe=_refuses_to_be_called)

        assert (again.recorded, again.already) == (0, 1)

    def test_one_nothing_could_tell_waits_for_a_run_that_can(self):
        with _library() as lib:
            flick = _flick(lib, "loop_8")
            path = sidecar.sidecar_path(flick)

            video_kinds.run(probe=_probe({flick.stem: 4.0}), geometry_probe=_geometry_unknown)
            unmeasured = video_kind.geometry_of(sidecar.read(path))
            video_kinds.run(probe=_refuses_to_be_called,
                            geometry_probe=_geometries({flick.stem: geometries.PORTRAIT}))

            measured = video_kind.geometry_of(sidecar.read(path))
        assert (unmeasured, measured) == ("", geometries.PORTRAIT)

    def test_measuring_one_counts_against_the_batch_limit(self):
        with _library(VIDEO_KIND_PROBES_PER_RUN=1) as lib:
            for index in range(3):
                flick = _flick(lib, f"loop-{index}")
                write_sidecar(sidecar.sidecar_path(flick), video_kind.timed(
                    video_kind.stamped({}, GENAU_FLICK), 4.0))
            measured = []

            result = video_kinds.run(
                probe=_refuses_to_be_called,
                geometry_probe=lambda video: measured.append(video) or geometries.PORTRAIT)

        assert len(measured) == 1
        assert (result.recorded, result.deferred) == (1, 2)


class TestWhatItRefusesToGuess(unittest.TestCase):
    def test_a_video_nothing_can_measure_waits_for_a_run_that_can_rather_than_record_a_guess_nothing_could_undo(self):
        with _library() as lib:
            _video, path = _scene(lib, "clip_e")

            result = video_kinds.run(probe=_unmeasurable, geometry_probe=_geometry_unknown)

            assert recorded_kind(sidecar.read(path)) == ""
        assert (result.recorded, result.skipped) == (0, 1)


class TestAVrVideo(unittest.TestCase):
    def test_its_running_time_lands_on_its_record(self):
        with _library() as lib:
            video = lib.filed("originals", IN_VR, "scene one.mp4")

            video_kinds.run(probe=_probe({video.stem: 1800.0}), geometry_probe=_geometry_unknown)

            assert video_kind.duration_of(sidecar.read(sidecar.sidecar_path(video))) == 1800.0

    def test_nothing_asks_whether_it_is_portrait_or_landscape(self):
        with _library() as lib:
            video = lib.filed("originals", IN_VR, "scene one.mp4")

            result = video_kinds.run(probe=_probe({video.stem: 1800.0}), geometry_probe=_refuses_to_be_called)

        assert result.recorded == 1

    def test_one_whose_running_time_is_on_file_is_known_and_owes_nothing(self):
        with _library() as lib:
            video = lib.filed("originals", IN_VR, "scene one.mp4")
            write_sidecar(sidecar.sidecar_path(video), video_kind.timed(video_kind.stamped({}, FULL_LENGTH), 1800.0))

            result = video_kinds.run(probe=_refuses_to_be_called, geometry_probe=_refuses_to_be_called)

        assert (result.already, result.deferred) == (1, 0)

    def test_a_run_asks_about_only_so_many_vr_videos_while_the_headset_may_stream_from_the_cloud_drive(self):
        measured = []
        with _library(CLOUD_DRIVE_PROBES_PER_RUN=2) as lib:
            for index in range(5):
                lib.filed("originals", IN_VR, f"scene {index}.mp4")

            result = video_kinds.run(probe=lambda video: measured.append(video) or 1800.0,
                                     geometry_probe=_refuses_to_be_called)

        assert (len(measured), result.recorded, result.deferred) == (2, 2, 3)

    def test_one_the_cloud_drive_gives_no_answer_about_ends_its_asking_for_the_run(self):
        asked = []
        with _library() as lib:
            for index in range(3):
                lib.filed("originals", IN_VR, f"scene {index}.mp4")

            result = video_kinds.run(probe=asked.append, geometry_probe=_refuses_to_be_called)

        assert (len(asked), result.skipped, result.deferred) == (1, 1, 2)


class TestNotHoldingTheRestOfThePipelineUp(unittest.TestCase):
    def test_a_run_measures_no_more_than_the_batch_limit(self):
        measured = []
        with _library(VIDEO_KIND_PROBES_PER_RUN=2) as lib:
            for index in range(5):
                _scene(lib, f"clip_{index}")

            runs = [video_kinds.run(probe=lambda video: measured.append(video) or 4.0,
                                    geometry_probe=_geometry_unknown) for _ in range(3)]

        assert [run.recorded for run in runs] == [2, 2, 1]
        assert len(measured) == 5

    def test_the_ones_it_did_not_reach_are_not_counted_as_known(self):
        with _library(VIDEO_KIND_PROBES_PER_RUN=1) as lib:
            for index in range(3):
                _scene(lib, f"clip_{index}")

            result = video_kinds.run(probe=_probe({f"clip_{i}": 4.0 for i in range(3)}),
                                     geometry_probe=_geometry_unknown)

        assert (result.recorded, result.already, result.deferred) == (1, 0, 2)

    def test_the_free_answers_are_not_held_back_by_it(self):
        with _library(VIDEO_KIND_PROBES_PER_RUN=0) as lib:
            flick = _flick(lib, "loop_3")
            _scene(lib, "clip_g")

            result = video_kinds.run(probe=_refuses_to_be_called, geometry_probe=_refuses_to_be_called)

            assert _kind_of(flick) == GENAU_FLICK
        assert (result.recorded, result.deferred) == (1, 1)

    def test_a_measured_video_is_never_probed_again(self):
        with _library() as lib:
            _scene(lib, "clip_h")

            video_kinds.run(probe=_probe({"clip_h": 4.0}), geometry_probe=_geometry_unknown)
            again = video_kinds.run(probe=_refuses_to_be_called, geometry_probe=_refuses_to_be_called)

        assert (again.recorded, again.already) == (0, 1)
