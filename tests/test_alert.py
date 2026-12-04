from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

import pytest
from app_support.testing import error_popup
from app_support.work_on_this import WorkOnThis
from PySide6.QtWidgets import QApplication
from shared_ui.alert import Level, Link
from shared_ui.gui_thread_collection import the_application
from shared_ui.palette import PREVIEW_INK
from shared_ui.preview import Preview
from shared_ui.testing import alert_shown

from tests.product_sources import PROJECT_ROOT, product_sources
from util import alert


def _shown(show_alert) -> tuple:
    (title, message), how = show_alert.call_args
    return title, message, how.get("level", Level.ERROR), how["icon"], how["links"]


class TestTheOnlyWayToAModalDialog(unittest.TestCase):
    @pytest.mark.repo_check
    def test_no_other_module_opens_a_dialog_the_suites_stubs_would_leave_waiting_on_a_person(self):
        openers = [
            name
            for name in product_sources(PROJECT_ROOT)
            if any(
                reached in Path(PROJECT_ROOT, name).read_text(encoding="utf-8")
                for reached in ("shared_ui.alert", "show_error_popup")
            )
        ]

        assert openers == ["util/alert.py"]


class TestShowError(unittest.TestCase):
    @alert_shown()
    def test_an_error_is_the_familys_red_x_window_under_evolvers_own_icon(self, show_alert):
        alert.show_error("Title", "Body")

        assert _shown(show_alert) == ("Title", "Body", Level.ERROR, alert.ICON_FILE, [])

    @alert_shown()
    def test_a_previews_alert_wears_its_letter_in_the_preview_ink(self, show_alert):
        _app = the_application(QApplication, [])
        with patch("util.preview.shown_as", return_value=Preview(feature=None)):
            alert.show_error("Title", "Body")

        letter = show_alert.call_args.kwargs["icon"].pixmap(256, 256).toImage().pixelColor(128, 128)
        assert (letter.red(), letter.green(), letter.blue()) == PREVIEW_INK

    @alert_shown()
    def test_a_folder_to_open_reaches_the_dialog_as_a_link_under_the_message(self, show_alert):
        folder = Path("library", "scripts", "alpha")

        alert.show_error("Title", "Body", links=[("Open its folder", folder)])

        assert _shown(show_alert)[4] == [Link("Open its folder", folder)]

    @alert_shown()
    def test_work_on_this_opens_a_session_in_the_checkout_that_showed_the_window_told_of_its_run_history(
            self, show_alert):
        alert.show_error("Evolver - Made-Up Error", "Video one has no script.")

        assert show_alert.call_args.kwargs["work_on_this"] == WorkOnThis(
            "Evolver", Path(PROJECT_ROOT).resolve(), "Evolver's log, its Run history")

    @alert_shown()
    def test_an_error_whose_window_was_shown_before_is_not_shown_again(self, show_alert):
        alert.show_error("Evolver - Made-Up Error", "Video one has no script.")
        alert.show_error("Evolver - Made-Up Error", "Video one has no script.")

        assert show_alert.call_count == 1

    @alert_shown()
    def test_an_error_that_went_away_and_came_back_is_shown_again(self, show_alert):
        alert.show_error("Evolver - Made-Up Error", "Video one has no script.")
        alert.forget_errors("Evolver - Made-Up Error")
        alert.show_error("Evolver - Made-Up Error", "Video one has no script.")

        assert show_alert.call_count == 2

    @alert_shown()
    def test_a_check_that_passes_between_two_failures_shows_its_window_for_each(self, show_alert):
        alert.report_check("Evolver - Made-Up Error", failing=True, message=lambda: "Video one has no script.")
        alert.report_check("Evolver - Made-Up Error", failing=False, message=lambda: "Video one has no script.")
        alert.report_check("Evolver - Made-Up Error", failing=True, message=lambda: "Video one has no script.")

        assert show_alert.call_count == 2

    @alert_shown()
    def test_a_check_failing_twice_in_a_row_shows_one_window(self, show_alert):
        for _run in range(2):
            alert.report_check("Evolver - Made-Up Error", failing=True, message=lambda: "Video one has no script.")

        assert show_alert.call_count == 1

    @alert_shown()
    def test_a_window_no_session_could_help_with_offers_no_work_on_this_and_comes_back_every_time(self, show_alert):
        alert.show_error("Evolver - Made-Up Reminder", "Sign in again.", work_on_this=False)
        alert.show_error("Evolver - Made-Up Reminder", "Sign in again.", work_on_this=False)

        assert [shown.kwargs["work_on_this"] for shown in show_alert.call_args_list] == [None, None]

    @error_popup()
    @alert_shown(side_effect=ImportError("no Qt"))
    def test_the_windows_dialog_of_a_window_no_session_could_help_with_offers_no_work_on_this(
        self, show_alert, show_error_popup,
    ):
        with self.assertLogs("util.alert", level="ERROR"):
            alert.show_error("Evolver - Made-Up Reminder", "Sign in again.", work_on_this=False)

        assert show_error_popup.call_args.kwargs["work_on_this"] is None

    @alert_shown()
    def test_a_window_no_session_could_help_with_is_still_the_red_x_window(self, show_alert):
        alert.show_error("Evolver failed to start", "Made-up failure.", work_on_this=False)

        assert _shown(show_alert)[2] is Level.ERROR

    @alert_shown()
    def test_a_warning_that_is_part_of_evolvers_normal_use_is_the_yellow_triangle_window(self, show_alert):
        alert.show_warning("Evolver - Made-Up Reminder", "Sign in again.")

        assert _shown(show_alert)[2] is Level.WARNING

    @alert_shown()
    def test_a_warning_comes_back_every_time(self, show_alert):
        alert.show_warning("Evolver - Made-Up Reminder", "Sign in again.")
        alert.show_warning("Evolver - Made-Up Reminder", "Sign in again.")

        assert show_alert.call_count == 2

    @alert_shown(return_value=True)
    def test_an_alert_that_offers_dismiss_says_whether_it_was_dismissed(self, show_alert):
        dismissed = alert.show_error("Title", "Body", dismissible=True)

        assert dismissed is True
        assert show_alert.call_args.kwargs["dismissible"] is True

    @error_popup()
    @alert_shown(side_effect=ImportError("no Qt"))
    def test_a_dialog_that_will_not_open_falls_back_to_the_windows_one(
        self, show_alert, show_error_popup,
    ):
        with self.assertLogs("util.alert", level="ERROR") as logged:
            alert.show_error("Title", "Body")

        show_error_popup.assert_called_once_with("Title", "Body", app_icon=alert.ICON_FILE,
                                                 work_on_this=alert.WORK_ON_THIS)
        assert "Title" in logged.records[0].getMessage()

    @error_popup()
    @alert_shown(side_effect=ImportError("no Qt"))
    def test_the_windows_dialog_spells_out_the_folders_it_cannot_link_to(
        self, show_alert, show_error_popup,
    ):
        folder = Path("library", "scripts", "alpha")

        with self.assertLogs("util.alert", level="ERROR"):
            alert.show_error("Title", "Body", links=[("Open its folder", folder)])

        show_error_popup.assert_called_once_with("Title", f"Body\n\n{folder}", app_icon=alert.ICON_FILE,
                                                 work_on_this=alert.WORK_ON_THIS)

    @error_popup()
    @alert_shown(side_effect=ImportError("no Qt"))
    def test_the_windows_dialog_has_no_dismiss_so_it_comes_back(self, show_alert, popup):
        with self.assertLogs("util.alert", level="ERROR"):
            dismissed = alert.show_error("Title", "Body", dismissible=True)

        assert dismissed is False

    @error_popup(side_effect=OSError("no user32"))
    @alert_shown(side_effect=ImportError("no Qt"))
    def test_a_stage_that_already_failed_does_not_fail_again_saying_so(
        self, show_alert, show_error_popup,
    ):
        with self.assertLogs("util.alert", level="ERROR"):
            alert.show_error("Title", "Body")


if __name__ == "__main__":
    unittest.main()
