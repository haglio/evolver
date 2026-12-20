from __future__ import annotations

import unittest
from pathlib import Path

from app_support import library_layout
from app_support.video_kind import EXCERPT, FULL_LENGTH, GENAU_FLICK

import config
from tasks import video_kinds
from tests.temp_helpers import (
    LaneLibrary,
    a_drive_that_is_not_there,
    override_config,
    recorded_kind,
    touch_video,
    workspace_temp_dir,
    write_sidecar,
)
from util import geometries, sidecar, video_kind

GENAU_SOURCE = "example-loop-clips"


def _probe(durations: dict[str, float]):
    return lambda video: durations.get(video.stem)


def _geometries(by_stem: dict[str, str]):
    return lambda video: by_stem.get(video.stem, geometries.UNKNOWN)


def _geometry_unknown(_video):
    return geometries.UNKNOWN


def _scene(lib: LaneLibrary, name: str) -> tuple[Path, Path]:
    video = touch_video(lib.non_ai / "bucket" / f"{name}.mp4")
    return video, sidecar.sidecar_path(video)


def _scene_with_geometry(lib: LaneLibrary, name: str) -> tuple[Path, Path]:
    video, path = _scene(lib, name)
    write_sidecar(path, video_kind.with_geometry({}, geometries.PORTRAIT))
    return video, path


