from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from shared_ui.colors import GREEN, RED, TEXT_MUTED, TEXT_SECONDARY
from shared_ui.icons import draw_icon, icon_pixmap

GRAY = TEXT_MUTED

_MARK_PX = 16

CHECK = "check"
CROSS = "cross"
CIRCLE = "circle"

_MARKS = {
    "success": (CHECK, GREEN),
    "completed": (CHECK, GREEN),
    "warning": (CIRCLE, GRAY),
    "skipped": (CIRCLE, GRAY),
    "error": (CROSS, RED),
}

_NO_MARK = ("", GRAY)


def symbol_for(status: str) -> tuple[str, QColor]:
    return _MARKS.get(status, _NO_MARK)


# A QListWidgetItem's text takes one color for the whole string, so the run history carries
# its mark as the item's icon, where the color lands on the mark alone.
def status_icon(status: str) -> QIcon:
    mark, color = symbol_for(status)
    if not mark:
        return QIcon()
    return QIcon(icon_pixmap(mark, _MARK_PX, color))


def turning_icon(degrees: float) -> QIcon:
    pixmap = QPixmap(_MARK_PX, _MARK_PX)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(_MARK_PX / 2, _MARK_PX / 2)
    painter.rotate(degrees)
    painter.translate(-_MARK_PX / 2, -_MARK_PX / 2)
    draw_icon(painter, "working", TEXT_SECONDARY, size=_MARK_PX)
    painter.end()
    return QIcon(pixmap)
