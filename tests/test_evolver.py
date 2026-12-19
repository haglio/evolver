from __future__ import annotations

import itertools
import json
import logging
import os
import subprocess
import sys
import tempfile
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from app_support import gallery_rows
from app_support.library_layout import Filing

import config
import evolver
from check_correspondence import CorrespondenceResult
from gui.run_record import RunRecord
from tasks import nonai_upscale, origenerator_commands
from tasks.nonai_upscale import NonAiUpscaleResult
from tasks.origenerator_commands import DowntimeResult, GalleryRecords
from tasks.scripts_sync import ScriptsSyncResult
from tasks.stray_files import StrayFilesResult
from tests.temp_helpers import LaneLibrary, override_config, touch_video, workspace_temp_dir
from util import run_lock, run_log, sidecar
from util.sidecar import sidecar_path
from util.stage_result import StageResult

WHAT_LOGGING_ENDS_A_LINE_WITH = os.linesep.encode("ascii")


@dataclass
class _Heard(StageResult):
    unexpected_library_changes: tuple[str, ...] = ()


@dataclass
class _Done(StageResult):
    went_wrong: bool = False
    wants_an_eye: bool = False

    @property
    def ok(self) -> bool:
        return not self.went_wrong

    @property
    def needs_an_eye(self) -> bool:
        return self.wants_an_eye


def _made_up(key: str, run=None) -> evolver.Stage:
    return evolver.Stage(key, f"Made-up {key}", f"A stage made up for a test: {key}",
                         (0x10, 0x20, 0x30), run=run or (lambda _: _Done()))


def _a_lock_the_running_evolver_does_not_hold():
    return override_config(PIPELINE_LOCK_FILE=Path(tempfile.gettempdir()) / "evolver-tests"
                           / f"pipeline-{uuid.uuid4().hex}.lock")


def _run(*stages: evolver.Stage, **listeners) -> evolver.PipelineResult:
    with _a_lock_the_running_evolver_does_not_hold():
        return evolver.run_pipeline(stages=stages, **listeners)


def _with_their_work_left_undone(stages=evolver.STAGES) -> tuple[evolver.Stage, ...]:
    return tuple(replace(stage, run=lambda _: _Done()) for stage in stages)


def _stage(key: str) -> evolver.Stage:
    return next(stage for stage in evolver.STAGES if stage.key == key)


def _statuses(result: evolver.PipelineResult) -> dict[str, str]:
    return {record.name: record.status for record in result.stages}


@contextmanager
def _writing_info_lines_like_the_banner_to(log: Path):
    handler = logging.FileHandler(log, encoding="utf-8")
    logger = logging.getLogger("evolver")
    logger.addHandler(handler)
    previous_level = logger.level
    logger.setLevel(logging.INFO)
    try:
        with patch.object(config, "LOG_FILE", log):
            yield
    finally:
        logger.setLevel(previous_level)
        logger.removeHandler(handler)
        handler.close()


