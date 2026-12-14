from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

from evolver import PipelineResult, StageRecord
from gui import run_record
from gui.run_record import (
    RunRecord,
    every_run,
    newest_runs,
    result_to_dict,
    run_label,
    save_run,
)
from tests.temp_helpers import make_run_record, override_config, workspace_temp_dir
from util import run_log


# CPython's dataclasses.asdict raises on a MagicMock, so a Mock here would reach only the repr fallback.
@dataclass
class _ARealStageResultDataclass:
    moved: int = 0
    moved_files: list[Path] = dataclass_field(default_factory=list)


class TestResultToDict:

    def test_converts_a_dataclasss_path_fields_to_strings(self):
        result = _ARealStageResultDataclass(
            moved=2, moved_files=[Path("C:/videos/a.mp4"), Path("C:/videos/b.mp4")],
        )
        d = result_to_dict(result)
        assert d == {
            "moved": 2,
            "moved_files": [str(Path("C:/videos/a.mp4")), str(Path("C:/videos/b.mp4"))],
        }

    def test_an_unconvertible_result_falls_back_to_its_repr(self):
        neither_a_dataclass_nor_carrying_a_dict = object()
        d = result_to_dict(neither_a_dataclass_nor_carrying_a_dict)
        assert list(d) == ["repr"]

    def test_a_stage_with_no_result_is_recorded_as_having_none(self):
        assert result_to_dict(None) is None


class TestRunRecordRoundTrip:

    def test_save_and_load_round_trip(self):
        with workspace_temp_dir() as tmp:
            runs_dir = tmp / "runs"
            runs_dir.mkdir()

            record = RunRecord(
                id="2026-03-29T14-30-00",
                started_at="2026-03-29T14:30:00",
                finished_at="2026-03-29T14:31:23",
                duration_seconds=83.0,
                trigger="manual",
                status="success",
                stages=[
                    {
                        "name": "sort",
                        "status": "completed",
                        "duration_seconds": 2.1,
                        "result": {"moved": 3},
                    },
                    {
                        "name": "upscale",
                        "status": "skipped",
                        "duration_seconds": 0.0,
                        "skip_reason": "no_pending_work",
                        "result": None,
                    },
                ],
            )

            save_run(record, runs_dir)

            expected_path = runs_dir / "2026-03-29T14-30-00.json"
            assert expected_path.exists()

            loaded = list(every_run(runs_dir))
            assert len(loaded) == 1
            assert loaded[0].id == record.id
            assert loaded[0].trigger == "manual"
            assert loaded[0].stages[0]["name"] == "sort"
            assert loaded[0].stages[1]["status"] == "skipped"

    def test_a_stage_result_carrying_paths_still_saves(self):
        pipeline_result = PipelineResult(
            stages=[StageRecord(
                "sort", "completed", 1.5,
                _ARealStageResultDataclass(moved=1, moved_files=[Path("C:/videos/a.mp4")]),
            )],
            has_errors=False,
            duration_seconds=10.0,
        )
        record = RunRecord.from_pipeline_result(pipeline_result, trigger="scheduled")

        with workspace_temp_dir() as tmp:
            runs_dir = tmp / "runs"
            save_run(record, runs_dir)
            loaded = list(every_run(runs_dir))

        assert loaded[0].stages[0]["result"]["moved_files"] == [str(Path("C:/videos/a.mp4"))]

    def test_the_newest_runs_come_newest_first(self):
        with workspace_temp_dir() as tmp:
            runs_dir = tmp / "runs"
            runs_dir.mkdir()

            for ts in ["2026-03-29T14-00-00", "2026-03-29T14-30-00", "2026-03-29T14-15-00"]:
                record = RunRecord(
                    id=ts, started_at=ts, finished_at=ts,
                    duration_seconds=1.0, trigger="scheduled", status="success", stages=[],
                )
                save_run(record, runs_dir)

            loaded = newest_runs(runs_dir, 10)
            ids = [r.id for r in loaded]
            assert ids == ["2026-03-29T14-30-00", "2026-03-29T14-15-00", "2026-03-29T14-00-00"]

    def test_a_history_directory_that_does_not_exist_reads_as_no_runs(self):
        assert newest_runs(Path("nonexistent_dir_xyz"), 10) == []
        assert list(every_run(Path("nonexistent_dir_xyz"))) == []


