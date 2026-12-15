from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QAction, QPainter, QPen, QPixmap, QRegion
from PySide6.QtWidgets import QMenu, QToolButton, QToolTip, QWidget
from shared_ui.chrome import toolbar_padding
from shared_ui.colors import TOGGLE_HANDLE
from shared_ui.spacing import BUTTON_ICON, BUTTON_PAD_H_TIGHT, MARGIN_STANDARD
from shared_ui.toggle_switch import ToggleSwitch


def _draw_at_the_end(painter: QPainter, switch: ToggleSwitch, row: QRect, inset: int) -> QRectF:
    pixel_ratio = painter.device().devicePixelRatioF()
    pixmap = _pixmap_of(switch, pixel_ratio)
    corner = QPoint(row.right() - inset - switch.width(), row.center().y() - switch.height() // 2)
    painter.drawPixmap(corner, pixmap)
    pill = QRectF(QRegion(pixmap.mask()).boundingRect())
    return QRectF(pill.topLeft() / pixel_ratio, pill.size() / pixel_ratio).translated(QPointF(corner))


def _outline(painter: QPainter, pill: QRectF) -> None:
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(TOGGLE_HANDLE, 1))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    edge = pill.adjusted(0.5, 0.5, -0.5, -0.5)
    painter.drawRoundedRect(edge, edge.height() / 2, edge.height() / 2)


def _pixmap_of(switch: ToggleSwitch, pixel_ratio: float) -> QPixmap:
    pixmap = QPixmap(switch.size() * pixel_ratio)
    pixmap.setDevicePixelRatio(pixel_ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    switch.render(pixmap, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    return pixmap


def _repaint_on_toggle(switch: ToggleSwitch, widget) -> None:
    switch.resize(switch.sizeHint())
    switch.toggled.connect(lambda _on: widget.update())


def _only_repeats_its_label(action: QAction | None) -> bool:
    return action is not None and action.toolTip() == action.text()


class MenuWithSwitches(QMenu):

    def __init__(self):
        super().__init__()
        self._switches: dict[QAction, ToggleSwitch] = {}
        self.setToolTipsVisible(True)

    def put_switch_on(self, action: QAction, switch: ToggleSwitch) -> None:
        _repaint_on_toggle(switch, self)
        self._switches[action] = switch
        room = self._width_of_a_row_holding(action) + MARGIN_STANDARD + switch.width()
        self.setMinimumWidth(max(self.minimumWidth(), room))

    def _width_of_a_row_holding(self, action: QAction) -> int:
        alone = QMenu()
        alone.setStyleSheet(self.styleSheet())
        alone.addAction(action)
        return alone.sizeHint().width()

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip and _only_repeats_its_label(self.actionAt(event.pos())):
            QToolTip.hideText()
            return True
        return super().event(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        for action, switch in self._switches.items():
            pill = _draw_at_the_end(painter, switch, self.actionGeometry(action), MARGIN_STANDARD)
            if action is self.activeAction():
                _outline(painter, pill)
        painter.end()


def toolbar_button(action: QAction, button: QToolButton | None = None) -> QToolButton:
    button = QToolButton() if button is None else button
    button.setDefaultAction(action)
    button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    button.setIconSize(QSize(BUTTON_ICON, BUTTON_ICON))
    return button


class SwitchButton(QToolButton):

    def __init__(self, action: QAction, switch: ToggleSwitch):
        super().__init__()
        toolbar_button(action, self)
        self.setAutoRaise(True)
        _repaint_on_toggle(switch, self)
        self._switch = switch
        self.setStyleSheet(
            toolbar_padding(right=MARGIN_STANDARD + switch.width() + BUTTON_PAD_H_TIGHT))

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        _draw_at_the_end(painter, self._switch, self.rect(), BUTTON_PAD_H_TIGHT)
        painter.end()
