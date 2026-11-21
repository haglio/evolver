from __future__ import annotations

from unittest.mock import patch

import pytest
from PySide6.QtCore import QMimeData, QPoint, Qt
from PySide6.QtWidgets import QLabel
from shared_ui.colors import BLUE
from shared_ui.testing import appending_to

from gui import queue_window
from gui.queue_window import VIDEO_MIME, UpscaleQueueWindow, dropped_video, running_time
from tests.gui_support import row_ground_past_its_text
from util.upscale_queue import (
    ASKED_FOR,
    FINISHING,
    NEXT,
    PAUSED,
    STARTING,
    UPSCALING,
    Entry,
    Head,
    UpscaleQueue,
)


def entry(video, name=None, seconds=754.0, pinned=False):
    return Entry(video=video, name=name or video, seconds=seconds, pinned=pinned)


def queue(head=None, *entries):
    return UpscaleQueue(rows=tuple(entries), head=head or Head(NEXT))


@pytest.fixture
def window():
    made = UpscaleQueueWindow()
    made.resize(700, 400)
    yield made
    made.deleteLater()


def icon_of(window, row: int):
    return window._tree.topLevelItem(row).icon(0).pixmap(16, 16).toImage()


def arrow(filled: bool):
    return queue_window._arrow(Head(ASKED_FOR if filled else NEXT)).pixmap(16, 16).toImage()


def blank_arrow():
    return queue_window._arrow(None).pixmap(16, 16).toImage()


def draggable(window, row: int) -> bool:
    return bool(window._tree.topLevelItem(row).flags() & Qt.ItemFlag.ItemIsDragEnabled)


def click(window, row: int, column: int = 0) -> None:
    window._tree.itemClicked.emit(window._tree.topLevelItem(row), column)


