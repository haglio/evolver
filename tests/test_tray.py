from __future__ import annotations

from datetime import UTC, datetime

from PySide6.QtCore import QEvent, QPoint
from PySide6.QtGui import QAction, QHelpEvent
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QToolTip, QWidget
from shared_ui.chrome import menu_rules
from shared_ui.colors import BG_TERTIARY, BLUE, TEXT_PRIMARY, TOGGLE_OFF, TOGGLE_ON
from shared_ui.spacing import MARGIN_STANDARD
from shared_ui.toggle_switch import ToggleSwitch
from shared_ui.tooltip_shape import shaped

from gui.schedule_state import ScheduleStatus
from gui.switches import MenuWithSwitches
from gui.tray import EvolverTray
from tests.gui_support import QAPP, close_for_good
from util.run_lock import A_LIBRARY_MOVE


class TestTrayMenu:
    def test_the_enhance_queue_is_on_the_menu_as_it_is_on_the_toolbar(self):
        tray = EvolverTray()
        assert "queue" in tray.commands()
        assert tray.queue_action.text() == "Enhance queue..."

    def test_the_non_ai_switch_says_enhance(self):
        assert EvolverTray().nonai_action.text() == "Enhance non-AI when idle"

    def test_the_two_tools_sit_together_with_a_line_above_and_below(self):
        tray = EvolverTray()
        entries = ["---" if action.isSeparator() else action.text()
                   for action in tray.contextMenu().actions()]
        first = entries.index("Enhance queue...")

        assert entries[first - 1:first + 3] == [
            "---", "Enhance queue...", "Review non-AI trash...", "---"]
        assert tray.commands()["review_trash"] == tray.review_trash_action.triggered


def _handle_what_earlier_windows_left_waiting() -> None:
    QAPP.processEvents()


def _row_as_drawn(menu, action, *, under_the_pointer=False):
    _handle_what_earlier_windows_left_waiting()
    menu.popup(QPoint(0, 0))
    try:
        if under_the_pointer:
            menu.setActiveAction(action)
        QAPP.processEvents()
        return menu.grab(menu.actionGeometry(action)).toImage()
    finally:
        menu.hide()


def _a_window_opened_and_closed() -> QWidget:
    window = QWidget()
    window.show()
    window.close()
    return window


def _the_upscale_non_ai_row(tray):
    return _row_as_drawn(tray.contextMenu(), tray.nonai_action)


def _columns_wearing(row, color) -> list[int]:
    return [x for x in range(row.width()) for y in range(row.height())
            if row.pixelColor(x, y).name() == color.name()]


def _pixels_in_the_upscale_non_ai_row(tray, color) -> int:
    return len(_columns_wearing(_the_upscale_non_ai_row(tray), color))