class TestTheListOfStagesRunsItself:
    def test_the_stages_run_in_the_order_the_list_gives_them(self):
        result = _run(_made_up("first"), _made_up("second"), _made_up("third"))

        assert [record.name for record in result.stages] == ["first", "second", "third"]

    def test_a_stage_added_to_the_list_runs_in_its_place_and_reaches_the_run_record(self):
        ran = []
        added = evolver.Stage("tidy_example", "Tidy Example", "Tidy the example folder",
                              (0x40, 0x50, 0x60), run=lambda _: ran.append("tidied") or _Done())

        record = RunRecord.from_pipeline_result(_run(_made_up("before"), added, _made_up("after")))

        assert ran == ["tidied"]
        assert [stage["name"] for stage in record.stages] == ["before", "tidy_example", "after"]
        assert record.stages[1]["status"] == "completed"
        assert record.stages[1]["result"] == {"went_wrong": False, "wants_an_eye": False}

    def test_the_pipeline_runs_every_stage_of_its_own_list_in_that_order(self):
        result = _run(*_with_their_work_left_undone())

        assert [record.name for record in result.stages] == list(evolver.ALL_STAGES)

    def test_each_stage_sees_how_the_stages_before_it_went(self):
        seen = []

        def look_back(this_run: evolver.ThisRun) -> _Done:
            seen.append((this_run.outcome_of("first"), this_run.outcome_of("second"),
                         this_run.outcome_of("third")))
            return _Done()

        _run(_made_up("first", run=lambda _: _Done(wants_an_eye=True)),
             _made_up("second", run=lambda _: evolver.Skipped("nothing to do")),
             _made_up("third", run=look_back))

        assert seen == [(_Done(wants_an_eye=True), evolver.Skipped("nothing to do"), None)]

    def test_each_stage_is_announced_as_it_starts(self):
        started = []

        _run(_made_up("first"), _made_up("second"), on_stage_start=started.append)

        assert started == ["first", "second"]

    def test_the_run_is_announced_with_the_start_its_record_will_carry_before_any_stage(self):
        heard = []

        result = _run(_made_up("first"), on_run_start=lambda *begun: heard.append(begun),
                      on_stage_start=heard.append)

        assert heard == [(result.started_at, result.log_start), "first"]

    def test_each_stage_reports_what_it_did_how_long_it_took_and_how_it_went(self):
        did = _Done(wants_an_eye=True)
        completed = Mock()

        _run(_made_up("first", run=lambda _: did), on_stage_complete=completed)

        [record] = completed.call_args.args
        assert (record.name, record.result, record.status) == ("first", did, "warning")
        assert isinstance(record.duration_seconds, float)

    def test_a_stage_that_has_nothing_to_do_is_recorded_as_skipped_with_its_reason(self):
        completed = Mock()

        result = _run(_made_up("first", run=lambda _: evolver.Skipped("no_pending_work")),
                      on_stage_complete=completed)

        record = result.stages[0]
        assert (record.status, record.skip_reason, record.duration_seconds, record.result) == (
            "skipped", "no_pending_work", 0.0, None)
        completed.assert_called_once_with(record)

    def test_a_stage_whose_result_says_it_had_to_wait_is_recorded_as_skipped_with_that_reason(self):
        result = _run(_made_up("first", run=lambda _: DowntimeResult(origenerator_open=True)))

        record = result.stages[0]
        assert (record.status, record.skip_reason) == ("skipped", "origenerator_open")

    def test_a_stage_whose_origenerator_step_ran_out_of_time_is_recorded_as_having_run_out(self):
        def never_answers(args, **options):
            raise subprocess.TimeoutExpired(args, options["timeout"])

        def telling_the_gallery(_this_run):
            with workspace_temp_dir() as checkout:
                (Path(checkout) / gallery_rows.CONTRACT_FILE).write_text(json.dumps(
                    {"outside_video_entries_command": [".venv/Scripts/python.exe", "-m", "x"]}),
                    encoding="utf-8")
                told = origenerator_commands.write_gallery_entries(Path(checkout),
                                                                   runner=never_answers)
            return _Done(went_wrong=not told)

        result = _run(_made_up("telling", run=telling_the_gallery), _made_up("after"))

        assert [record.ran_out_of_time for record in result.stages] == [True, False]

    def test_a_clean_run_reports_every_stage_it_ran_and_no_errors(self):
        result = _run(_made_up("first"), _made_up("second"))

        assert isinstance(result, evolver.PipelineResult)
        assert not result.has_errors
        assert _statuses(result) == {"first": "completed", "second": "completed"}

    def test_a_stage_that_went_wrong_is_the_one_marked_error_and_the_run_has_errors(self):
        result = _run(_made_up("first"), _made_up("second", run=lambda _: _Done(went_wrong=True)),
                      _made_up("third"))

        assert result.has_errors
        assert _statuses(result) == {"first": "completed", "second": "error", "third": "completed"}

    def test_a_stage_that_wants_an_eye_warns_instead_of_failing(self):
        result = _run(_made_up("first", run=lambda _: _Done(wants_an_eye=True)))

        assert _statuses(result) == {"first": "warning"}
        assert not result.has_errors

    def test_going_wrong_outranks_wanting_an_eye_on_the_same_stage(self):
        result = _run(_made_up("first", run=lambda _: _Done(went_wrong=True, wants_an_eye=True)))

        assert _statuses(result) == {"first": "error"}

    def test_origenerator_not_answering_fails_the_run(self):
        result = _run(replace(_stage("origenerator_downtime"),
                              run=lambda _: DowntimeResult(failed=True)))

        assert _statuses(result) == {"origenerator_downtime": "error"}, (
            "the work Origenerator leaves for while it is closed would otherwise stop unseen")

    def test_a_stray_file_only_reported_fails_the_run(self):
        result = _run(replace(_stage("strays"),
                              run=lambda _: StrayFilesResult(reported=["notes.txt"])))

        assert _statuses(result) == {"strays": "error"}, (
            "a file Evolver cannot put right waits on him, and only a failure gets seen")
        assert result.has_errors

    def test_skips_alone_do_not_make_a_run_a_failure(self):
        result = _run(_made_up("first", run=lambda _: evolver.Skipped("cpu_busy")),
                      _made_up("second", run=lambda _: evolver.Skipped("upscale_pending")))

        assert _statuses(result) == {"first": "skipped", "second": "skipped"}
        assert not result.has_errors

    def test_duration_seconds_is_positive(self):
        a_clock_finer_than_any_mocked_run = itertools.count(start=1.0, step=1.0)
        with patch("evolver.time.monotonic", lambda: next(a_clock_finer_than_any_mocked_run)):
            result = _run(_made_up("first"))

        assert result.duration_seconds > 0.0

    def test_the_run_marks_its_own_stretch_of_the_log(self, tmp_path):
        log = tmp_path / "evolver.log"
        log.write_bytes(b"[2026-07-25 08:10:02] an earlier run" + WHAT_LOGGING_ENDS_A_LINE_WITH)
        with _writing_info_lines_like_the_banner_to(log):
            result = _run(_made_up("first"))

        text = run_log.read_run(log, run_log.run_id(result.started_at),
                                result.log_start, result.log_end)
        assert text is not None, (
            "what a run's stages said is only in this log, which is never rotated, so a run has "
            "to be found in it by its mark")
        assert "an earlier run" not in text

    def test_the_runs_stretch_ends_after_the_last_line_its_stages_logged(self, tmp_path):
        log = tmp_path / "evolver.log"

        def says_its_line(_):
            logging.getLogger("evolver.made_up").info("the last stage's line")
            return _Done()

        with _writing_info_lines_like_the_banner_to(log):
            result = _run(_made_up("first"), _made_up("last", run=says_its_line))

        text = run_log.read_run(log, run_log.run_id(result.started_at),
                                result.log_start, result.log_end)
        assert "the last stage's line" in text

    def test_a_log_it_cannot_measure_leaves_the_mark_unset(self):
        missing = Path("no-such-directory") / "evolver.log"
        with patch.object(config, "LOG_FILE", missing):
            result = _run(_made_up("first"))

        assert (result.log_start, result.log_end) == (None, None)