class TestWhatItShows:
    def test_the_window_is_named_the_enhance_queue(self, window):
        assert window.windowTitle() == "Evolver — Enhance queue"

    def test_every_video_is_a_numbered_row_in_order(self, window):
        window.show_queue(queue(None,
                                  entry("lagoon/0 unsorted/a.mp4", "Jane Doe - Alpha Study 3"),
                                  entry("lagoon/0 unsorted/b.mp4", "b", seconds=None)))

        assert window._tree.videos() == ["lagoon/0 unsorted/a.mp4", "lagoon/0 unsorted/b.mp4"]
        assert window._tree.topLevelItem(0).text(1) == "Jane Doe - Alpha Study 3"
        assert window._tree.topLevelItem(0).text(3) == "12:34"
        assert window._tree.topLevelItem(0).text(0) == "1"
        assert window._tree.topLevelItem(1).text(0) == "2"
        assert window._tree.topLevelItem(1).text(3) == ""

    def test_the_first_row_says_what_is_happening_to_its_video(self, window):
        window.show_queue(queue(Head(UPSCALING, percent=41),
                                  entry("lagoon/0 unsorted/a.mp4"),
                                  entry("lagoon/0 unsorted/b.mp4")))

        assert window._tree.topLevelItem(0).text(2) == "Enhancing — 41% done"
        assert window._tree.topLevelItem(1).text(2) == ""

    @pytest.mark.parametrize(("head", "words"), [
        (Head(NEXT), "Next, once you're away from the computer"),
        (Head(PAUSED, percent=41), "Paused while you're at the computer — 41% done"),
        (Head(ASKED_FOR, percent=2), "Enhancing at your request — 2% done"),
        (Head(STARTING, held_back="topaz_busy"),
         "Starting at your request — waiting for another Topaz enhancement to finish"),
        (Head(STARTING, held_back="low_ram"),
         "Starting at your request — waiting for memory to free up"),
        (Head(FINISHING), "Done enhancing; Evolver's next run replaces the original with it"),
    ])
    def test_each_state_reads_as_words_rather_than_the_stages_own(self, window, head, words):
        window.show_queue(queue(head, entry("lagoon/0 unsorted/a.mp4")))

        assert window._tree.topLevelItem(0).text(2) == words

    def test_with_the_switch_off_the_next_one_waits_for_the_switch(self, window):
        window.set_nonai_enabled(False)
        window.show_queue(queue(Head(NEXT), entry("lagoon/0 unsorted/a.mp4")))

        assert window._tree.topLevelItem(0).text(2) == (
            "Next, once Enhance non-AI when idle is switched on")

    def test_switching_it_on_while_open_brings_back_the_wait_for_you_to_leave(self, window):
        window.set_nonai_enabled(False)
        window.show_queue(queue(Head(NEXT), entry("lagoon/0 unsorted/a.mp4")))

        window.set_nonai_enabled(True)

        assert window._tree.topLevelItem(0).text(2) == "Next, once you're away from the computer"

    def test_with_the_switch_off_a_video_asked_for_still_says_it_is_enhancing(self, window):
        window.set_nonai_enabled(False)
        window.show_queue(queue(Head(ASKED_FOR, percent=2), entry("lagoon/0 unsorted/a.mp4")))

        assert window._tree.topLevelItem(0).text(2) == "Enhancing at your request — 2% done"

    def test_the_heading_counts_the_videos_and_their_hours(self, window):
        window.show_queue(queue(None,
                                  entry("lagoon/0 unsorted/a.mp4", seconds=3600.0),
                                  entry("lagoon/0 unsorted/b.mp4", seconds=1800.0)))

        assert window._heading.text() == "2 videos, 1.5 hours of footage"

    def test_an_empty_queue_says_so(self, window):
        window.show_queue(UpscaleQueue(rows=(), head=None))

        assert window._heading.text() == "Nothing is waiting to be enhanced"
        assert window._tree.videos() == []

    def test_the_hint_says_how_to_reorder_and_what_the_arrow_does(self, window):
        hints = [label.text() for label in window.findChildren(QLabel) if label is not window._heading]

        assert hints == ["Drag to reorder; the top video is the next one enhanced. Its "
                         "arrow enhances it right away, even while you're at the computer."]

    @pytest.mark.parametrize(("head", "tip"), [
        (Head(ASKED_FOR, percent=2),
         "Enhancing now, even while you're at the computer. Click to let it wait until you are away."),
        (Head(NEXT), "Click to enhance this one now, even while you're at the computer."),
    ])
    def test_the_arrows_tooltip_says_what_a_click_does(self, window, head, tip):
        window.show_queue(queue(head, entry("lagoon/0 unsorted/a.mp4")))

        assert window._tree.topLevelItem(0).toolTip(0) == tip

    def test_the_picked_row_wears_the_familys_blue(self, window):
        window.show_queue(queue(None, entry("lagoon/0 unsorted/a.mp4", "a"),
                                  entry("lagoon/0 unsorted/b.mp4", "b")))
        window.show()
        window._tree.setCurrentItem(window._tree.topLevelItem(1))

        assert window._tree.horizontalScrollBar().maximum() == 0
        assert row_ground_past_its_text(window._tree, 1) == BLUE.name()
        assert row_ground_past_its_text(window._tree, 0) != BLUE.name()