class TestLoadingRecordsTheDataclassDoesNotFullyDescribe:
    def _record(self, run_id, **extra):
        return {
            "id": run_id,
            "started_at": "2026-01-01T00:00:00",
            "finished_at": "2026-01-01T00:00:05",
            "duration_seconds": 5.0,
            "trigger": "manual",
            "status": "success",
            "stages": [],
            **extra,
        }

    def test_a_key_the_dataclass_does_not_declare_is_dropped_not_the_record(self):
        with workspace_temp_dir() as root:
            (root / "a.json").write_text(json.dumps(self._record("a")), encoding="utf-8")
            (root / "b.json").write_text(
                json.dumps(self._record("b", notes="a field added later")),
                encoding="utf-8",
            )

            records = list(every_run(root))

            assert [r.id for r in records] == ["a", "b"]

    def test_a_file_written_half_way_is_skipped_and_named(self, caplog):
        with workspace_temp_dir() as root:
            (root / "a.json").write_text(json.dumps(self._record("a")), encoding="utf-8")
            (root / "b.json").write_text('{"id": "b", "started_at":', encoding="utf-8")

            with caplog.at_level(logging.WARNING):
                records = list(every_run(root))

            assert [r.id for r in records] == ["a"]
            assert any("b.json" in record.getMessage() for record in caplog.records)

    def test_json_that_is_not_an_object_is_skipped(self, caplog):
        with workspace_temp_dir() as root:
            (root / "a.json").write_text(json.dumps(["a", "list"]), encoding="utf-8")

            with caplog.at_level(logging.WARNING):
                records = list(every_run(root))

            assert records == []
            assert any("a.json" in record.getMessage() for record in caplog.records)

    def test_a_record_missing_a_field_the_dataclass_requires_is_named_too(self, caplog):
        with workspace_temp_dir() as root:
            (root / "a.json").write_text(json.dumps({"id": "a"}), encoding="utf-8")

            with caplog.at_level(logging.WARNING):
                records = list(every_run(root))

            assert records == []
            assert any("a.json" in record.getMessage() for record in caplog.records)


def _write_run(root, run_id):
    (root / f"{run_id}.json").write_text(json.dumps({
        "id": run_id, "started_at": "2026-01-01T00:00:00",
        "finished_at": "2026-01-01T00:00:05", "duration_seconds": 5.0,
        "trigger": "manual", "status": "success", "stages": [],
    }), encoding="utf-8")


def _counting_opens(opened: list[str]):
    real_read_text = Path.read_text

    def counting_read_text(self, *args, **kwargs):
        opened.append(self.name)
        return real_read_text(self, *args, **kwargs)

    return patch.object(Path, "read_text", counting_read_text)


class TestLoadingOnlyTheNewest:
    def test_a_limit_takes_the_newest_that_many(self):
        with workspace_temp_dir() as root:
            for run_id in ("2026-01-01T00-00-00", "2026-01-02T00-00-00",
                           "2026-01-03T00-00-00"):
                _write_run(root, run_id)

            records = newest_runs(root, 2)

            assert [r.id for r in records] == ["2026-01-03T00-00-00",
                                               "2026-01-02T00-00-00"]

    def test_the_limit_is_applied_before_any_file_is_opened(self):
        with workspace_temp_dir() as root:
            for day in range(1, 6):
                _write_run(root, f"2026-01-0{day}T00-00-00")
            opened = []

            with _counting_opens(opened):
                newest_runs(root, 2)

            assert opened == ["2026-01-05T00-00-00.json", "2026-01-04T00-00-00.json"]