class TestReadsSharedBetweenStages:
    def test_stages_that_move_no_videos_read_each_sidecar_once_between_them(self, monkeypatch):
        reads = []
        monkeypatch.setattr(sidecar, "read_json_or_empty", lambda path: reads.append(path) or {})
        records = [Path(f"video {number}.json") for number in range(4)]

        def reading(_):
            for record in records:
                sidecar.read(record)
            return _Done()

        _run(*(replace(_made_up(key, run=reading), moves_no_videos=True)
               for key in ("first", "second", "third")))

        assert reads == records

    def test_a_stage_that_may_move_videos_reads_afresh_and_makes_the_next_stage_read_afresh(
            self, monkeypatch):
        reads = []
        monkeypatch.setattr(sidecar, "read_json_or_empty", lambda path: reads.append(path) or {})
        record = Path("video.json")

        def reading(_):
            sidecar.read(record)
            sidecar.read(record)
            return _Done()

        _run(replace(_made_up("first", run=reading), moves_no_videos=True),
             _made_up("mover", run=reading),
             replace(_made_up("after", run=reading), moves_no_videos=True))

        assert reads == [record] * 4


class TestAStageHearsWhatItsProgramChangedBeyondItsWork:
    def test_changes_a_stage_hears_of_from_the_program_it_ran_are_reported(self):
        told = []

        def told_by_its_program(_this_run):
            return _Heard(unexpected_library_changes=("video one.mp4 was moved",))

        _run(_made_up("asker", run=told_by_its_program), tell_of_changes=told.append)

        assert told == ["video one.mp4 was moved"]