class TestUpscaleNonAiWearsASwitch:

    def test_its_switch_shows_on_in_the_menu_while_the_opt_in_is_on(self):
        tray = EvolverTray()
        tray.set_nonai_enabled(True)
        assert _pixels_in_the_upscale_non_ai_row(tray, TOGGLE_ON) > 30

    def test_its_switch_shows_off_in_the_menu_while_the_opt_in_is_off(self):
        tray = EvolverTray()
        assert _pixels_in_the_upscale_non_ai_row(tray, TOGGLE_OFF) > 30

    def test_the_menu_opens_as_wide_the_second_time_as_the_first(self):
        tray = EvolverTray()
        menu = tray.contextMenu()
        widths = []
        for _opening in range(2):
            menu.popup(QPoint(0, 0))
            QAPP.processEvents()
            widths.append(menu.width())
            menu.hide()
        assert widths[0] == widths[1]

    def test_its_switch_is_drawn_without_a_ground_of_its_own(self):
        tray = EvolverTray()
        tray.set_nonai_enabled(True)
        row = _the_upscale_non_ai_row(tray)
        blue = [(x, y) for x in range(row.width()) for y in range(row.height())
                if row.pixelColor(x, y).name() == TOGGLE_ON.name()]
        corner = (min(x for x, _y in blue), min(y for _x, y in blue))
        assert row.pixelColor(*corner).name() == BG_TERTIARY.name()

    def test_its_switch_wears_no_ring_on_the_row_under_the_pointer(self):
        tray = EvolverTray()
        tray.set_nonai_enabled(True)
        row = _row_as_drawn(tray.contextMenu(), tray.nonai_action, under_the_pointer=True)
        assert _columns_wearing(row, BG_TERTIARY) == []

    def test_the_row_under_the_pointer_is_drawn_so_after_earlier_windows_opened_and_closed_unhandled(self):
        still_alive = _a_window_opened_and_closed()
        _a_window_opened_and_closed()
        tray = EvolverTray()
        tray.set_nonai_enabled(True)

        row = _row_as_drawn(tray.contextMenu(), tray.nonai_action, under_the_pointer=True)

        close_for_good(still_alive)
        assert _columns_wearing(row, BG_TERTIARY) == []

    def test_its_switch_keeps_its_shape_on_the_row_under_the_pointer(self):
        tray = EvolverTray()
        tray.set_nonai_enabled(True)
        row = _row_as_drawn(tray.contextMenu(), tray.nonai_action, under_the_pointer=True)
        pill_left = row.width() - 1 - MARGIN_STANDARD - tray.nonai_switch.width()
        assert row.pixelColor(pill_left, row.height() // 2).name() != BLUE.name()

    def test_a_switch_on_the_widest_row_still_sits_clear_of_its_name(self):
        menu = MenuWithSwitches()
        menu.setStyleSheet(menu_rules())
        menu.addAction(QAction("Short", menu))
        longest = QAction("A row running longer than any other in its menu", menu)
        menu.addAction(longest)
        switch = ToggleSwitch()
        switch.setChecked(True)
        menu.put_switch_on(longest, switch)

        row = _row_as_drawn(menu, longest)
        name_ends = (min(_columns_wearing(row, TEXT_PRIMARY))
                     + menu.fontMetrics().horizontalAdvance(longest.text()))
        assert name_ends < min(_columns_wearing(row, TOGGLE_ON))


def _status_lines(tray) -> list[str]:
    lines = []
    for action in tray.contextMenu().actions():
        if action.isSeparator():
            return lines
        if action.isVisible():
            lines.append(action.text())
    return lines


class TestTrayScheduleDisplay:

    def test_a_scheduled_next_run_is_in_the_tooltip_and_the_menus_one_status_line(self):
        tray = EvolverTray()
        tray.show_schedule(ScheduleStatus(next_run_at=datetime(2026, 3, 29, 14, 30, tzinfo=UTC)))
        assert "Next run: 14:30" in tray.toolTip()
        assert _status_lines(tray) == ["Status: Scheduled for 14:30"]

    def test_pausing_reads_paused_with_no_time(self):
        tray = EvolverTray()
        tray.show_schedule(ScheduleStatus(is_paused=True))
        assert "Paused" in tray.toolTip()
        assert _status_lines(tray) == ["Status: Paused"]

    def test_pausing_turns_the_menu_item_into_resume(self):
        tray = EvolverTray()
        tray.show_schedule(ScheduleStatus(is_paused=True))
        assert tray.pause_action.text() == "Resume scheduling"
        tray.show_schedule(ScheduleStatus())
        assert tray.pause_action.text() == "Pause scheduling"

    def test_a_running_pipeline_reads_running_and_disables_run_now(self):
        tray = EvolverTray()
        tray.show_schedule(ScheduleStatus(
            is_running=True, next_run_at=datetime(2026, 3, 29, 14, 30, tzinfo=UTC)))
        assert "Running..." in tray.toolTip()
        assert _status_lines(tray) == ["Status: Running"]
        assert not tray.run_now_action.isEnabled()

    def test_a_finished_run_reenables_run_now(self):
        tray = EvolverTray()
        tray.show_schedule(ScheduleStatus(is_running=True))
        tray.show_schedule(ScheduleStatus())
        assert tray.run_now_action.isEnabled()

    def test_running_outranks_paused_in_the_tray(self):
        tray = EvolverTray()
        tray.show_schedule(ScheduleStatus(is_running=True, is_paused=True))
        assert "Running..." in tray.toolTip()
        assert tray._status_action.text() == "Status: Running"

    def test_with_nothing_scheduled_the_tooltip_is_just_the_name(self):
        tray = EvolverTray()
        assert tray.toolTip() == "Evolver"

    def test_double_clicking_the_icon_opens_the_window(self):
        tray = EvolverTray()
        opened = []
        tray.open_action.triggered.connect(lambda *_: opened.append(True))
        tray._on_activated(QSystemTrayIcon.ActivationReason.DoubleClick)
        assert opened == [True]

    def test_a_single_click_does_not_open_the_window(self):
        tray = EvolverTray()
        opened = []
        tray.open_action.triggered.connect(lambda *_: opened.append(True))
        tray._on_activated(QSystemTrayIcon.ActivationReason.Trigger)
        assert opened == []


class TestHoveringTheMenu:
    def _tooltip_over(self, tray, action, request) -> str:
        request.addfinalizer(QToolTip.hideText)
        where = tray._menu.actionGeometry(action).center()
        QApplication.sendEvent(tray._menu, QHelpEvent(QEvent.Type.ToolTip, where, where))
        return QToolTip.text()

    def test_run_now_grayed_by_a_library_move_says_why(self, request):
        tray = EvolverTray()
        tray.show_schedule(ScheduleStatus(held_by=A_LIBRARY_MOVE))

        assert self._tooltip_over(tray, tray.run_now_action, request) == shaped(tray.run_now_action.toolTip())

    def test_a_row_whose_tooltip_only_repeats_its_label_shows_none(self, request):
        tray = EvolverTray()

        assert self._tooltip_over(tray, tray.settings_action, request) != shaped(tray.settings_action.toolTip())
