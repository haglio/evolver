from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QMimeData, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QLabel,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)
from shared_ui.colors import BLUE
from shared_ui.icons import qt_icon
from shared_ui.spacing import MARGIN_STANDARD

from gui.status_symbols import GRAY
from util import upscale_queue
from util.selection_highlight import SELECTION_HIGHLIGHT

if TYPE_CHECKING:
    from util.upscale_queue import Head, UpscaleQueue

VIDEO_MIME = "application/x-evolver-video"

# Windows colors this window.
_THE_RUN_HISTORYS_GRAY = GRAY.name()

ASK_AGAIN_SECONDS = 15.0

_COLUMNS = range(4)
_VIDEO = 1
_BESIDE_THE_VIDEO = (0, 2, 3)
# QHeaderView.resizeContentsPrecision: -1 measures every row, where its default stops at 1000.
_EVERY_ROW = -1

_STATE_WORDS = {
    upscale_queue.NEXT: "Next, once you're away from the computer",
    upscale_queue.UPSCALING: "Enhancing",
    upscale_queue.PAUSED: "Paused while you're at the computer",
    upscale_queue.ASKED_FOR: "Enhancing at your request",
    upscale_queue.STARTING: "Starting at your request",
    upscale_queue.FINISHING: "Done enhancing; Evolver's next run replaces the original with it",
}

_HELD_BACK_WORDS = {
    "topaz_busy": "waiting for another Topaz enhancement to finish",
    "low_ram": "waiting for memory to free up",
    "ai_clips_waiting": "waiting for the newly downloaded AI videos, which go first",
    "low_disk": "waiting for room on the drive",
    "topaz_sign_in_expired": "waiting for you to sign in to the Topaz Video app",
    "no_answer": "waiting for pCloud to answer",
}

_RUNS_NOW_TIP = ("Enhancing now, even while you're at the computer. "
                 "Click to let it wait until you are away.")
_WAITS_TIP = "Click to enhance this one now, even while you're at the computer."


def running_time(seconds: float | None) -> str:
    if seconds is None:
        return ""
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def dropped_video(mime: QMimeData) -> str:
    return bytes(mime.data(VIDEO_MIME)).decode("utf-8") if mime.hasFormat(VIDEO_MIME) else ""