class TestCooperativeStop:
    def test_a_stop_asked_mid_stage_lets_that_stage_finish(self):
        asked = []

        result = _run(_made_up("first", run=lambda _: asked.append("stop") or _Done()),
                      _made_up("second"), _made_up("third"),
                      should_stop=lambda: bool(asked))

        assert _statuses(result) == {"first": "completed"}, (
            "a stage cut off mid-move would leave a video half moved")

    def test_a_stop_that_is_never_requested_changes_nothing(self):
        result = _run(_made_up("first"), _made_up("second"), should_stop=lambda: False)

        assert [record.name for record in result.stages] == ["first", "second"]


class TestEachStagesWork:
    @pytest.mark.parametrize(("key", "work", "settings"), [
        pytest.param("strays", "evolver.stray_files.run", {}, id="strays"),
        pytest.param("metadata", "evolver.prompt_scrape.run", {"reorganized_items": None}, id="metadata"),

        pytest.param("sort", "evolver.sort.run", {}, id="sort"),
        pytest.param("origenerator_downtime", "evolver.origenerator_commands.run_downtime", {},
                     id="origenerator_downtime"),
        pytest.param("watch_weights", "evolver.watch_weights.run",
                     {"tell_the_gallery": evolver.origenerator_commands.write_gallery_entries},
                     id="watch_weights tells origenerator's gallery"),
        pytest.param("bookmarks", "evolver.bookmarks_sync.run", {}, id="bookmarks"),
        pytest.param("clip_scripts", "evolver.clip_scripts.run", {}, id="clip_scripts"),
        pytest.param("scene_scripts", "evolver.scene_scripts.run", {}, id="scene_scripts"),
        pytest.param("scripts", "evolver.scripts_sync.run", {"show_popup": True},
                     id="scripts shows its popup"),
        pytest.param("video_types", "evolver.video_kinds.run", {}, id="video_types"),
        pytest.param("provenance", "evolver.provenance_sweep.run", {}, id="provenance"),
        pytest.param("fit_videos", "evolver.fit_videos.run", {}, id="fit_videos"),
        pytest.param("dupes", "evolver.check_duplicate_sizes.run", {"show_popup": True},
                     id="dupes shows its popup"),
    ])
    def test_each_stage_runs_its_own_work_and_hands_back_what_it_did(self, key, work, settings):
        did = _Done()
        with patch(work, return_value=did) as done:
            assert _stage(key).run(evolver.ThisRun()) is did

        done.assert_called_once_with(**settings)

    def test_sort_inbox_files_the_arrivals_of_a_reorganized_library(self):
        did = _Done()
        library = Path("C:/a library")
        with override_config(FILING=Filing(library, reorganized=True)),                 patch("evolver.arrivals.run", return_value=did) as done:
            assert _stage("sort").run(evolver.ThisRun()) is did

        done.assert_called_once_with(library / "items")

    def test_the_prompt_transfer_is_handed_the_items_of_a_reorganized_library(self):
        library = Path("C:/a library")
        with override_config(FILING=Filing(library, reorganized=True)), \
                patch("evolver.prompt_scrape.run", return_value=_Done()) as done:
            _stage("metadata").run(evolver.ThisRun())

        done.assert_called_once_with(reorganized_items=library / "items")

    def test_the_scripts_sync_hands_back_nothing_done_in_a_reorganized_library(self):
        with override_config(FILING=Filing(Path("C:/a library"), reorganized=True)), \
                patch("evolver.scripts_sync.run") as todays:
            did = _stage("scripts").run(evolver.ThisRun())

        todays.assert_not_called()
        assert did == ScriptsSyncResult()