class TestReadingEveryRun:
    def test_reading_the_history_rewrites_no_record(self):
        with workspace_temp_dir() as root:
            _write_run(root, "2026-01-01T00-00-00")
            before = (root / "2026-01-01T00-00-00.json").read_bytes()

            list(every_run(root))
            newest_runs(root, 10)

            assert (root / "2026-01-01T00-00-00.json").read_bytes() == before, (
                "an old record is repaired by hand: a migration on the schedule walks the whole history forever")

    def test_every_run_on_record_is_read(self):
        with workspace_temp_dir() as root:
            for run_id in ("2026-01-01T00-00-00", "2026-01-02T00-00-00"):
                _write_run(root, run_id)

            assert len(list(every_run(root))) == 2

    def test_runs_come_oldest_first_each_file_opened_only_when_its_run_is_reached(self):
        with workspace_temp_dir() as root:
            for day in range(1, 4):
                _write_run(root, f"2026-01-0{day}T00-00-00")
            opened = []

            with _counting_opens(opened):
                runs = every_run(root)
                first = next(runs)

            assert first.id == "2026-01-01T00-00-00"
            assert opened == ["2026-01-01T00-00-00.json"]


class TestRunRecordFromPipelineResult:

    def test_from_pipeline_result_creates_record(self):
        pr = PipelineResult(
            stages=[
                StageRecord("sort", "completed", 1.5, Mock(moved=2)),
                StageRecord("upscale", "skipped", 0.0, skip_reason="cpu_busy"),
            ],
            has_errors=False,
            duration_seconds=10.0,
        )

        record = RunRecord.from_pipeline_result(pr, trigger="scheduled")
        assert record.trigger == "scheduled"
        assert record.status == "success"
        assert len(record.stages) == 2
        assert record.stages[0]["name"] == "sort"
        assert record.stages[0]["status"] == "completed"
        assert record.stages[1]["skip_reason"] == "cpu_busy"

    def test_a_stage_that_ran_out_of_time_says_so_in_its_record_and_the_others_say_nothing(self):
        pr = PipelineResult(
            stages=[StageRecord("watch_weights", "error", 300.0, None, ran_out_of_time=True),
                    StageRecord("sort", "completed", 1.0, None)],
            has_errors=True, duration_seconds=301.0)

        record = RunRecord.from_pipeline_result(pr)

        assert record.stages[0]["ran_out_of_time"] is True
        assert "ran_out_of_time" not in record.stages[1]

    def test_started_at_is_the_start_and_finished_at_is_the_finish(self):
        pr = PipelineResult(
            stages=[], has_errors=False, duration_seconds=699.7,
            started_at=datetime(2026, 7, 15, 3, 20, 0, tzinfo=UTC),
        )

        record = RunRecord.from_pipeline_result(pr)

        assert record.started_at == "2026-07-15T03:20:00"
        assert record.finished_at == "2026-07-15T03:31:39"

    def test_the_start_is_the_pipelines_own_not_one_worked_out_afterwards(self):
        started = datetime(2026, 7, 15, 3, 20, 0, tzinfo=UTC)
        pr = PipelineResult(stages=[], has_errors=False, duration_seconds=699.7,
                            started_at=started)

        record = RunRecord.from_pipeline_result(pr)

        assert record.id == run_log.run_id(started)

    def test_the_log_mark_rides_along_onto_the_record(self):
        pr = PipelineResult(stages=[], has_errors=False, duration_seconds=1.0,
                            log_start=1024, log_end=4096)

        record = RunRecord.from_pipeline_result(pr)

        assert (record.log_start, record.log_end) == (1024, 4096)

    def test_the_id_names_the_start_so_the_history_sorts_by_it(self):
        pr = PipelineResult(stages=[], has_errors=False, duration_seconds=699.7)

        record = RunRecord.from_pipeline_result(pr)

        assert record.id == record.started_at.replace(":", "-")

    def test_a_record_with_no_mark_still_loads_back(self):
        with workspace_temp_dir() as runs_dir:
            (runs_dir / "2026-01-01T00-00-00.json").write_text(json.dumps({
                "id": "2026-01-01T00-00-00",
                "started_at": "2026-01-01T00:00:00",
                "finished_at": "2026-01-01T00:00:03",
                "duration_seconds": 3.0, "trigger": "scheduled",
                "status": "success", "stages": [],
            }), encoding="utf-8")

            loaded = list(every_run(runs_dir))

        assert [r.log_start for r in loaded] == [None]


