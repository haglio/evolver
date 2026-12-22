from __future__ import annotations

from app_support.black_margins import ShownPart
from app_support.measured_margins import RECORD_NAME, measured_margins_in
from app_support.testing import ffprobe_missing

from tasks import fit_videos
from tests.temp_helpers import ReorganizedLibrary, workspace_temp_dir

FULL = "videos/2D/landscape/non_AI/full/bucket"
CUT = "flicks/2D/landscape/non_AI/genaumacher/other"
MADE_HERE = "flicks/2D/portrait/AI/origenerator/other"
LETTERBOXED = ShownPart(1920, 800, 0, 140)


class _Measurer:
    def __init__(self, shown: ShownPart | None = LETTERBOXED) -> None:
        self.measured: list[str] = []
        self._shown = shown

    def __call__(self, video):
        self.measured.append(video.name)
        return self._shown


def test_a_non_ai_video_never_measured_has_its_margins_measured_and_recorded():
    with workspace_temp_dir() as root:
        lib = ReorganizedLibrary(root)
        with lib.config():
            video = lib.filed("originals", FULL, "video one.mp4")
            measurer = _Measurer()

            result = fit_videos.run(measure=measurer)

            assert measured_margins_in(root).known(video) == (True, LETTERBOXED)
        assert measurer.measured == ["video one.mp4"]
        assert result.measured == 1


def test_a_video_whose_margins_are_known_is_not_measured_again():
    with workspace_temp_dir() as root:
        lib = ReorganizedLibrary(root)
        with lib.config():
            video = lib.filed("originals", FULL, "video two.mp4")
            measured_margins_in(root, measure=_Measurer(None)).measure(video)
            measurer = _Measurer()

            result = fit_videos.run(measure=measurer)

            assert measured_margins_in(root).known(video) == (True, None)
        assert measurer.measured == []
        assert (result.measured, result.already) == (0, 1)


def test_genaus_flicks_are_measured_beside_the_non_ai_videos():
    with workspace_temp_dir() as root:
        lib = ReorganizedLibrary(root)
        with lib.config():
            lib.filed("originals", CUT, "loop one.mp4")
            lib.filed("enhanced", MADE_HERE, "loop two_topaz.mp4")
            measurer = _Measurer()

            result = fit_videos.run(measure=measurer)

        assert sorted(measurer.measured) == ["loop one.mp4", "loop two_topaz.mp4"]
        assert result.measured == 2


def test_a_vr_video_is_never_measured_since_no_funestra_plays_it_flat():
    with workspace_temp_dir() as root:
        lib = ReorganizedLibrary(root)
        with lib.config():
            lib.filed("originals", "flicks/VR/equirect_180_sbs/non_AI/genaumacher/other", "loop three.mp4")
            measurer = _Measurer()

            result = fit_videos.run(measure=measurer)

        assert measurer.measured == []
        assert result.measured == 0


def test_a_video_outside_the_vr_folders_is_measured_whatever_its_name_says():
    with workspace_temp_dir() as root:
        lib = ReorganizedLibrary(root)
        with lib.config():
            lib.filed("originals", FULL, "video four_180_sbs.mp4")
            measurer = _Measurer()

            result = fit_videos.run(measure=measurer)

        assert measurer.measured == ["video four_180_sbs.mp4"]
        assert result.measured == 1


def test_a_run_measures_no_more_videos_than_its_budget_and_leaves_the_rest_for_the_next():
    with workspace_temp_dir() as root:
        lib = ReorganizedLibrary(root)
        with lib.config():
            for name in ("video five", "video six", "video seven"):
                lib.filed("originals", FULL, f"{name}.mp4")
            measurer = _Measurer()

            result = fit_videos.run(measure=measurer, measurements_per_run=2)

        assert len(measurer.measured) == 2
        assert (result.measured, result.deferred) == (2, 1)


def test_the_run_counts_how_many_of_the_videos_it_measured_had_black_margins():
    with workspace_temp_dir() as root:
        lib = ReorganizedLibrary(root)
        with lib.config():
            lib.filed("originals", FULL, "letterboxed.mp4")
            lib.filed("originals", FULL, "edge to edge.mp4")

            result = fit_videos.run(measure=lambda video: LETTERBOXED if video.stem == "letterboxed" else None)

        assert (result.measured, result.with_margins) == (2, 1)


def test_a_measurement_the_record_could_not_take_is_left_for_a_later_run_and_the_rest_go_on():
    with workspace_temp_dir() as root:
        lib = ReorganizedLibrary(root)
        with lib.config():
            lib.filed("originals", FULL, "video one.mp4")
            lib.filed("originals", FULL, "video two.mp4")
            (root / "app_data" / "funestra" / RECORD_NAME).mkdir(parents=True)
            measurer = _Measurer()

            result = fit_videos.run(measure=measurer)

        assert sorted(measurer.measured) == ["video one.mp4", "video two.mp4"]
        assert (result.measured, result.unrecorded, result.ok, result.needs_an_eye) == (2, 2, True, True)


def test_a_video_that_gives_no_answer_is_left_for_a_later_run_and_not_recorded():
    with workspace_temp_dir() as root:
        lib = ReorganizedLibrary(root)
        with lib.config(), ffprobe_missing():
            video = lib.filed("originals", FULL, "video three.mp4")

            result = fit_videos.run()

            assert measured_margins_in(root).known(video) == (False, None)
        assert (result.measured, result.deferred, result.unrecorded) == (0, 1, 0)