def _after(**outcomes) -> evolver.ThisRun:
    return evolver.ThisRun(outcomes=dict(outcomes))


class TestTheMakeFunscriptsStage:
    def test_holds_off_with_the_reason_goblinscript_gives(self):
        with patch("evolver.funscript_drafts.hold_off_reason", return_value="goblinscript_failed"), \
             patch("evolver.funscript_drafts.run") as drafted:
            outcome = _stage("funscript_drafts").run(evolver.ThisRun())

        assert outcome == evolver.Skipped("goblinscript_failed")
        drafted.assert_not_called()

    def test_waits_while_origenerator_trains_a_lora_on_the_graphics_card(self):
        with patch("evolver.funscript_drafts.hold_off_reason", return_value=""), \
             patch("evolver.funscript_drafts.run") as drafted:
            outcome = _stage("funscript_drafts").run(_after(
                origenerator_downtime=DowntimeResult(holds_the_graphics_card=True)))

        assert outcome == evolver.Skipped("origenerator_training")
        drafted.assert_not_called()

    def test_otherwise_drafts_with_goblinscript_where_the_settings_put_it(self, tmp_path):
        did = _Done()
        with patch("evolver.config.GOBLINSCRIPT_DIR", tmp_path / "goblin"), \
             patch("evolver.config.LOCAL_STATE_DIR", tmp_path / "state"), \
             patch("evolver.config.VIDEO_LIBRARY_DIR", tmp_path / "videos"), \
             patch("evolver.config.SORTED_DIR", tmp_path / "videos" / "sorted"), \
             patch("evolver.config.ORIGENERATOR_DB_PATH", tmp_path / "gallery.db"), \
             patch("evolver.config.ORIGENERATOR_VIDEOS_DIR", tmp_path / "made videos"), \
             patch("evolver.config.ORIGENERATOR_SCRIPTS_DIR", tmp_path / "made scripts"), \
             patch("evolver.config.VIDEO_ACTIONS_GIVEN_NO_FUNSCRIPT", frozenset({"alpha"})), \
             patch("evolver.funscript_drafts.hold_off_reason", return_value=""), \
             patch("evolver.funscript_drafts.run", return_value=did) as drafted:
            outcome = _stage("funscript_drafts").run(evolver.ThisRun())

        assert outcome is did
        drafted.assert_called_once_with(
            library=evolver.funscript_drafts.Library(
                videos=tmp_path / "videos", sorted_videos=tmp_path / "videos" / "sorted",
                gallery=tmp_path / "gallery.db", origenerator_videos=tmp_path / "made videos",
                origenerator_scripts=tmp_path / "made scripts", actions_given_no_funscript=frozenset({"alpha"})),
            goblin=evolver.funscript_drafts.Goblin(tmp_path / "goblin"),
            drafting=evolver.funscript_drafts.Drafting.kept_in(tmp_path / "state"))


def _the_non_ai_mode(this_run: evolver.ThisRun, *, cpu_busy=False) -> nonai_upscale.RunMode:
    with patch("evolver.nonai_upscale.run", return_value=NonAiUpscaleResult()) as run, \
         patch("evolver._should_skip_upscale_due_to_cpu", return_value=cpu_busy):
        _stage("upscale_non_ai").run(this_run)
    return run.call_args.kwargs["mode"]