class TestTheVideoColumn:
    LONG_NAME = "Jane Doe - " + "a made-up title that goes on " * 4

    def test_it_holds_the_longest_name_whole_however_far_down_the_list_it_is(self, window):
        rows = [entry(f"lagoon/0 unsorted/{n}.mp4", f"video {n}") for n in range(1200)]
        rows.append(entry("lagoon/0 unsorted/long.mp4", self.LONG_NAME))

        window.show_queue(queue(Head(STARTING, held_back="topaz_busy"), *rows))

        assert (window._tree.columnWidth(1)
                >= window._tree.fontMetrics().horizontalAdvance(self.LONG_NAME))

    def test_the_words_beside_a_long_name_are_whole_too(self, window):
        window.show_queue(queue(Head(STARTING, held_back="topaz_busy"),
                                entry("lagoon/0 unsorted/long.mp4", self.LONG_NAME)))

        words = window._tree.topLevelItem(0).text(2)
        assert window._tree.columnWidth(2) >= window._tree.fontMetrics().horizontalAdvance(words)

    def test_short_names_leave_the_length_at_the_lists_right_edge(self, window):
        window.show_queue(queue(None, entry("lagoon/0 unsorted/a.mp4", "a")))
        window.show()

        tree = window._tree
        assert sum(tree.columnWidth(column) for column in range(4)) == tree.viewport().width()

    NARROW = UpscaleQueueWindow.NARROWEST
    WIDER_THAN_NARROW = queue(Head(UPSCALING),
                              entry("lagoon/0 unsorted/a.mp4", "Jane Doe - a made-up title, part 2"))

    def test_the_window_widens_until_the_longest_name_needs_no_sideways_scrolling(self, window):
        window.resize(self.NARROW, 400)
        window.show()

        window.show_queue(self.WIDER_THAN_NARROW)

        assert self.NARROW < window.width() < window.screen().availableGeometry().width()
        assert window._tree.horizontalScrollBar().maximum() == 0

    def test_a_window_that_widens_near_the_screens_edge_stays_on_the_screen(self, window):
        screen = window.screen().availableGeometry()
        window.resize(self.NARROW, 400)
        window.move(screen.right() - self.NARROW, screen.top())
        window.show()

        window.show_queue(self.WIDER_THAN_NARROW)

        assert window.width() > self.NARROW
        assert window.frameGeometry().right() <= screen.right()

    def test_a_window_he_narrowed_is_not_widened_again_by_the_same_lineup(self, window):
        window.show()
        window.show_queue(self.WIDER_THAN_NARROW)
        window.resize(self.NARROW, 400)

        window.show_queue(self.WIDER_THAN_NARROW)

        assert window.width() == self.NARROW

    def test_a_window_wider_than_the_screen_would_be_stops_at_the_screen(self, window):
        window.show()

        window.show_queue(queue(None, entry("lagoon/0 unsorted/long.mp4", self.LONG_NAME)))

        assert window.width() == window.screen().availableGeometry().width()


class TestOnlyTheFirstRowHasTheArrow:
    def test_it_is_filled_while_the_first_row_runs_whoever_is_here(self, window):
        window.show_queue(queue(Head(ASKED_FOR, percent=2),
                                  entry("lagoon/0 unsorted/a.mp4"),
                                  entry("lagoon/0 unsorted/b.mp4")))

        assert icon_of(window, 0) == arrow(filled=True)
        assert icon_of(window, 1) == blank_arrow()

    def test_it_is_hollow_while_the_first_row_waits_for_you_to_leave(self, window):
        window.show_queue(queue(Head(PAUSED, percent=41), entry("lagoon/0 unsorted/a.mp4")))

        assert icon_of(window, 0) == arrow(filled=False)

    def test_a_video_whose_encode_has_ended_has_none_to_click(self, window):
        window.show_queue(queue(Head(FINISHING), entry("lagoon/0 unsorted/a.mp4")))

        assert icon_of(window, 0) == blank_arrow()

    def test_clicking_a_hollow_one_asks_for_that_video_now(self, window):
        window.show_queue(queue(Head(NEXT), entry("lagoon/0 unsorted/a.mp4"),
                                  entry("lagoon/0 unsorted/b.mp4")))
        asked, withdrawn = [], []
        window.now_requested.connect(appending_to(asked))
        window.now_withdrawn.connect(lambda: withdrawn.append(True))

        click(window, 0)

        assert asked == ["lagoon/0 unsorted/a.mp4"]
        assert withdrawn == []
        assert icon_of(window, 0) == arrow(filled=True)

    def test_clicking_a_filled_one_hands_the_video_back_to_your_presence(self, window):
        window.show_queue(queue(Head(ASKED_FOR, percent=2), entry("lagoon/0 unsorted/a.mp4")))
        asked, withdrawn = [], []
        window.now_requested.connect(appending_to(asked))
        window.now_withdrawn.connect(lambda: withdrawn.append(True))

        click(window, 0)

        assert withdrawn == [True]
        assert asked == []
        assert icon_of(window, 0) == arrow(filled=False)
        assert window._tree.topLevelItem(0).text(2) == "Enhancing — 2% done"

    def test_the_rest_of_the_row_is_not_the_arrow(self, window):
        window.show_queue(queue(Head(NEXT), entry("lagoon/0 unsorted/a.mp4")))
        asked = []
        window.now_requested.connect(appending_to(asked))

        click(window, 0, column=1)

        assert asked == []

    def test_a_second_row_is_not_the_arrow_either(self, window):
        window.show_queue(queue(Head(NEXT), entry("lagoon/0 unsorted/a.mp4"),
                                  entry("lagoon/0 unsorted/b.mp4")))
        asked = []
        window.now_requested.connect(appending_to(asked))

        click(window, 1)

        assert asked == [], "one video is asked for at a time"


