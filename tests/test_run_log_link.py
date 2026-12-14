from __future__ import annotations

import unittest
from datetime import UTC, datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut, QTextDocument
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QLineEdit
from shared_ui.find_bar import FindBar
from shared_ui.testing import appending_to

import gui.main_window
from gui.log_window import RunLogWindow
from gui.main_window import EvolverMainWindow, RunDetailWidget
from gui.run_record import RunRecord
from tests.gui_support import build_evolver_app
from tests.product_sources import gui_modules_imported_by
from tests.temp_helpers import make_run_record, override_config, workspace_temp_dir
from util import run_log


def _log_bytes(lines) -> bytes:
    body = "".join(f"[2026-07-25 {at}] {text}\r\n" for at, text in lines)
    return body.encode("utf-8")


class TestTheRunsTitleLinksToItsLog(unittest.TestCase):
    def setUp(self):
        self.widget = RunDetailWidget()
        self.addCleanup(self.widget.deleteLater)

    def _links(self) -> list[str]:
        document = QTextDocument()
        document.setHtml(self.widget._run_line.text())
        found = []
        iterator = document.firstBlock().begin()
        while not iterator.atEnd():
            href = iterator.fragment().charFormat().anchorHref()
            if href:
                found.append(href)
            iterator += 1
        return found

    def test_a_shown_run_puts_a_link_on_its_title(self):
        self.widget.show_record(make_run_record())

        assert self._links() == ["log"], "which file or which error a stage met is written only in the log"

    def test_the_link_is_one_the_mouse_can_reach(self):
        self.widget.show_record(make_run_record())

        flags = self.widget._run_line.textInteractionFlags()
        assert flags & Qt.TextInteractionFlag.LinksAccessibleByMouse

    def _words(self) -> str:
        document = QTextDocument()
        document.setHtml(self.widget._run_line.text())
        return document.toPlainText().replace("￼", "")

    def test_the_run_reads_trigger_duration_status_then_logs_last(self):
        with override_config(DISPLAY_TIMEZONE=ZoneInfo("America/Los_Angeles")):
            self.widget.show_record(make_run_record(started_at="2026-07-25T15:20:02", duration_seconds=12.34,
                                                    trigger="manual", status="success"))

        assert " ".join(self._words().split()) == (
            "Sat 2026/07/25 08:20 | Trigger: manual | Duration: 12.3s | Status: | (logs)")

    def test_logs_is_the_only_link(self):
        self.widget.show_record(make_run_record())

        document = QTextDocument()
        document.setHtml(self.widget._run_line.text())
        linked = []
        iterator = document.firstBlock().begin()
        while not iterator.atEnd():
            if iterator.fragment().charFormat().anchorHref():
                linked.append(iterator.fragment().text())
            iterator += 1
        assert linked == ["logs"]

    def test_the_whole_line_is_one_label_so_its_words_share_one_baseline(self):
        self.widget.show_record(make_run_record())

        assert [label for label in self.widget.findChildren(QLabel) if label.text()] == [self.widget._run_line]

    def test_the_link_says_what_it_opens_and_the_rest_of_the_line_says_the_status(self):
        self.widget.show_record(make_run_record(status="error"))

        self.widget._run_line.linkHovered.emit("log")
        assert self.widget._run_line.toolTip() == "Show what this run wrote to the log"
        self.widget._run_line.linkHovered.emit("")
        assert self.widget._run_line.toolTip() == "error"

    def test_clicking_it_asks_for_that_run_and_no_other(self):
        record = make_run_record(id="2026-07-25T15-20-02")
        asked = []
        self.widget.log_requested.connect(appending_to(asked))
        self.widget.show_record(record)

        self.widget._on_title_clicked("log")

        assert asked == [record]

    def test_with_no_run_shown_there_is_no_link(self):
        self.widget.show_record(make_run_record())
        self.widget.clear()

        assert self._links() == []

    def test_a_click_with_no_run_shown_asks_for_nothing(self):
        asked = []
        self.widget.log_requested.connect(appending_to(asked))

        self.widget._on_title_clicked("log")

        assert asked == []

    def test_the_title_link_has_no_color_of_its_own(self):
        self.widget.show_record(make_run_record())

        assert "color" not in self.widget._run_line.text().lower()

    def test_the_window_passes_the_request_to_the_app(self):
        window = EvolverMainWindow()
        self.addCleanup(window.deleteLater)
        asked = []
        window.log_requested.connect(appending_to(asked))
        record = make_run_record()

        window._detail_widget.show_record(record)
        window._detail_widget._on_title_clicked("log")

        assert asked == [record]
        assert gui_modules_imported_by(gui.main_window) & {"gui.log_window", "gui.stats_window"} == set(), (
            "the app owns every window opened beside the main one")