class TestTheNonAiUpscaleStage:
    def test_a_command_line_run_neither_starts_nor_stops_nor_manages_its_encodes(self):
        assert _the_non_ai_mode(evolver.ThisRun()) == nonai_upscale.RunMode(
            allow_start=False, stop=False, presence_managed=False, take_requests=False)

    def test_switched_on_it_starts_with_no_ai_video_to_wait_for(self):
        assert _the_non_ai_mode(evolver.ThisRun(nonai_enabled=True)) == nonai_upscale.RunMode(
            allow_start=True, stop=False, presence_managed=True, take_requests=True)

    def test_switched_on_it_never_starts_while_the_computer_is_busy(self):
        assert _the_non_ai_mode(evolver.ThisRun(nonai_enabled=True), cpu_busy=True) == nonai_upscale.RunMode(
            allow_start=False, stop=False, presence_managed=True, take_requests=True)

    def test_switched_off_it_stops_the_encode_under_way(self):
        assert _the_non_ai_mode(evolver.ThisRun(nonai_enabled=False)) == nonai_upscale.RunMode(
            allow_start=False, stop=True, presence_managed=False, take_requests=True)


class TestTheCorrespondenceCheck:
    def test_it_checks_with_its_popup_whatever_is_still_to_be_enhanced(self):
        checked = CorrespondenceResult(sorted_count=1, upscale_count=1)
        with patch("evolver.check_correspondence.run", return_value=checked) as check:
            outcome = _stage("verify").run(evolver.ThisRun())

        assert outcome is checked
        check.assert_called_once_with(show_popup=True, reorganized_items=None)


class TestEvolverMain:
    def _main(self, *stages: evolver.Stage, dependencies=None) -> int:
        with _a_lock_the_running_evolver_does_not_hold(), patch("evolver.setup_logging"), \
             patch("evolver.check_dependencies", dependencies or Mock()), \
             pytest.raises(SystemExit) as exited:
            evolver.main(stages=stages)
        return exited.value.code

    def test_exits_nonzero_on_dependency_check_failure(self):
        ran = []

        code = self._main(_made_up("first", run=lambda _: ran.append(1) or _Done()),
                          dependencies=Mock(side_effect=RuntimeError("ffprobe not found")))

        assert code == 1
        assert ran == []

    def test_a_dependency_failure_logs_the_failing_checks_traceback(self, caplog):
        def the_ffmpeg_check():
            raise RuntimeError("not found")

        with caplog.at_level(logging.ERROR):
            self._main(_made_up("first"), dependencies=the_ffmpeg_check)

        failures = [record for record in caplog.records
                    if "Dependency check failed" in record.getMessage()]
        assert len(failures) == 1
        assert failures[0].exc_info
        assert "the_ffmpeg_check" in logging.Formatter().formatException(failures[0].exc_info), (
            "which check raised is the whole of the diagnosis")

    def test_exits_zero_when_every_stage_went_well(self):
        assert self._main(_made_up("first"), _made_up("second")) == 0

    def test_a_stage_that_went_wrong_exits_nonzero(self):
        assert self._main(_made_up("first", run=lambda _: _Done(went_wrong=True))) == 1

    def test_exits_zero_when_a_stage_was_only_held_back(self):
        assert self._main(_made_up("first", run=lambda _: _Done(wants_an_eye=True)),
                          _made_up("second", run=lambda _: evolver.Skipped("cpu_busy"))) == 0


class TestCheckDependencies:
    def test_an_ffprobe_exiting_nonzero_raises_runtime_error(self):
        def ffprobe_exiting_nonzero(args, *, check, **_kwargs):
            if check:
                raise subprocess.CalledProcessError(1, args)
            return Mock(returncode=1)

        with patch("evolver.subprocess.run", ffprobe_exiting_nonzero), \
             patch("evolver.topaz.ffmpeg", return_value=sys.executable), \
             pytest.raises(RuntimeError, match="ffprobe"):
            evolver.check_dependencies()

    def test_ffprobe_check_passes_create_no_window(self):
        with patch("evolver.subprocess.run") as mock_run, \
             patch("evolver.topaz.ffmpeg", return_value=sys.executable):
            mock_run.return_value = Mock(returncode=0)
            evolver.check_dependencies()
            kwargs = mock_run.call_args.kwargs
            assert "creationflags" in kwargs
            assert kwargs["creationflags"] & subprocess.CREATE_NO_WINDOW


