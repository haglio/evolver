from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
from PySide6.QtCore import QLineF, QPointF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shared_ui import colors, palette
from shared_ui.fonts import SIZE_SMALL, SIZE_TINY
from shared_ui.icons import qt_icon
from shared_ui.spacing import BUTTON_GROUP_GAP, GAP_MEDIUM, HAIRLINE, MARGIN_STANDARD

from evolver import ALL_STAGES, SECTIONS, STAGE_LABELS, STAGES
from gui.run_history import RunHistory
from gui.run_record import in_display_zone

STAGE_COLORS = {stage.key: QColor(*stage.color) for stage in STAGES}

_LIMIT_SECONDS = 600.0
_ROOM_ABOVE_THE_10_MINUTE_LINE = 100.0
_Y_MAX = _LIMIT_SECONDS + _ROOM_ABOVE_THE_10_MINUTE_LINE
_FEWEST_TICKS = 3
_MOST_TICKS = 7
_SECONDS_PER_MINUTE = 60
PLOT_LEFT = 70
_MARGIN_TOP = 20
_MARGIN_LOWER = 50

BAND_ALPHA = 180

_LEGEND_POINT_SIZE = SIZE_TINY
_LEGEND_SWATCH = 10
_LEGEND_PADDING = GAP_MEDIUM
_LEGEND_TEXT_GAP = GAP_MEDIUM
_LEGEND_LINE_HEIGHT = 16
_LEGEND_INSET = MARGIN_STANDARD
_LEGEND_DROP = 10
_LEGEND_HEADING_POINT_SIZE = SIZE_SMALL
_LEGEND_HEADING_HEIGHT = 20
_LEGEND_SECTION_GAP = GAP_MEDIUM


def _legend_font() -> QFont:
    font = QFont()
    font.setPointSize(_LEGEND_POINT_SIZE)
    return font


def _heading_font() -> QFont:
    font = QFont()
    font.setPointSize(_LEGEND_HEADING_POINT_SIZE)
    font.setBold(True)
    return font


def legend_lines() -> tuple[tuple[str, str | None], ...]:
    return tuple(
        line for section in SECTIONS
        for line in ((section.heading, None), *((STAGE_LABELS[stage.key], stage.key) for stage in section.stages)))


def legend_width() -> int:
    metrics = QFontMetrics(_legend_font())
    widest = max(metrics.horizontalAdvance(label) for label in STAGE_LABELS.values())
    widest_heading = max(QFontMetrics(_heading_font()).horizontalAdvance(section.heading) for section in SECTIONS)
    return _LEGEND_PADDING + max(_LEGEND_SWATCH + _LEGEND_TEXT_GAP + widest, widest_heading) + _LEGEND_PADDING


def legend_rows() -> tuple[tuple[int, str, str | None], ...]:
    rows = []
    top = 0
    for text, stage_key in legend_lines():
        if stage_key is None and rows:
            top += _LEGEND_SECTION_GAP
        rows.append((top, text, stage_key))
        top += _LEGEND_LINE_HEIGHT if stage_key is not None else _LEGEND_HEADING_HEIGHT
    return tuple(rows)


def _legend_height() -> int:
    top, _text, _stage_key = legend_rows()[-1]
    return _LEGEND_PADDING + top + _LEGEND_LINE_HEIGHT + _LEGEND_PADDING


def legend_bottom() -> int:
    return _MARGIN_TOP + _LEGEND_DROP + _legend_height()


def _chart_height_for_its_legend() -> int:
    return legend_bottom() + _LEGEND_INSET


def chart_right_margin() -> int:
    return legend_width() + 2 * _LEGEND_INSET