class TestRunLabel:
    def _in_pacific(self):
        return override_config(DISPLAY_TIMEZONE=ZoneInfo("America/Los_Angeles"))

    def test_formats_utc_to_the_configured_zone_in_winter(self):
        with self._in_pacific():
            assert run_label(make_run_record(started_at="2026-01-15T06:05:00", duration_seconds=5.0)) == "Wed 2026/01/14 22:05 (5s)"

    def test_formats_utc_to_the_configured_zone_in_summer(self):
        with self._in_pacific():
            assert run_label(make_run_record(started_at="2026-07-15T03:20:00", duration_seconds=12.0)) == "Tue 2026/07/14 20:20 (12s)"

    def test_rounds_duration_to_integer(self):
        with self._in_pacific():
            assert run_label(make_run_record(started_at="2026-03-30T05:20:00", duration_seconds=83.7)) == "Sun 2026/03/29 22:20 (84s)"

    def test_an_unset_zone_reads_the_computer_s_own(self):
        stamp = "2026-03-30T05:20:00"
        expected = (datetime.fromisoformat(stamp).replace(tzinfo=UTC)
                    .astimezone().strftime("%a %Y/%m/%d %H:%M"))

        with override_config(DISPLAY_TIMEZONE=None):
            assert run_label(make_run_record(started_at=stamp, duration_seconds=1.0)) == f"{expected} (1s)"


class TestARunStillGoing:
    _BEGUN = datetime(2026, 7, 25, 15, 20, 2, tzinfo=UTC)

    def test_it_carries_the_id_start_and_log_mark_its_finished_record_will_carry(self):
        going = RunRecord.going(self._BEGUN, 4096, trigger="manual")

        assert (going.id, going.started_at, going.log_start, going.trigger) == (
            run_log.run_id(self._BEGUN), "2026-07-25T15:20:02", 4096, "manual")
        assert going.is_going
        assert going.stages == []

    def test_a_finished_run_is_not_going(self):
        assert not RunRecord.from_pipeline_result(PipelineResult(stages=[])).is_going

    def test_a_finished_stage_joins_it_as_the_finished_record_will_hold_it(self):
        stage = StageRecord("upscale", "skipped", 0.0, skip_reason="cpu_busy")
        going = RunRecord.going(self._BEGUN, None)

        going.add_stage(stage)

        assert going.stages == RunRecord.from_pipeline_result(PipelineResult(stages=[stage])).stages

    def test_its_label_reads_running_where_a_finished_run_shows_how_long_it_took(self):
        with override_config(DISPLAY_TIMEZONE=ZoneInfo("America/Los_Angeles")):
            assert run_label(RunRecord.going(self._BEGUN, None)) == "Sat 2026/07/25 08:20 (Running...)"


class TestWritingARun:
    def test_a_result_that_is_not_a_dataclass_keeps_its_public_fields_only(self):
        class Result:
            def __init__(self):
                self.moved = 3
                self._scratch = "x"

        assert run_record.result_to_dict(Result()) == {"moved": 3}

    def test_a_dataclass_result_keeps_every_field(self):
        @dataclass
        class Result:
            moved: int = 3
            _scratch: str = "x"

        assert run_record.result_to_dict(Result()) == {"moved": 3, "_scratch": "x"}