class TestWhatItSaysTheUserDid:
    def _arrangements(self, window):
        seen = []
        window.arranged.connect(appending_to(seen))
        return seen

    def test_a_video_dragged_to_the_top_goes_first_and_waits_like_any_other(self, window):
        window.show_queue(queue(Head(UPSCALING, percent=41),
                                  *(entry(f"lagoon/0 unsorted/{name}.mp4") for name in "abc")))
        asked, first = [], []
        window.now_requested.connect(appending_to(asked))
        window.placed_first.connect(appending_to(first))
        seen = self._arrangements(window)

        window._tree.move_video("lagoon/0 unsorted/c.mp4", 0)

        assert first == ["lagoon/0 unsorted/c.mp4"]
        assert asked == []
        assert seen == []
        assert window._tree.videos() == ["lagoon/0 unsorted/c.mp4", "lagoon/0 unsorted/a.mp4",
                                         "lagoon/0 unsorted/b.mp4"]
        assert window._tree.topLevelItem(0).text(2) == "Next, once you're away from the computer"
        assert window._tree.topLevelItem(1).text(2) == ""
        assert icon_of(window, 0) == arrow(filled=False)

    def test_a_video_dragged_lower_down_keeps_everything_above_it_where_it_is(self, window):
        window.show_queue(queue(None, *(entry(f"lagoon/0 unsorted/{name}.mp4")
                                          for name in "abcd")))
        seen = self._arrangements(window)

        window._tree.move_video("lagoon/0 unsorted/d.mp4", 2)

        assert seen == [["lagoon/0 unsorted/a.mp4", "lagoon/0 unsorted/b.mp4",
                         "lagoon/0 unsorted/d.mp4"]]
        assert window._tree.topLevelItem(2).text(0) == "3"

    def test_a_video_pushed_below_a_placed_one_keeps_that_place_in_the_order(self, window):
        window.show_queue(queue(None,
                                  entry("lagoon/0 unsorted/a.mp4", pinned=True),
                                  entry("lagoon/0 unsorted/b.mp4"),
                                  entry("lagoon/0 unsorted/c.mp4")))
        seen = self._arrangements(window)

        window._tree.move_video("lagoon/0 unsorted/c.mp4", 1)

        assert seen == [["lagoon/0 unsorted/a.mp4", "lagoon/0 unsorted/c.mp4"]]

    def test_a_row_dropped_back_where_it_was_changes_nothing(self, window):
        window.show_queue(queue(None, *(entry(f"lagoon/0 unsorted/{name}.mp4")
                                          for name in "abc")))
        seen = self._arrangements(window)

        window._tree.move_video("lagoon/0 unsorted/b.mp4", 1)
        window._tree.move_video("lagoon/0 unsorted/b.mp4", 2)

        assert seen == []

    def test_the_video_being_upscaled_cannot_be_dragged_off_the_top(self, window):
        window.show_queue(queue(Head(UPSCALING, percent=41),
                                  entry("lagoon/0 unsorted/a.mp4"),
                                  entry("lagoon/0 unsorted/b.mp4")))

        assert not draggable(window, 0)
        assert draggable(window, 1)

    def test_a_first_row_that_is_merely_next_can_be_dragged(self, window):
        window.show_queue(queue(Head(NEXT), entry("lagoon/0 unsorted/a.mp4"),
                                  entry("lagoon/0 unsorted/b.mp4")))

        assert draggable(window, 0)

    def test_a_drag_that_ends_in_a_move_leaves_every_row_in_the_list(self, window):
        window.show_queue(queue(None, *(entry(f"lagoon/0 unsorted/{name}.mp4")
                                          for name in "abc")))
        window._tree.setCurrentItem(window._tree.topLevelItem(2))

        with patch.object(queue_window, "QDrag") as drag:
            drag.return_value.exec.return_value = Qt.DropAction.MoveAction
            window._tree.startDrag(Qt.DropAction.MoveAction)

        assert window._tree.videos() == [f"lagoon/0 unsorted/{name}.mp4" for name in "abc"]

    def test_where_a_drop_lands_is_the_half_of_the_row_it_was_let_go_over(self, window):
        window.show_queue(queue(None, *(entry(f"lagoon/0 unsorted/{name}.mp4")
                                          for name in "abc")))
        tree = window._tree
        second = tree.visualItemRect(tree.topLevelItem(1))

        assert tree.dropped_row(QPoint(20, second.top() + 1)) == 1
        assert tree.dropped_row(QPoint(20, second.top() + second.height() - 1)) == 2
        assert tree.dropped_row(QPoint(20, second.top() + 400)) == 3

    def test_a_lineup_arriving_mid_drag_waits_for_the_row_to_land(self, window):
        window.show_queue(queue(None, entry("lagoon/0 unsorted/a.mp4")))
        window._tree._dragging = True

        window.show_queue(queue(None, entry("lagoon/0 unsorted/z.mp4")))

        assert window._tree.videos() == ["lagoon/0 unsorted/a.mp4"]

    def test_the_lineup_that_waited_is_drawn_once_the_row_lands(self, window):
        window.show_queue(queue(None, entry("lagoon/0 unsorted/a.mp4")))
        window._tree._dragging = True
        window.show_queue(queue(None, entry("lagoon/0 unsorted/z.mp4")))

        window._tree._dragging = False
        window._tree.drag_ended.emit()

        assert window._tree.videos() == ["lagoon/0 unsorted/z.mp4"]