def _pick_y_ticks(y_max: float) -> list[float]:
    nice = [1, 2, 5, 10, 15, 30, 60, 120, 180, 300, 600]
    best_step = nice[-1]
    for step in nice:
        count = int(y_max // step)
        if count >= _FEWEST_TICKS:
            best_step = step
            if count <= _MOST_TICKS:
                break
    ticks = []
    val = best_step
    while val <= y_max:
        ticks.append(val)
        val += best_step
    return ticks


def _label_count(chart_w: int) -> int:
    return min(12, max(2, chart_w // 70))


def _x_axis_labels(t_min: float, t_max: float, count: int) -> list[str]:
    span = t_max - t_min or 1.0
    moments = [in_display_zone(datetime.fromtimestamp(t_min + span * i / (count - 1), UTC))
               for i in range(count)]
    dates = [moment.strftime("%m/%d") for moment in moments]
    return [
        moment.strftime("%m/%d\n%H:%M")
        if dates.count(date) > 1 else date
        for moment, date in zip(moments, dates, strict=True)
    ]


def _running_means(durations: np.ndarray) -> np.ndarray:
    return np.cumsum(durations, axis=1) / np.arange(1, durations.shape[1] + 1)


@dataclass(frozen=True)
class _Plot:
    left: int
    top: int
    width: int
    height: int
    started: np.ndarray
    series: np.ndarray
    y_max: float
    t_min: float
    t_max: float

    def x_of(self, moments: np.ndarray) -> np.ndarray:
        span = self.t_max - self.t_min or 1.0
        return self.left + self.width * (moments - self.t_min) / span

    def y_of(self, seconds):
        return self.top + self.height * (1 - seconds / self.y_max)


@dataclass(frozen=True)
class _PixelColumns:
    x: np.ndarray
    first: np.ndarray
    lowest: np.ndarray
    highest: np.ndarray
    last: np.ndarray
    mean: np.ndarray

    @classmethod
    def of(cls, xs: np.ndarray, heights: np.ndarray, pixels_per_unit: float) -> _PixelColumns:
        pixel = np.floor(xs * pixels_per_unit)
        starts = np.flatnonzero(np.r_[True, pixel[1:] != pixel[:-1]])
        ends = np.r_[starts[1:], len(xs)] - 1
        runs = ends - starts + 1
        return cls(
            x=np.add.reduceat(xs, starts) / runs,
            first=heights[:, starts],
            lowest=np.minimum.reduceat(heights, starts, axis=1),
            highest=np.maximum.reduceat(heights, starts, axis=1),
            last=heights[:, ends],
            mean=np.add.reduceat(heights, starts, axis=1) / runs,
        )


def _polygon(xs: np.ndarray, ys: np.ndarray) -> QPolygonF:
    return QPolygonF([QPointF(x, y) for x, y in zip(xs.tolist(), ys.tolist(), strict=True)])


def _lines(x0: np.ndarray, y0: np.ndarray, x1: np.ndarray, y1: np.ndarray) -> list[QLineF]:
    return [QLineF(*ends) for ends in zip(
        x0.tolist(), y0.tolist(), x1.tolist(), y1.tolist(), strict=True)]


def _paint_band(painter: QPainter, plot: _Plot, xs: np.ndarray, floor: np.ndarray,
                top: np.ndarray, color: QColor):
    fill = QColor(color)
    fill.setAlpha(BAND_ALPHA)
    painter.setBrush(fill)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawPolygon(_polygon(np.r_[xs, xs[::-1]], plot.y_of(np.r_[floor, top[::-1]])))


def _paint_band_top(painter: QPainter, plot: _Plot, columns: _PixelColumns, row: int,
                    floor: np.ndarray, color: QColor):
    painter.setPen(QPen(color, 1))

    def y_of(own_seconds: np.ndarray) -> np.ndarray:
        return plot.y_of(np.minimum(floor + own_seconds, plot.y_max))

    upper = y_of(columns.highest[row])
    lower = y_of(columns.lowest[row])
    moved = lower - upper >= 1.0
    _draw_vertical_lines(
        painter, _lines(columns.x[moved], upper[moved], columns.x[moved], lower[moved]))
    painter.drawLines(_lines(columns.x[:-1], y_of(columns.last[row])[:-1],
                             columns.x[1:], y_of(columns.first[row])[1:]))


def _paint_average_top(painter: QPainter, plot: _Plot, xs: np.ndarray, top: np.ndarray,
                       color: QColor):
    painter.setPen(QPen(color, 1))
    ys = plot.y_of(top)
    painter.drawLines(_lines(xs[:-1], ys[:-1], xs[1:], ys[1:]))


def _draw_vertical_lines(painter: QPainter, lines: list[QLineF]):
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    painter.drawLines(lines)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)


class StackedAreaChart(QWidget):
    def __init__(self, history: RunHistory, parent=None):
        super().__init__(parent)
        self._history = history
        self._mode = "historical"
        self._fit = False
        self._time_range: tuple[float, float] | None = None
        self.setMinimumSize(600, 400)

    def set_mode(self, mode: str):
        self._mode = mode
        self.update()

    def set_fit(self, fit: bool):
        self._fit = fit
        self.update()

    def set_time_range(self, start: float, end: float):
        self._time_range = (start, end)
        self.update()

    def _compute_series(self) -> np.ndarray:
        durations = self._history.durations
        return _running_means(durations) if self._mode == "averages" else durations

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), colors.WHITE)

        plot = self._plot()
        if plot is None:
            painter.end()
            return
        if not len(plot.started):
            painter.setPen(colors.TEXT_MUTED)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No run data")
            painter.end()
            return

        self._paint_bands(painter, plot)
        self._paint_limit_line(painter, plot)
        self._paint_y_axis(painter, plot)
        self._paint_x_axis(painter, plot)
        self._draw_legend(painter, self.width(), plot.top)
        painter.end()

    def _plot(self) -> _Plot | None:
        chart_w = self.width() - PLOT_LEFT - chart_right_margin()
        chart_h = self.height() - _MARGIN_TOP - _MARGIN_LOWER
        if chart_w <= 0 or chart_h <= 0:
            return None

        started = self._history.started
        t_min, t_max = self._time_range or (
            (float(started.min()), float(started.max())) if len(started) else (0.0, 0.0))
        inside = (started >= t_min) & (started <= t_max)
        series = self._compute_series()[:, inside]
        return _Plot(
            left=PLOT_LEFT,
            top=_MARGIN_TOP,
            width=chart_w,
            height=chart_h,
            started=started[inside],
            series=series,
            y_max=self._y_max(series),
            t_min=t_min,
            t_max=t_max,
        )

    def _y_max(self, series: np.ndarray) -> float:
        if not self._fit:
            return _Y_MAX
        tallest = float(series.sum(axis=0).max(initial=0.0))
        return max(tallest * 1.15, 1.0)

    def _paint_bands(self, painter: QPainter, plot: _Plot):
        columns = _PixelColumns.of(plot.x_of(plot.started), plot.series, self.devicePixelRatioF())
        stacked = np.cumsum(columns.mean, axis=0)
        floors = stacked - columns.mean
        tops = np.minimum(stacked, plot.y_max)
        for row, stage_key in enumerate(ALL_STAGES):
            color = STAGE_COLORS[stage_key]
            floor = np.minimum(floors[row], plot.y_max)
            _paint_band(painter, plot, columns.x, floor, tops[row], color)
            if self._mode == "averages":
                _paint_average_top(painter, plot, columns.x, tops[row], color)
            else:
                _paint_band_top(painter, plot, columns, row, floor, color)

    def _paint_limit_line(self, painter: QPainter, plot: _Plot):
        font = QFont()
        font.setPointSize(SIZE_TINY)
        painter.setFont(font)
        if plot.y_max < _LIMIT_SECONDS:
            return
        limit_y = int(plot.y_of(_LIMIT_SECONDS))
        painter.setPen(QPen(colors.TEXT_MUTED, 1, Qt.PenStyle.DotLine))
        painter.drawLine(plot.left, limit_y, plot.left + plot.width, limit_y)
        painter.setPen(colors.TEXT_MUTED)
        painter.drawText(plot.left + plot.width - 40, limit_y - 4, "10 min")

    def _paint_y_axis(self, painter: QPainter, plot: _Plot):
        painter.setPen(colors.BORDER_SUBTLE)
        for secs in _pick_y_ticks(plot.y_max):
            y = int(plot.y_of(secs))
            painter.drawLine(plot.left - 4, y, plot.left, y)
            painter.drawText(plot.left - 35, y + 4,
                             f"{secs / _SECONDS_PER_MINUTE:.0f}m" if secs >= _SECONDS_PER_MINUTE else f"{secs:.0f}s")

        painter.save()
        painter.setPen(colors.BG_KEYCAP)
        label_font = QFont()
        label_font.setPointSize(SIZE_SMALL)
        painter.setFont(label_font)
        painter.translate(14, plot.top + plot.height // 2)
        painter.rotate(-90)
        painter.drawText(-40, 0, "run duration")
        painter.restore()

    def _paint_x_axis(self, painter: QPainter, plot: _Plot):
        baseline_y = int(plot.y_of(0))
        painter.setPen(colors.TEXT_MUTED)
        painter.drawLine(plot.left, baseline_y, plot.left + plot.width, baseline_y)
        painter.drawLine(plot.left, plot.top, plot.left, baseline_y)

        font = QFont()
        font.setPointSize(SIZE_TINY)
        painter.setFont(font)
        painter.setPen(colors.BORDER_SUBTLE)
        labels = _x_axis_labels(plot.t_min, plot.t_max, _label_count(plot.width))
        for i, label in enumerate(labels):
            x = int(plot.left + plot.width * i / (len(labels) - 1))
            date, _, time = label.partition("\n")
            painter.drawText(x - 15, baseline_y + 14, date)
            if time:
                painter.drawText(x - 12, baseline_y + 26, time)

    def _draw_legend(self, painter: QPainter, widget_w: int, top_y: int):
        painter.setFont(_legend_font())

        swatch_size = _LEGEND_SWATCH
        padding = _LEGEND_PADDING
        legend_w = legend_width()

        lx = widget_w - legend_w - _LEGEND_INSET
        ly = int(top_y + _LEGEND_DROP)

        legend_h = _legend_height()

        bg = QColor(*palette.WHITE, 220)
        painter.setBrush(bg)
        painter.setPen(colors.BORDER_DEFAULT)
        painter.drawRect(lx, ly, legend_w, legend_h)

        for top, text, stage_key in legend_rows():
            y_pos = ly + padding + top
            if stage_key is None:
                _draw_legend_heading(painter, text, lx + padding, y_pos, legend_w - 2 * padding)
                continue
            color = STAGE_COLORS[stage_key]
            painter.setBrush(color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRect(lx + padding, y_pos, swatch_size, swatch_size)
            painter.setPen(colors.BG_TERTIARY)
            painter.drawText(lx + padding + swatch_size + _LEGEND_TEXT_GAP,
                             y_pos + swatch_size - 1, text)


def _draw_legend_heading(painter: QPainter, text: str, x: int, top: int, width: int):
    font = _heading_font()
    painter.setFont(font)
    painter.setPen(colors.BG_TERTIARY)
    painter.drawText(x, top + QFontMetrics(font).ascent(), text)
    underline_y = top + _LEGEND_HEADING_HEIGHT - _LEGEND_SECTION_GAP // 2
    painter.setPen(QPen(colors.BG_TERTIARY, HAIRLINE))
    painter.drawLine(x, underline_y, x + width, underline_y)
    painter.setFont(_legend_font())


def _toggle(label: str, *, checked: bool = False) -> QPushButton:
    button = QPushButton(label)
    button.setCheckable(True)
    button.setChecked(checked)
    return button


def _either_or(parent, *buttons: QPushButton) -> QButtonGroup:
    group = QButtonGroup(parent)
    group.setExclusive(True)
    for button in buttons:
        group.addButton(button)
    return group


_DAY = 24 * 60 * 60
_RANGE_LENGTHS = {"1y": 365 * _DAY, "1m": 30 * _DAY, "1w": 7 * _DAY, "1d": _DAY}


class StatsWindow(QDialog):
    def __init__(self, parent=None, now: Callable[[], float] = time.time):
        super().__init__(parent)
        self._now = now
        self.setWindowTitle("Evolver \u2014 Run statistics")
        self.resize(1000, 600)

        layout = QVBoxLayout(self)
        self._layout = layout

        btn_row = QHBoxLayout()
        self._historical_btn = _toggle("Historical", checked=True)
        self._averages_btn = _toggle("Averages")
        self._10m_btn = _toggle("10m", checked=True)
        self._fit_btn = _toggle("Fit")
        self._measure = _either_or(self, self._historical_btn, self._averages_btn)
        self._scale = _either_or(self, self._10m_btn, self._fit_btn)
        self._range_buttons = {label: _toggle(label, checked=label == "1y") for label in _RANGE_LENGTHS}
        self._range = _either_or(self, *self._range_buttons.values())
        for button in (self._historical_btn, self._averages_btn):
            btn_row.addWidget(button)
        btn_row.addSpacing(BUTTON_GROUP_GAP)
        for button in (self._10m_btn, self._fit_btn):
            btn_row.addWidget(button)
        btn_row.addSpacing(BUTTON_GROUP_GAP)
        for button in self._range_buttons.values():
            btn_row.addWidget(button)
        btn_row.addSpacing(BUTTON_GROUP_GAP)
        self._earlier_btn = _arrow("chevron_left", "Back in time")
        self._later_btn = _arrow("chevron_right", "Forward in time")
        self._range_label = QLabel()
        self._range_label.setMinimumWidth(
            self._range_label.fontMetrics().horizontalAdvance(_range_text(0.0, float(_DAY))))
        for widget in (self._earlier_btn, self._later_btn, self._range_label):
            btn_row.addWidget(widget)
        btn_row.addStretch()
        layout.addLayout(btn_row)
        margins = layout.contentsMargins()
        self.setMinimumSize(
            max(800, margins.left() + btn_row.minimumSize().width() + margins.right()),
            max(500, margins.top() + btn_row.sizeHint().height() + layout.spacing()
                + _chart_height_for_its_legend() + margins.bottom()))

        self._chart: StackedAreaChart | None = None
        self._placeholder = QLabel("Reading the run history…")
        self._placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._placeholder, stretch=1)

        self._measure.buttonClicked.connect(self._show_chosen_measure)
        self._scale.buttonClicked.connect(self._show_chosen_scale)
        self._range.buttonClicked.connect(self._show_chosen_range)
        self._earlier_btn.clicked.connect(lambda: self._step_range(-1))
        self._later_btn.clicked.connect(lambda: self._step_range(1))
        self._past_range_end: float | None = None
        self._oldest_run = 0.0

    def show_history(self, history: RunHistory):
        if not history:
            self._placeholder.setText("No run data available.")
            return
        self._chart = StackedAreaChart(history)
        self._oldest_run = float(history.started.min())
        self._chart.setMinimumHeight(_chart_height_for_its_legend())
        self._show_chosen_measure()
        self._show_chosen_scale()
        self._show_chosen_range()
        self._layout.removeWidget(self._placeholder)
        self._placeholder.hide()
        self._placeholder.deleteLater()
        self._layout.addWidget(self._chart, stretch=1)

    def _show_chosen_measure(self):
        if self._chart is not None:
            self._chart.set_mode("averages" if self._averages_btn.isChecked() else "historical")

    def _show_chosen_scale(self):
        if self._chart is not None:
            self._chart.set_fit(self._fit_btn.isChecked())

    def _range_length(self) -> float:
        return _RANGE_LENGTHS[self._range.checkedButton().text()]

    def _step_range(self, direction: int):
        now = self._now()
        end = (self._past_range_end or now) + direction * self._range_length()
        self._past_range_end = end if now - end >= self._range_length() else None
        self._show_chosen_range()

    def _show_chosen_range(self):
        if self._chart is None:
            return
        end = self._past_range_end or self._now()
        start = end - self._range_length()
        self._chart.set_time_range(start, end)
        self._range_label.setText(_range_text(start, end))
        self._earlier_btn.setEnabled(start > self._oldest_run)
        self._later_btn.setEnabled(self._past_range_end is not None)


def _arrow(icon: str, tooltip: str) -> QToolButton:
    button = QToolButton()
    button.setIcon(qt_icon(icon))
    button.setToolTip(tooltip)
    button.setEnabled(False)
    return button


def _range_text(start: float, end: float) -> str:
    first, last = (in_display_zone(datetime.fromtimestamp(moment, UTC)) for moment in (start, end))
    shape = "%m/%d %H:%M" if end - start <= _DAY else "%m/%d/%y" if first.year != last.year else "%m/%d"
    return f"{first.strftime(shape)} \u2013 {last.strftime(shape)}"