class _QueueTree(QTreeWidget):
    moved = Signal(str, int)
    drag_ended = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setColumnCount(4)
        self.setHeaderLabels(["", "Video", "", "Length"])
        self.setRootIsDecorated(False)
        self.setUniformRowHeights(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setStyleSheet(SELECTION_HIGHLIGHT)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(self.header().ResizeMode.Fixed)
        self.header().setResizeContentsPrecision(_EVERY_ROW)
        self._widths_needed = dict.fromkeys(_COLUMNS, 0)
        self._dragging = False

    @property
    def is_dragging(self) -> bool:
        return self._dragging

    def fit_columns(self) -> int:
        self._widths_needed = {
            column: max(self.sizeHintForColumn(column), self.header().sectionSizeHint(column))
            for column in _COLUMNS}
        self._spread_columns()
        return sum(self._widths_needed.values())

    def _spread_columns(self) -> None:
        beside_the_video = sum(self._widths_needed[column] for column in _BESIDE_THE_VIDEO)
        for column in _BESIDE_THE_VIDEO:
            self.setColumnWidth(column, self._widths_needed[column])
        self.setColumnWidth(_VIDEO, max(self._widths_needed[_VIDEO],
                                        self.viewport().width() - beside_the_video))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._spread_columns()

    def videos(self) -> list[str]:
        return [self.topLevelItem(row).data(0, Qt.ItemDataRole.UserRole)
                for row in range(self.topLevelItemCount())]

    def move_video(self, video: str, row: int) -> None:
        was = self.videos().index(video)
        if row in (was, was + 1):
            return
        item = self.takeTopLevelItem(was)
        self.insertTopLevelItem(row - 1 if row > was else row, item)
        self.setCurrentItem(item)
        self.moved.emit(video, self.videos().index(video))

    def mimeData(self, items):
        carried = super().mimeData(items)
        video = items[0].data(0, Qt.ItemDataRole.UserRole) if items else ""
        carried.setData(VIDEO_MIME, str(video).encode("utf-8"))
        return carried

    def startDrag(self, actions):
        # Not super(): QAbstractItemView removes the dragged row after a move, taking the one just dropped.
        item = self.currentItem()
        if item is None or not item.flags() & Qt.ItemFlag.ItemIsDragEnabled:
            return
        rect = self.visualItemRect(item)
        drag = QDrag(self)
        drag.setMimeData(self.mimeData([item]))
        drag.setPixmap(self.viewport().grab(rect))
        drag.setHotSpot(QPoint(rect.width() // 10, rect.height() // 2))
        self._dragging = True
        # QDrag.exec runs an event loop of its own, so the refresh clock goes on firing while the
        # row is held in the air.
        try:
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            self._dragging = False
            self.drag_ended.emit()

    def dropEvent(self, event):
        video = dropped_video(event.mimeData())
        if not video or video not in self.videos():
            event.ignore()
            return
        event.setDropAction(Qt.DropAction.MoveAction)
        event.accept()
        self.move_video(video, self.dropped_row(event.position().toPoint()))

    def dropped_row(self, pos: QPoint) -> int:
        index = self.indexAt(pos)
        if not index.isValid():
            return self.topLevelItemCount()
        return index.row() + (0 if pos.y() < self.visualRect(index).center().y() else 1)


class UpscaleQueueWindow(QDialog):
    arranged = Signal(list)
    placed_first = Signal(str)
    now_requested = Signal(str)
    now_withdrawn = Signal()
    refresh_wanted = Signal()

    NARROWEST = 560

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Evolver — Enhance queue")
        self.setMinimumSize(self.NARROWEST, 400)
        self.resize(820, 680)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(MARGIN_STANDARD, MARGIN_STANDARD,
                                  MARGIN_STANDARD, MARGIN_STANDARD)
        layout.setSpacing(MARGIN_STANDARD)

        self._heading = QLabel()
        font = self._heading.font()
        font.setBold(True)
        self._heading.setFont(font)
        layout.addWidget(self._heading)

        hint = QLabel("Drag to reorder; the top video is the next one enhanced. Its "
                      "arrow enhances it right away, even while you're at the computer.")
        hint.setStyleSheet(f"color: {_THE_RUN_HISTORYS_GRAY}")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self._tree = _QueueTree()
        self._tree.moved.connect(self._on_moved)
        self._tree.drag_ended.connect(self._draw_what_waited)
        self._tree.itemClicked.connect(self._on_clicked)
        layout.addWidget(self._tree, stretch=1)

        self._pinned: set[str] = set()
        self._head: Head | None = None
        self._held: UpscaleQueue | None = None
        self._widest_columns = 0

        self._clock = QTimer(self)
        self._clock.setInterval(int(ASK_AGAIN_SECONDS * 1000))
        self._clock.timeout.connect(self.refresh_wanted)

    def show_queue(self, queue: UpscaleQueue) -> None:
        if self._tree.is_dragging:
            self._held = queue
            return
        self._held = None
        self._head = queue.head
        self._heading.setText(_queue_heading(queue.rows))
        self._pinned = {entry.video for entry in queue.rows if entry.pinned}
        scrolled = self._tree.verticalScrollBar().value()
        self._tree.clear()
        for entry in queue.rows:
            item = QTreeWidgetItem(["", entry.name, "", running_time(entry.seconds)])
            item.setTextAlignment(3, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item.setData(0, Qt.ItemDataRole.UserRole, entry.video)
            item.setToolTip(1, entry.video)
            self._tree.addTopLevelItem(item)
        self._mark_places()
        self._widen_for(self._tree.fit_columns())
        self._tree.verticalScrollBar().setValue(scrolled)

    def _widen_for(self, columns: int) -> None:
        if columns <= self._widest_columns:
            return
        self._widest_columns = columns
        around_the_columns = (2 * MARGIN_STANDARD + 2 * self._tree.frameWidth()
                              + self._tree.verticalScrollBar().sizeHint().width())
        screen = self.screen().availableGeometry()
        self.resize(max(self.width(), min(columns + around_the_columns, screen.width())),
                    self.height())
        past_the_edge = self.frameGeometry().right() - screen.right()
        if past_the_edge > 0:
            self.move(max(screen.left(), self.x() - past_the_edge), self.y())

    def showEvent(self, event):
        super().showEvent(event)
        self._clock.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._clock.stop()

    def _draw_what_waited(self) -> None:
        if self._held is not None:
            self.show_queue(self._held)

    def _on_clicked(self, item, column: int) -> None:
        if column != 0 or item is not self._tree.topLevelItem(0) or self._head is None:
            return
        if self._head.state == upscale_queue.FINISHING:
            return
        if self._head.runs_now:
            self._head = upscale_queue.Head(
                upscale_queue.UPSCALING if self._head.state == upscale_queue.ASKED_FOR
                else upscale_queue.NEXT, self._head.percent)
            self._mark_places()
            self.now_withdrawn.emit()
            return
        self._head = upscale_queue.Head(upscale_queue.STARTING)
        self._mark_places()
        self.now_requested.emit(self._tree.videos()[0])

    def _on_moved(self, video: str, row: int) -> None:
        if row == 0:
            self._head = upscale_queue.Head(upscale_queue.NEXT)
            self._mark_places()
            self.placed_first.emit(video)
            return
        videos = self._tree.videos()
        placed = max([row] + [at for at, name in enumerate(videos) if name in self._pinned])
        order = videos[:placed + 1]
        self._pinned = set(order)
        self._mark_places()
        self.arranged.emit(order)

    def _mark_places(self) -> None:
        flags = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
        for row in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(row)
            head = self._head if row == 0 else None
            item.setText(0, str(row + 1))
            item.setText(2, _state_words(head) if head else "")
            item.setIcon(0, _arrow(head))
            item.setToolTip(0, _arrow_tip(head))
            in_flight = head is not None and head.in_flight
            item.setFlags(flags if in_flight else flags | Qt.ItemFlag.ItemIsDragEnabled)


def _arrow(head: Head | None):
    if head is None or head.state == upscale_queue.FINISHING:
        return qt_icon("play", color=Qt.GlobalColor.transparent)
    return qt_icon("play", color=BLUE if head.runs_now else GRAY)


def _arrow_tip(head: Head | None) -> str:
    if head is None or head.state == upscale_queue.FINISHING:
        return ""
    return _RUNS_NOW_TIP if head.runs_now else _WAITS_TIP


def _queue_heading(rows: tuple) -> str:
    if not rows:
        return "Nothing is waiting to be enhanced"
    hours = sum(entry.seconds or 0.0 for entry in rows) / 3600
    videos = f"{len(rows)} video" + ("" if len(rows) == 1 else "s")
    return f"{videos}, {hours:.1f} hours of footage"


def _state_words(head: Head) -> str:
    words = _STATE_WORDS.get(head.state, head.state)
    if head.held_back:
        return f"{words} — {_HELD_BACK_WORDS.get(head.held_back, head.held_back)}"
    if head.percent is not None:
        return f"{words} — {head.percent}% done"
    return words