class TestRunningTime:
    @pytest.mark.parametrize(("seconds", "shown"), [
        (None, ""), (0.0, "0:00"), (65.0, "1:05"), (754.0, "12:34"), (3784.0, "1:03:04"),
    ])
    def test_reads_as_a_clock(self, seconds, shown):
        assert running_time(seconds) == shown


class TestADragCarryingNoVideo:
    def test_it_reads_as_an_empty_name(self):
        assert dropped_video(QMimeData()) == ""

    def test_a_dragged_row_carries_its_own_video_whatever_row_is_selected(self, window):
        window.show_queue(queue(None, *(entry(f"lagoon/0 unsorted/{name}.mp4") for name in "abc")))
        window._tree.setCurrentItem(window._tree.topLevelItem(0))

        carried = window._tree.mimeData([window._tree.topLevelItem(2)])

        assert dropped_video(carried) == "lagoon/0 unsorted/c.mp4"

    def test_a_dragged_video_is_read_back_by_name(self):
        carried = QMimeData()
        carried.setData(VIDEO_MIME, b"lagoon/b.mp4")

        assert dropped_video(carried) == "lagoon/b.mp4"


class TestAnOpenWindow:
    def test_asks_again_on_its_own_clock_while_open(self, window):
        asked = []
        window.refresh_wanted.connect(lambda: asked.append(True))

        window.show()
        running = window._clock.isActive()
        window._clock.timeout.emit()
        window.hide()

        assert running
        assert window._clock.interval() == int(
            queue_window.ASK_AGAIN_SECONDS * 1000)
        assert asked == [True], "the encode is parked, thawed and climbs between the ten-minute runs"
        assert not window._clock.isActive()
