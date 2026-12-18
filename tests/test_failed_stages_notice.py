from __future__ import annotations

import unittest

from shared_ui.testing import alert_shown

from gui.failed_stages_notice import FailedStagesNotice
from gui.run_record import RunRecord, format_run_start


def a_run(*stages, started_at="2026-01-01T18:20:00"):
    return RunRecord(id="r", started_at=started_at, finished_at="2026-01-01T18:21:00",
                     duration_seconds=60.0, trigger="scheduled", status="error",
                     stages=list(stages))


def a_stage(key, status, **more):
    return {"name": key, "status": status, "duration_seconds": 1.0, "result": None, **more}


class TestFailedStagesNotice(unittest.TestCase):
    def test_a_run_with_a_failed_stage_opens_an_error_window_naming_it(self):
        shown = []
        FailedStagesNotice(show=lambda title, message, **_: shown.append((title, message))).after_run(
            a_run(a_stage("sort", "completed"), a_stage("watch_weights", "error")))

        assert [title for title, _message in shown] == ["Evolver - Stage error"]
        assert "Update weights" in shown[0][1]
        assert "Sort inbox" not in shown[0][1]

    def test_the_window_says_the_run_started_on_its_day_and_time_with_no_at_before_them(self):
        shown = []
        FailedStagesNotice(show=lambda title, message, **_: shown.append(message)).after_run(
            a_run(a_stage("watch_weights", "error")))

        assert f"in the run that started {format_run_start('2026-01-01T18:20:00')}." in shown[0]

    def test_a_stage_that_failed_only_by_running_out_of_time_opens_no_window_the_first_time(self):
        shown = []
        FailedStagesNotice(show=lambda *window, **_: shown.append(window)).after_run(
            a_run(a_stage("watch_weights", "error", ran_out_of_time=True)))

        assert shown == []

    def test_a_stage_that_ran_out_of_time_two_runs_in_a_row_opens_the_window_the_second_time(self):
        shown = []
        notice = FailedStagesNotice(show=lambda title, message, **_: shown.append(message))

        notice.after_run(a_run(a_stage("watch_weights", "error", ran_out_of_time=True)))
        notice.after_run(a_run(a_stage("watch_weights", "error", ran_out_of_time=True)))

        assert len(shown) == 1
        assert "Update weights" in shown[0]

    def test_a_stage_that_ran_out_of_time_after_a_run_where_it_passed_opens_no_window(self):
        shown = []
        notice = FailedStagesNotice(show=lambda *window, **_: shown.append(window))

        notice.after_run(a_run(a_stage("watch_weights", "error", ran_out_of_time=True)))
        notice.after_run(a_run(a_stage("watch_weights", "completed")))
        notice.after_run(a_run(a_stage("watch_weights", "error", ran_out_of_time=True)))

        assert shown == []

    def test_a_run_whose_stages_only_warned_opens_no_window(self):
        shown = []
        FailedStagesNotice(show=lambda *window, **_: shown.append(window)).after_run(
            a_run(a_stage("upscale", "warning"), a_stage("sort", "completed")))

        assert shown == []

    def test_a_run_that_fails_while_its_window_is_still_open_opens_no_second_one(self):
        shown = []
        notice = FailedStagesNotice(
            show=lambda *window, **_: shown.append(window) or notice.after_run(
                a_run(a_stage("watch_weights", "error"))))

        notice.after_run(a_run(a_stage("watch_weights", "error")))

        assert len(shown) == 1

    @alert_shown()
    def test_a_stage_failing_run_after_run_opens_one_window(self, show_alert):
        notice = FailedStagesNotice()

        notice.after_run(a_run(a_stage("watch_weights", "error"), started_at="2026-01-01T18:20:00"))
        notice.after_run(a_run(a_stage("watch_weights", "error"), started_at="2026-01-01T18:30:00"))

        assert show_alert.call_count == 1

    @alert_shown()
    def test_a_stage_that_failed_again_after_a_run_where_it_passed_opens_a_new_window(self, show_alert):
        notice = FailedStagesNotice()

        notice.after_run(a_run(a_stage("watch_weights", "error"), started_at="2026-01-01T18:20:00"))
        notice.after_run(a_run(a_stage("watch_weights", "completed"), started_at="2026-01-01T18:30:00"))
        notice.after_run(a_run(a_stage("watch_weights", "error"), started_at="2026-01-01T18:40:00"))

        assert show_alert.call_count == 2

    @alert_shown()
    def test_another_stage_starting_to_fail_while_one_keeps_failing_opens_a_new_window(self, show_alert):
        notice = FailedStagesNotice()

        notice.after_run(a_run(a_stage("watch_weights", "error"), started_at="2026-01-01T18:20:00"))
        notice.after_run(a_run(a_stage("watch_weights", "error"), a_stage("metadata", "error"),
                               started_at="2026-01-01T18:30:00"))

        assert show_alert.call_count == 2

    @alert_shown()
    def test_a_stage_still_failing_after_another_one_recovered_opens_no_new_window(self, show_alert):
        notice = FailedStagesNotice()

        notice.after_run(a_run(a_stage("watch_weights", "error"), a_stage("metadata", "error"),
                               started_at="2026-01-01T18:20:00"))
        notice.after_run(a_run(a_stage("watch_weights", "error"), a_stage("metadata", "completed"),
                               started_at="2026-01-01T18:30:00"))

        assert show_alert.call_count == 1

    @alert_shown()
    def test_a_stage_failing_again_after_runs_where_it_was_skipped_opens_no_new_window(self, show_alert):
        notice = FailedStagesNotice()

        notice.after_run(a_run(a_stage("watch_weights", "error"), started_at="2026-01-01T18:20:00"))
        notice.after_run(a_run(a_stage("watch_weights", "skipped"), started_at="2026-01-01T18:30:00"))
        notice.after_run(a_run(a_stage("watch_weights", "error"), started_at="2026-01-01T18:40:00"))

        assert show_alert.call_count == 1