class TestLogWindowOpens(unittest.TestCase):
    def setUp(self):
        self._workspace = workspace_temp_dir()
        self.root = self._workspace.__enter__()
        self.addCleanup(self._workspace.__exit__, None, None, None)
        self.log = self.root / "evolver.log"
        self.app = build_evolver_app(self)
        self.addCleanup(self._close_log_window)

    def _close_log_window(self):
        if self.app._log_window is not None:
            self.app._log_window.close()
            self.app._log_window.deleteLater()

    def _marked_record(self, run_id="2026-07-25T15-20-02"):
        before = _log_bytes([("08:10:02", run_log.banner("2026-07-25T15-10-02"))])
        mine = _log_bytes([
            ("08:20:02", run_log.banner(run_id)),
            ("08:20:02", "=== Stage 1: strays ==="),
            ("08:20:05", "Stage 8 done."),
        ])
        after = _log_bytes([("08:30:02", run_log.banner("2026-07-25T15-30-02"))])
        self.log.write_bytes(before + mine + after)
        return make_run_record(id=run_id, log_start=len(before),
                               log_end=len(before) + len(mine))

    def _shown(self):
        return self.app._log_window._view.toPlainText()

    def test_the_window_holds_this_runs_lines_not_the_whole_log(self):
        record = self._marked_record()

        with override_config(LOG_FILE=self.log):
            self.app._show_run_log(record)

        assert "=== Stage 1: strays ===" in self._shown()
        assert "Stage 8 done." in self._shown()
        assert "2026-07-25T15-10-02" not in self._shown(), (
            "the log is one appending file nothing rotates, months and hundreds of megabytes of it")
        assert "2026-07-25T15-30-02" not in self._shown()

    def test_the_title_says_which_run_is_on_screen(self):
        record = self._marked_record()

        with override_config(LOG_FILE=self.log):
            self.app._show_run_log(record)

        assert "(12s)" in self.app._log_window.windowTitle()

    def test_a_second_click_replaces_the_window_rather_than_stacking_one(self):
        record = self._marked_record()

        with override_config(LOG_FILE=self.log):
            self.app._show_run_log(record)
            first = self.app._log_window
            self.app._show_run_log(record)

        assert self.app._log_window is not first

    def test_a_run_from_before_the_mark_says_that_is_why(self):
        self._marked_record()
        record = make_run_record(log_start=None, log_end=None)

        with override_config(LOG_FILE=self.log):
            self.app._show_run_log(record)

        assert self._shown() == ""
        assert "predates" in self.app._log_window._view.placeholderText()

    def test_a_mark_the_log_no_longer_answers_to_says_that_instead(self):
        record = self._marked_record()
        self.log.write_bytes(_log_bytes([("08:20:02", "a fresh log")] * 40))

        with override_config(LOG_FILE=self.log):
            self.app._show_run_log(record)

        assert self._shown() == ""
        assert "no longer holds" in self.app._log_window._view.placeholderText()

    def test_a_run_still_going_shows_its_lines_so_far_under_a_title_saying_so(self):
        started = datetime(2026, 7, 25, 15, 20, 2, tzinfo=UTC)
        self.log.write_bytes(_log_bytes([
            ("08:20:02", run_log.banner(run_log.run_id(started))),
            ("08:20:05", "Stage 1 done."),
        ]))

        with override_config(LOG_FILE=self.log):
            self.app._show_run_log(RunRecord.going(started, 0))

        assert self._shown().endswith("Stage 1 done.")
        assert self.app._log_window.windowTitle().endswith("(Running...)")

    def test_it_reads_the_configured_log_and_not_a_path_of_its_own(self):
        record = self._marked_record()

        with override_config(LOG_FILE=self.log), \
                patch("gui.run_record.run_log.read_run", return_value="") as read:
            self.app._show_run_log(record)

        assert read.call_args.args[0] == self.log


class TestLogWindowWidget(unittest.TestCase):
    def test_long_lines_scroll_rather_than_wrap(self):
        window = RunLogWindow("2026/07/25 08:20 (12s)", "a line")
        self.addCleanup(window.deleteLater)

        assert window._view.lineWrapMode() == window._view.LineWrapMode.NoWrap, (
            "a line carries a full path, and wrapped it breaks the column of timestamps")
        assert window._view.isReadOnly()


class TestTheLogWindowFinds(unittest.TestCase):
    def setUp(self):
        self.window = RunLogWindow("2026/07/25 08:20 (12s)",
                                   "[2026-07-25 08:20:02] Stage 1: sorting new arrivals\n"
                                   "[2026-07-25 08:20:05] moved alpha.mp4\n"
                                   "[2026-07-25 08:20:09] moved bravo.mp4")
        self.addCleanup(self.window.deleteLater)
        self.window.show()

    def _press_ctrl_f(self):
        [key] = [shortcut for shortcut in self.window.findChildren(QShortcut)
                 if shortcut.key() == QKeySequence(QKeySequence.StandardKey.Find)]
        key.activated.emit()

    def test_ctrl_f_shows_the_familys_find_bar(self):
        self._press_ctrl_f()

        assert self.window.findChild(FindBar).isVisible()

    def _find(self, word: str):
        self._press_ctrl_f()
        self.window.findChild(FindBar).findChild(QLineEdit).setText(word)

    def _count(self) -> str:
        return self.window.findChild(QLabel, "findCount").text()

    def _current_match_line(self) -> str:
        return self.window._view.textCursor().block().text()

    def test_a_word_in_the_log_marks_its_first_match(self):
        self._find("moved")

        assert self._count() == "1 of 2"
        assert self._current_match_line().endswith("moved alpha.mp4")

    def test_enter_moves_to_the_next_match(self):
        self._find("moved")

        QTest.keyClick(self.window.findChild(FindBar).findChild(QLineEdit), Qt.Key.Key_Return)

        assert self._count() == "2 of 2"
        assert self._current_match_line().endswith("moved bravo.mp4")

    def test_a_word_not_in_the_log_says_no_matches(self):
        self._find("charlie")

        assert self._count() == "No matches"

    def test_esc_closes_the_find_and_leaves_the_log_open(self):
        self._find("moved")

        QTest.keyClick(self.window.findChild(FindBar).findChild(QLineEdit), Qt.Key.Key_Escape)

        assert not self.window.findChild(FindBar).isVisible()
        assert self.window.isVisible()
        assert self.window._view.extraSelections() == []


if __name__ == "__main__":
    unittest.main()