class TestCpuBusySkip:
    def _verdict(self, probe: Mock) -> bool:
        with patch("evolver.system_resources.measure_cpu_busy_percent", probe):
            return evolver._should_skip_upscale_due_to_cpu(logging.getLogger("test"))

    def test_skips_when_the_sample_reaches_the_threshold(self):
        assert self._verdict(Mock(return_value=config.CPU_BUSY_SKIP_THRESHOLD_PCT)) is True

    def test_runs_when_the_sample_is_under_the_threshold(self):
        assert self._verdict(Mock(return_value=config.CPU_BUSY_SKIP_THRESHOLD_PCT - 0.1)) is False

    def test_runs_when_the_probe_fails(self):
        assert self._verdict(Mock(side_effect=OSError("no counter"))) is False

    def test_samples_for_the_configured_window(self):
        probe = Mock(return_value=0.0)
        self._verdict(probe)
        probe.assert_called_once_with(config.CPU_BUSY_SKIP_SAMPLE_SECONDS)


@contextmanager
def _isolated_root_logger():
    root = logging.getLogger()
    before, level = list(root.handlers), root.level
    try:
        yield root
    finally:
        for handler in list(root.handlers):
            if handler not in before:
                root.removeHandler(handler)
                handler.close()
        root.handlers[:] = before
        root.setLevel(level)


class TestSetupLogging:
    def test_writes_the_log_when_something_configured_logging_first(self):
        with workspace_temp_dir() as folder, _isolated_root_logger() as root:
            root.addHandler(logging.NullHandler())
            log_file = folder / "evolver.log"
            with override_config(LOG_FILE=log_file):
                evolver.setup_logging()
            logging.getLogger("evolver.test").info("a line the pipeline wrote")
            for handler in root.handlers:
                handler.flush()

            assert "a line the pipeline wrote" in log_file.read_text(encoding="utf-8"), (
                "the error popups send him to this log")

    def test_a_second_run_does_not_write_every_line_twice(self):
        with workspace_temp_dir() as folder, _isolated_root_logger() as root:
            log_file = folder / "evolver.log"
            with override_config(LOG_FILE=log_file):
                evolver.setup_logging()
                evolver.setup_logging()
            logging.getLogger("evolver.test").info("one line")
            for handler in root.handlers:
                handler.flush()

            assert log_file.read_text(encoding="utf-8").count("one line") == 1


class TestTheWindowsDoorToTheQueue:
    def test_the_lineup_is_the_queues_own(self):
        with patch("tasks.nonai_upscale_queue.current") as queue:
            assert evolver.upscale_queue() is queue.return_value
        queue.assert_called_once_with()

    def test_rearranging_pins_the_videos_in_the_configured_pin_list(self):
        with patch("tasks.nonai_queue.pin_ahead") as pin_ahead, \
             override_config(NONAI_PIN_LIST=Path("next.txt")):
            evolver.arrange_upscale_queue(["lagoon/0 unsorted/a.mp4"])
        pin_ahead.assert_called_once_with(Path("next.txt"), ["lagoon/0 unsorted/a.mp4"])

    def test_asking_for_one_now_reaches_the_stage(self):
        with patch("tasks.nonai_request.request_now") as request_now:
            evolver.upscale_now("lagoon/0 unsorted/a.mp4")
        request_now.assert_called_once_with("lagoon/0 unsorted/a.mp4")

    def test_putting_one_first_reaches_the_stage(self):
        with patch("tasks.nonai_request.put_first") as put_first:
            evolver.upscale_next("lagoon/0 unsorted/a.mp4")
        put_first.assert_called_once_with("lagoon/0 unsorted/a.mp4")

    def test_withdrawing_the_ask_reaches_the_stage(self):
        with patch("tasks.nonai_request.withdraw_request") as withdraw_request:
            evolver.withdraw_upscale_now()
        withdraw_request.assert_called_once_with()