class TestAnAiVideo(unittest.TestCase):
    def test_no_ai_video_and_no_ai_genau_flick_is_given_a_sidecar_since_the_gallery_is_their_record(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                touch_video(lib.sorted_dir / "provider2" / "portrait" / "clip_a.mp4")
                touch_video(lib.kino_upscales / "portrait" / "provider2" / "clip_a_topaz.mp4")
                touch_video(lib.sorted_dir / GENAU_SOURCE / "portrait" / "loop_1.mp4")
                touch_video(lib.genau_flicks / "2D" / "AI" / "loop_2_topaz.mp4")

                result = video_kinds.run(probe=_refuses_to_be_called,
                                         geometry_probe=_refuses_to_be_called)

            assert not lib.metadata.exists()
            assert (result.recorded, result.already, result.skipped, result.deferred) == (0, 0, 0, 0)


class TestANonAiVideo(unittest.TestCase):
    def test_an_act_struck_out_while_the_stage_measures_is_still_there_after(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                _video, path = _scene(lib, "clip_c")
                write_sidecar(path, {"video": {"action": "Alpha"}})

                def measure_while_a_viewer_rejects(clip):
                    write_sidecar(path, {"video": {"wrong_action": "Alpha"}})
                    return 5.0

                video_kinds.run(probe=measure_while_a_viewer_rejects,
                                geometry_probe=_geometry_unknown)

                payload = sidecar.read(path)
            assert payload["video"]["wrong_action"] == "Alpha"
            assert "action" not in payload["video"]
            assert recorded_kind(payload) == EXCERPT


class TestGenauLane(unittest.TestCase):
    def test_a_delivered_loop_gets_a_record_of_its_own(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                clip = touch_video(lib.genau_flicks / "loop_2_topaz.mp4")

                result = video_kinds.run(probe=_unmeasurable,
                                         geometry_probe=_geometry_unknown)

                payload = sidecar.read(sidecar.sidecar_path(clip))
            assert recorded_kind(payload) == GENAU_FLICK
            assert result.recorded == 1
            assert (lib.metadata / "genau" / "flicks" / "loop_2_topaz.json").is_file()


class TestNonAiLane(unittest.TestCase):
    def _bucket(self, lib) -> Path:
        return lib.non_ai / "alpha"

    def test_a_scene_carved_out_of_a_longer_one_is_an_excerpt(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                video = touch_video(self._bucket(lib) / "0 unsorted" / "Jane-Doe-scene-2.mp4")
                path = sidecar.sidecar_path(video)
                write_sidecar(path, {"clip": {"index": 2, "count": 9}})

                video_kinds.run(probe=_unmeasurable, geometry_probe=_geometry_unknown)

                assert recorded_kind(sidecar.read(path)) == EXCERPT

    def test_a_declared_clip_folder_vouches_for_clips_split_before_any_record_said_so(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE, CLIP_FOLDERS=("2D/non_AI/alpha/excerpts",)):
                video = touch_video(self._bucket(lib) / "excerpts" / "0 unsorted" / "Ada-Roe-7.mp4")

                video_kinds.run(probe=_probe({video.stem: 900.0}),
                                geometry_probe=_geometry_unknown)

                assert recorded_kind(sidecar.read(sidecar.sidecar_path(video))) == EXCERPT

    def test_an_ordinary_scene_is_full_length(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                video = touch_video(self._bucket(lib) / "3_good_to_go" / "Jane-Doe-scene-1.mp4")

                video_kinds.run(probe=_probe({video.stem: 1800.0}),
                                geometry_probe=_geometry_unknown)

                assert recorded_kind(sidecar.read(sidecar.sidecar_path(video))) == FULL_LENGTH


class TestRunningItAgain(unittest.TestCase):
    def test_a_record_already_complete_is_left_alone_and_never_measured(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                video, path = _scene(lib, "clip_c")
                write_sidecar(path, video_kind.with_geometry(video_kind.timed(
                    video_kind.stamped({}, FULL_LENGTH), 240.0), geometries.PORTRAIT))

                result = video_kinds.run(probe=_refuses_to_be_called,
                                         geometry_probe=_refuses_to_be_called)

                assert recorded_kind(sidecar.read(path)) == FULL_LENGTH
            assert (result.recorded, result.already) == (0, 1)
            assert video.name == "clip_c.mp4"

    def test_a_kind_recorded_before_running_times_were_kept_is_measured_once(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                _video, path = _scene(lib, "clip_i")
                write_sidecar(path, video_kind.with_geometry(
                    video_kind.stamped({}, FULL_LENGTH), geometries.PORTRAIT))

                first = video_kinds.run(probe=_probe({"clip_i": 240.0}),
                                        geometry_probe=_geometry_unknown)
                again = video_kinds.run(probe=_refuses_to_be_called,
                                        geometry_probe=_refuses_to_be_called)

                assert video_kind.duration_of(sidecar.read(path)) == 240.0
            assert (first.recorded, again.already) == (1, 1)

    def test_a_second_run_writes_nothing(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                video, _path = _scene(lib, "clip_d")

                video_kinds.run(probe=_probe({video.stem: 6.0}),
                                geometry_probe=_geometries({video.stem: geometries.PORTRAIT}))
                again = video_kinds.run(probe=_refuses_to_be_called,
                                        geometry_probe=_refuses_to_be_called)

            assert (again.recorded, again.already) == (0, 1), "a probe starts a process, and a video never changes length"


def _unmeasurable(_video):
    return None


def _refuses_to_be_called(video):
    raise AssertionError(f"nothing should have been measured: {video}")


class TestKeepingTheRunningTime(unittest.TestCase):
    def test_the_running_time_lands_beside_the_kind(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                video = touch_video(lib.non_ai / "alpha" / "0 unsorted" / "Jane-Doe-scene-4.mp4")

                video_kinds.run(probe=_probe({video.stem: 1800.0}),
                                geometry_probe=_geometry_unknown)

                payload = sidecar.read(sidecar.sidecar_path(video))
            assert video_kind.duration_of(payload) == 1800.0
            assert recorded_kind(payload) == FULL_LENGTH

    def test_an_excerpt_is_measured_even_though_its_kind_was_free(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                video = touch_video(lib.non_ai / "alpha" / "0 unsorted" / "Jane-Doe-scene-5.mp4")
                path = sidecar.sidecar_path(video)
                write_sidecar(path, {"clip": {"index": 5, "count": 9}})

                video_kinds.run(probe=_probe({video.stem: 240.0}),
                                geometry_probe=_geometry_unknown)

                payload = sidecar.read(path)
            assert recorded_kind(payload) == EXCERPT
            assert video_kind.duration_of(payload) == 240.0

    def test_measuring_a_free_kind_still_counts_against_the_batch_limit(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(VIDEO_KIND_PROBES_PER_RUN=1):
                for index in (1, 2):
                    touch_video(lib.genau_flicks / f"loop_{index}_topaz.mp4")
                measured = []

                video_kinds.run(probe=lambda video: measured.append(video) or 4.0,
                                geometry_probe=_geometry_unknown)

            assert len(measured) == 1

    def test_a_free_kind_still_lands_when_nothing_can_measure_it(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                clip = touch_video(lib.genau_flicks / "loop_4_topaz.mp4")

                result = video_kinds.run(probe=_unmeasurable,
                                         geometry_probe=_geometry_unknown)

                payload = sidecar.read(sidecar.sidecar_path(clip))
            assert recorded_kind(payload) == GENAU_FLICK
            assert video_kind.duration_of(payload) is None
            assert (result.recorded, result.skipped) == (1, 0)


class TestRecordingTheGeometry(unittest.TestCase):
    def test_a_scene_s_geometry_is_measured_and_lands_beside_its_kind(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                video = touch_video(lib.non_ai / "alpha" / "0 unsorted" / "Jane-Doe-scene-6.mp4")

                video_kinds.run(
                    probe=_probe({video.stem: 1800.0}),
                    geometry_probe=_geometries({video.stem: geometries.PORTRAIT}))

                payload = sidecar.read(sidecar.sidecar_path(video))
            assert video_kind.geometry_of(payload) == geometries.PORTRAIT
            assert recorded_kind(payload) == FULL_LENGTH

    def test_a_genau_flick_s_geometry_is_measured_too(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                flick = touch_video(lib.genau_flicks / "loop_5_topaz.mp4")

                video_kinds.run(
                    probe=_probe({flick.stem: 4.0}),
                    geometry_probe=_geometries({flick.stem: geometries.LANDSCAPE}))

                payload = sidecar.read(sidecar.sidecar_path(flick))
            assert video_kind.geometry_of(payload) == geometries.LANDSCAPE


    def test_a_geometry_is_measured_once(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                video = touch_video(lib.non_ai / "alpha" / "0 unsorted" / "Jane-Doe-scene-7.mp4")

                video_kinds.run(
                    probe=_probe({video.stem: 1800.0}),
                    geometry_probe=_geometries({video.stem: geometries.LANDSCAPE}))
                again = video_kinds.run(probe=_refuses_to_be_called,
                                        geometry_probe=_refuses_to_be_called)

            assert (again.recorded, again.already) == (0, 1)

    def test_a_video_whose_geometry_nothing_could_tell_waits_for_a_run_that_can(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                video = touch_video(lib.non_ai / "alpha" / "0 unsorted" / "Jane-Doe-scene-8.mp4")
                path = sidecar.sidecar_path(video)

                video_kinds.run(probe=_probe({video.stem: 1800.0}),
                                geometry_probe=_geometry_unknown)
                unmeasured = video_kind.geometry_of(sidecar.read(path))
                video_kinds.run(
                    probe=_refuses_to_be_called,
                    geometry_probe=_geometries({video.stem: geometries.PORTRAIT}))

                measured = video_kind.geometry_of(sidecar.read(path))
            assert (unmeasured, measured) == ("", geometries.PORTRAIT)

    def test_measuring_a_geometry_counts_against_the_batch_limit(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE, VIDEO_KIND_PROBES_PER_RUN=1):
                for index in range(3):
                    video = touch_video(lib.non_ai / "alpha" / "0 unsorted" / f"scene-{index}.mp4")
                    write_sidecar(sidecar.sidecar_path(video), video_kind.timed(
                        video_kind.stamped({}, FULL_LENGTH), 1800.0))
                measured = []

                result = video_kinds.run(
                    probe=_refuses_to_be_called,
                    geometry_probe=lambda video: measured.append(video) or geometries.PORTRAIT)

            assert len(measured) == 1
            assert (result.recorded, result.deferred) == (1, 2)


class TestWhatItRefusesToGuess(unittest.TestCase):
    def test_a_clip_nothing_can_measure_waits_for_a_run_that_can_rather_than_record_a_guess_nothing_could_undo(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                _video, path = _scene(lib, "clip_e")

                result = video_kinds.run(probe=_unmeasurable,
                                         geometry_probe=_geometry_unknown)

                assert recorded_kind(sidecar.read(path)) == ""
            assert (result.recorded, result.skipped) == (0, 1)


class TestReachingEveryVideoTheMainFunestraPlays(unittest.TestCase):
    def test_a_folder_holding_no_stage_folders_still_gets_its_kind(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config():
                video = touch_video(lib.non_ai / "loose" / "landscape" / "clip_f_topaz.mp4")

                video_kinds.run(probe=_probe({video.stem: 4.0}),
                                geometry_probe=_geometry_unknown)

                assert recorded_kind(sidecar.read(sidecar.sidecar_path(video))) == EXCERPT

    def test_a_vr_video_kept_on_the_cloud_drive_gets_its_running_time_where_the_library_files_it(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            vr_root = root / "cloud" / "VR"
            video = touch_video(vr_root / "finished" / "scene one.mp4")
            with lib.config(VR_VIDEO_DIR=vr_root):
                video_kinds.run(probe=_probe({video.stem: 1800.0}),
                                geometry_probe=_geometry_unknown)

            recorded = sidecar.read(lib.metadata / "VR" / "finished" / "scene one.json")
            assert video_kind.duration_of(recorded) == 1800.0

    def test_nothing_asks_whether_a_vr_video_is_portrait_or_landscape(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            vr_root = root / "cloud" / "VR"
            video = touch_video(vr_root / "finished" / "scene one.mp4")
            with lib.config(VR_VIDEO_DIR=vr_root):
                result = video_kinds.run(probe=_probe({video.stem: 1800.0}),
                                         geometry_probe=_refuses_to_be_called)

            assert result.recorded == 1

    def test_a_vr_video_whose_running_time_is_on_file_is_known_and_owes_nothing(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            vr_root = root / "cloud" / "VR"
            touch_video(vr_root / "finished" / "scene one.mp4")
            write_sidecar(lib.metadata / "VR" / "finished" / "scene one.json",
                          video_kind.timed(video_kind.stamped({}, FULL_LENGTH), 1800.0))
            with lib.config(VR_VIDEO_DIR=vr_root):
                result = video_kinds.run(probe=_refuses_to_be_called,
                                         geometry_probe=_refuses_to_be_called)

            assert (result.already, result.deferred) == (1, 0)

    def test_nothing_is_asked_of_the_cloud_drive_while_it_is_not_there(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(VR_VIDEO_DIR=a_drive_that_is_not_there() / "VR"):
                result = video_kinds.run(probe=_refuses_to_be_called,
                                         geometry_probe=_refuses_to_be_called)

            assert result == video_kinds.VideoKindsResult()

    def test_a_run_asks_the_cloud_drive_about_only_so_many_vr_videos_while_the_headset_may_stream_from_it(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            vr_root = root / "cloud" / "VR"
            for index in range(5):
                touch_video(vr_root / "finished" / f"scene {index}.mp4")
            measured = []
            with lib.config(VR_VIDEO_DIR=vr_root, CLOUD_DRIVE_PROBES_PER_RUN=2):
                result = video_kinds.run(probe=lambda video: measured.append(video) or 1800.0,
                                         geometry_probe=_refuses_to_be_called)

            assert (len(measured), result.recorded, result.deferred) == (2, 2, 3)

    def test_a_vr_video_the_cloud_drive_gives_no_answer_about_ends_its_asking_for_the_run(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            vr_root = root / "cloud" / "VR"
            for index in range(3):
                touch_video(vr_root / "finished" / f"scene {index}.mp4")
            asked = []
            with lib.config(VR_VIDEO_DIR=vr_root):
                result = video_kinds.run(probe=asked.append,
                                         geometry_probe=_refuses_to_be_called)

            assert (len(asked), result.skipped, result.deferred) == (1, 1, 2)


class TestNotHoldingTheRestOfThePipelineUp(unittest.TestCase):

    def test_a_run_measures_no_more_than_the_batch_limit(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(VIDEO_KIND_PROBES_PER_RUN=2):
                for index in range(5):
                    _scene_with_geometry(lib, f"clip_{index}")
                measured = []

                first = video_kinds.run(probe=lambda video: measured.append(video) or 4.0,
                                        geometry_probe=_geometry_unknown)
                second = video_kinds.run(probe=lambda video: measured.append(video) or 4.0,
                                         geometry_probe=_geometry_unknown)
                third = video_kinds.run(probe=lambda video: measured.append(video) or 4.0,
                                        geometry_probe=_geometry_unknown)

            assert [first.recorded, second.recorded, third.recorded] == [2, 2, 1]
            assert len(measured) == 5

    def test_the_ones_it_did_not_reach_are_not_counted_as_known(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(VIDEO_KIND_PROBES_PER_RUN=1):
                for index in range(3):
                    _scene_with_geometry(lib, f"clip_{index}")

                result = video_kinds.run(probe=_probe({f"clip_{i}": 4.0 for i in range(3)}),
                                         geometry_probe=_geometry_unknown)

            assert (result.recorded, result.already, result.deferred) == (1, 0, 2)

    def test_the_free_answers_are_not_held_back_by_it(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(VIDEO_KIND_PROBES_PER_RUN=0):
                clip = touch_video(lib.genau_flicks / "loop_3_topaz.mp4")
                _scene_with_geometry(lib, "clip_g")

                result = video_kinds.run(probe=_refuses_to_be_called,
                                         geometry_probe=_refuses_to_be_called)

                assert recorded_kind(sidecar.read(sidecar.sidecar_path(clip))) == GENAU_FLICK
            assert (result.recorded, result.deferred) == (1, 1)


class TestAnAnswerThatCostsNothingIsAskedAgain(unittest.TestCase):
    def test_a_scene_the_overlay_later_declares_an_excerpt_is_corrected(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            video = lib.non_ai / "alpha" / "excerpts" / "0 unsorted" / "Ada-Roe-7.mp4"
            with lib.config(GENAU_SOURCE):
                touch_video(video)
                video_kinds.run(probe=_probe({video.stem: 900.0}),
                                geometry_probe=_geometry_unknown)
                assert recorded_kind(sidecar.read(sidecar.sidecar_path(video))) == FULL_LENGTH

            with lib.config(GENAU_SOURCE, CLIP_FOLDERS=("2D/non_AI/alpha/excerpts",)):
                result = video_kinds.run(probe=_refuses_to_be_called,
                                         geometry_probe=_geometry_unknown)

                assert recorded_kind(sidecar.read(sidecar.sidecar_path(video))) == EXCERPT
            assert (result.recorded, result.already) == (1, 0)

    def test_a_scene_carved_after_it_was_recorded_is_corrected_too(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            video = lib.non_ai / "alpha" / "0 unsorted" / "Jane-Doe-scene-3.mp4"
            with lib.config(GENAU_SOURCE):
                touch_video(video)
                video_kinds.run(probe=_probe({video.stem: 900.0}),
                                geometry_probe=_geometry_unknown)

                path = sidecar.sidecar_path(video)
                write_sidecar(path, dict(sidecar.read(path), clip={"index": 3}))
                video_kinds.run(probe=_refuses_to_be_called, geometry_probe=_geometry_unknown)

                assert recorded_kind(sidecar.read(path)) == EXCERPT

    def test_a_scene_that_is_no_longer_an_excerpt_is_reclassified(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            video = lib.non_ai / "alpha" / "excerpts" / "0 unsorted" / "Ada-Roe-8.mp4"
            with lib.config(GENAU_SOURCE, CLIP_FOLDERS=("2D/non_AI/alpha/excerpts",)):
                touch_video(video)
                video_kinds.run(probe=_probe({video.stem: 900.0}),
                                geometry_probe=_geometry_unknown)

            with lib.config(GENAU_SOURCE):
                video_kinds.run(probe=_refuses_to_be_called, geometry_probe=_geometry_unknown)

                assert recorded_kind(sidecar.read(sidecar.sidecar_path(video))) == FULL_LENGTH

    def test_a_measured_video_is_never_probed_again(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                _scene_with_geometry(lib, "clip_h")

                video_kinds.run(probe=_probe({"clip_h": 4.0}),
                                geometry_probe=_geometry_unknown)
                again = video_kinds.run(probe=_refuses_to_be_called,
                                        geometry_probe=_refuses_to_be_called)

            assert (again.recorded, again.already) == (0, 1)


class TestFindingTheExcerptFoldersItself(unittest.TestCase):
    def _batch(self, lib, folder, name, carved=False):
        video = touch_video(lib.non_ai / "alpha" / folder / "0 unsorted" / name)
        if carved:
            with lib.config(GENAU_SOURCE):
                write_sidecar(sidecar.sidecar_path(video), {"clip": {"index": 1}})
        return video

    def test_a_folder_holding_the_batchs_carved_scenes_takes_the_rest_with_it(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                carved = [self._batch(lib, "cuts", f"carved-{i}.mp4", carved=True) for i in range(2)]
                unrecorded = self._batch(lib, "cuts", "carved-3.mp4")
                wholes = [self._batch(lib, "wholes", f"whole-{i}.mp4") for i in range(3)]

                video_kinds.run(probe=_probe({v.stem: 900.0 for v in [*carved, unrecorded, *wholes]}),
                                geometry_probe=_geometry_unknown)

                kinds = {
                    v.name: recorded_kind(sidecar.read(sidecar.sidecar_path(v)))
                    for v in [*carved, unrecorded, *wholes]
                }
            assert kinds["carved-3.mp4"] == EXCERPT
            assert kinds["whole-0.mp4"] == FULL_LENGTH

    def test_one_carved_scene_stranded_among_the_wholes_does_not_undo_the_batch_s_cut_folder(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                carved = [self._batch(lib, "cuts", f"carved-{i}.mp4", carved=True) for i in range(3)]
                straggler = self._batch(lib, "wholes", "carved-moved.mp4", carved=True)
                unrecorded = self._batch(lib, "cuts", "carved-4.mp4")
                wholes = [self._batch(lib, "wholes", f"whole-{i}.mp4") for i in range(3)]
                every = [*carved, straggler, unrecorded, *wholes]

                video_kinds.run(probe=_probe({v.stem: 900.0 for v in every}),
                                geometry_probe=_geometry_unknown)

                kinds = {v.name: recorded_kind(sidecar.read(sidecar.sidecar_path(v))) for v in every}
            assert kinds["carved-4.mp4"] == EXCERPT
            assert kinds["whole-0.mp4"] == FULL_LENGTH

    def test_a_batch_that_never_separated_its_cuts_keeps_every_whole_video(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                carved = self._batch(lib, "batch", "carved-1.mp4", carved=True)
                wholes = [self._batch(lib, "batch", f"whole-{i}.mp4") for i in range(3)]

                video_kinds.run(probe=_probe({v.stem: 900.0 for v in [carved, *wholes]}),
                                geometry_probe=_geometry_unknown)

                kinds = {
                    v.name: recorded_kind(sidecar.read(sidecar.sidecar_path(v)))
                    for v in [carved, *wholes]
                }
            assert kinds["carved-1.mp4"] == EXCERPT
            assert [kinds[f"whole-{i}.mp4"] for i in range(3)] == [FULL_LENGTH] * 3

    def test_a_scene_carved_and_filed_beside_its_source_leaves_the_source_whole(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                batch = lib.non_ai / "alpha"
                wholes = [touch_video(batch / "0 unsorted" / f"whole-{i}.mp4") for i in range(3)]
                source = touch_video(batch / "3_good_to_go" / "processed" / "scene.mp4")
                carved = touch_video(batch / "3_good_to_go" / "processed" / "scene-portrait.mp4")
                write_sidecar(sidecar.sidecar_path(carved), {"clip": {"full_video": str(source)}})

                video_kinds.run(probe=_probe({v.stem: 900.0 for v in [*wholes, source, carved]}),
                                geometry_probe=_geometry_unknown)

                kind = recorded_kind(sidecar.read(sidecar.sidecar_path(source)))
            assert kind == FULL_LENGTH


def test_in_a_reorganized_library_the_folder_a_non_ai_video_is_filed_in_says_its_kind_and_its_shape(tmp_path):
    clip = touch_video(tmp_path / "items/originals/videos/2D/portrait/non_AI/clips/other/video one.mp4")
    whole = touch_video(tmp_path / "items/enhanced/videos/2D/landscape/non_AI/full/other/video two_apo8_iris2.mp4")
    filing = library_layout.Filing(tmp_path, reorganized=True)

    with override_config(FILING=filing, VIDEO_LIBRARY_DIR=filing.items, VIDEO_SEARCH_ROOT=tmp_path,
                         METADATA_DIR=filing.records, GENAU_SOURCE=GENAU_SOURCE):
        result = video_kinds.run(probe=_probe({"video one": 30.0, "video two_apo8_iris2": 1800.0}),
                                 geometry_probe=_geometry_unknown)
        recorded = {video: sidecar.read(sidecar.sidecar_path(video)) for video in (clip, whole)}

    assert result.recorded == 2
    assert [recorded_kind(recorded[clip]), recorded_kind(recorded[whole])] == [EXCERPT, FULL_LENGTH]
    assert [video_kind.geometry_of(recorded[clip]), video_kind.geometry_of(recorded[whole])] == [
        "portrait", "landscape"]


class TestSayingGeometryInEveryRecord(unittest.TestCase):
    def test_every_record_saved_under_the_old_word_is_said_with_the_word_geometry(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config(GENAU_SOURCE):
                video = touch_video(lib.non_ai / "bucket" / "scene one.mp4")
                listed = sidecar.sidecar_path(video)
                write_sidecar(listed, {"video": {"orientation": geometries.PORTRAIT, "type": FULL_LENGTH,
                                                 "duration_seconds": 1800.0}})
                unlisted = Path(config.METADATA_DIR) / "trash" / "videos" / "scene two.json"
                write_sidecar(unlisted, {"video": {"orientation": geometries.LANDSCAPE},
                                         "watch": {"skips": 2}})

                result = video_kinds.run(probe=_refuses_to_be_called, geometry_probe=_refuses_to_be_called)

                assert sidecar.read(listed) == {"video": {"geometry": geometries.PORTRAIT, "type": FULL_LENGTH,
                                                          "duration_seconds": 1800.0}}
                assert sidecar.read(unlisted) == {"video": {"geometry": geometries.LANDSCAPE},
                                                  "watch": {"skips": 2}}
            assert result.said_with_the_word_geometry == 2