def _a_record_for(video: Path) -> Path:
    record = sidecar_path(video)
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text("{}", encoding="utf-8")
    return record


def _a_run(lib: LaneLibrary) -> None:
    with lib.config():
        _run(*_with_their_work_left_undone())


class TestWhatIsMarkedTrash:
    def test_a_run_leaves_a_flick_genau_marked_trash_where_it_is_with_its_record(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config():
                marked = touch_video(lib.genau_trash / "loop_7_topaz.mp4")
                record = _a_record_for(lib.genau_flicks / marked.name)

            _a_run(lib)

            assert marked.exists()
            assert record.exists()

    def test_a_run_leaves_the_record_of_every_other_video_that_shares_its_name(self):
        with workspace_temp_dir() as root:
            lib = LaneLibrary(root)
            with lib.config():
                touch_video(lib.genau_trash / "scene one.mp4")
                touch_video(lib.genau_trash / "loop_8_topaz.mp4")
                full_scene = _a_record_for(
                    touch_video(lib.non_ai / "example-bucket" / "full" / "scene one.mp4"))
                landscape_copy = _a_record_for(
                    touch_video(lib.kino_upscales / "landscape" / "example-source" / "loop_8_topaz.mp4"))

            _a_run(lib)

            assert full_scene.exists()
            assert landscape_copy.exists()


class TestOneRunAtATime:
    def test_while_another_evolver_holds_the_turn_no_stage_runs(self):
        with workspace_temp_dir() as root:
            lock = root / "pipeline.lock"
            lock.write_text(str(os.getpid()), encoding="utf-8")
            ran = []

            with override_config(PIPELINE_LOCK_FILE=lock), pytest.raises(run_lock.Busy):
                evolver.run_pipeline(stages=(_made_up("first", run=lambda _: ran.append(1)
                                                       or _Done()),))

            assert ran == []

    def test_the_turn_is_held_through_the_run_and_given_back(self):
        with workspace_temp_dir() as root:
            lock = root / "pipeline.lock"
            held_while_running = []

            with override_config(PIPELINE_LOCK_FILE=lock):
                evolver.run_pipeline(stages=(_made_up("first", run=lambda _: (
                    held_while_running.append(lock.exists()) or _Done())),))

            assert held_while_running == [True]
            assert not lock.exists()

    def test_a_command_line_run_that_finds_it_taken_says_so_and_fails(self, caplog):
        with workspace_temp_dir() as root:
            lock = root / "pipeline.lock"
            lock.write_text(str(os.getpid()), encoding="utf-8")

            with override_config(PIPELINE_LOCK_FILE=lock), \
                 patch("evolver.setup_logging"), patch("evolver.check_dependencies"), \
                 caplog.at_level(logging.WARNING), pytest.raises(SystemExit) as exited:
                evolver.main(stages=(_made_up("first"),))

        assert exited.value.code == 1
        assert "another Evolver (process" in caplog.text


def test_the_phones_file_is_rewritten_once_after_every_stage_has_handed_its_videos_over(tmp_path):
    records = [".venv/Scripts/python.exe", "-m", "origenerator.ai_video_records"]
    (tmp_path / gallery_rows.CONTRACT_FILE).write_text(json.dumps(
        {"records_command": records, "phones_file_command": [*records, "phones_file"]}),
        encoding="utf-8")
    asked = []

    def answering(args, **_options):
        asked.append(args[3])
        return SimpleNamespace(stdout='{"done": 1, "no_row": 0}', stderr="")

    gallery = GalleryRecords(tmp_path, runner=answering)

    def favoring(_this_run):
        gallery.favorite(tmp_path / "video.mp4", True)
        return _Done()

    _run(_made_up("first", run=favoring), _made_up("second", run=favoring))

    assert asked == ["favorite", "favorite", "phones_file"]
