from __future__ import annotations

import itertools
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import numpy as np
import pytest
from PySide6.QtGui import QFontMetrics, QImage

from evolver import ALL_STAGES, SECTIONS, STAGE_LABELS
from gui.main_window import EvolverMainWindow
from gui.run_history import RunHistory
from gui.run_record import RunRecord
from gui.stats_window import (
    PLOT_LEFT,
    STAGE_COLORS,
    StackedAreaChart,
    StatsWindow,
    _heading_font,
    _legend_font,
    _pick_y_ticks,
    _PixelColumns,
    _range_text,
    _x_axis_labels,
    chart_right_margin,
    legend_bottom,
    legend_lines,
    legend_rows,
    legend_width,
)
from gui.tray import EvolverTray
from tests.color_support import band_fill
from tests.temp_helpers import make_run_record, override_config


def _make_record(
    stage_durations: dict[str, float], started_at: str = "2026-03-30T00:00:00",
) -> RunRecord:
    stages = [
        {"name": name, "status": "completed", "duration_seconds": dur}
        for name, dur in stage_durations.items()
    ]
    return make_run_record(
        id="test",
        started_at=started_at,
        finished_at="2026-03-30T00:00:01",
        duration_seconds=sum(stage_durations.values()),
        trigger="manual",
        stages=stages,
    )


_UNPAINTED = (255, 0, 255)
_WHITE = (255, 255, 255)


# On Qt's offscreen platform repaint() of a widget never shown sends no paint event, so the
# chart is rendered into an image filled with _UNPAINTED, which no paint leaves behind.
def _render(chart, w: int = 800, h: int = 400) -> QImage:
    chart.resize(w, h)
    image = QImage(w, h, QImage.Format.Format_ARGB32)
    image.fill(0xFFFF00FF)
    chart.render(image)
    return image


def _middle_of_the_plot(width: int = 800) -> int:
    return (PLOT_LEFT + width - chart_right_margin()) // 2


def _rgb(image: QImage, x: int, y: int) -> tuple[int, int, int]:
    return image.pixelColor(x, y).getRgb()[:3]


def _ink_count(image: QImage, xs: range, ys: range) -> int:
    return sum(
        1
        for y in ys
        for x in xs
        if _rgb(image, x, y) not in (_WHITE, _UNPAINTED)
    )


# Qt's alpha blend and this file's arithmetic can round a channel one step apart.
_ONE_ROUNDING_STEP_PER_CHANNEL = 1


def _is_band_fill(pixel: tuple[int, int, int], stage_key: str) -> bool:
    expected = band_fill(STAGE_COLORS[stage_key])
    return all(abs(p - e) <= _ONE_ROUNDING_STEP_PER_CHANNEL
               for p, e in zip(pixel, expected, strict=True))


class TestStackedAreaChartSeries:
    @pytest.fixture
    def chart(self):
        return StackedAreaChart(RunHistory.of([
            _make_record({"sort": 2.0, "withdrawn": 1.0}, started_at="2026-03-30T00:00:00"),
            _make_record({"sort": 4.0, "withdrawn": 2.0}, started_at="2026-03-30T00:10:00"),
            _make_record({"sort": 6.0, "withdrawn": 3.0}, started_at="2026-03-30T00:20:00"),
        ]))

    def test_a_stage_is_plotted_at_the_times_it_took_oldest_run_first(self, chart):
        series = chart._compute_series()
        withdrawn_series = series[ALL_STAGES.index("withdrawn")]
        assert withdrawn_series.tolist() == [1.0, 2.0, 3.0]

    def test_every_stage_charts_its_own_durations(self, chart):
        series = chart._compute_series()
        sort_series = series[ALL_STAGES.index("sort")]
        assert sort_series.tolist() == [2.0, 4.0, 6.0]

    def test_a_stage_no_run_mentions_is_flat_at_zero(self, chart):
        series = chart._compute_series()
        metadata_series = series[ALL_STAGES.index("metadata")]
        assert metadata_series.tolist() == [0.0, 0.0, 0.0]

    def test_in_averages_mode_a_stage_is_plotted_as_its_running_mean(self, chart):
        chart.set_mode("averages")
        series = chart._compute_series()
        withdrawn_series = series[ALL_STAGES.index("withdrawn")]
        assert withdrawn_series == pytest.approx([1.0, 1.5, 2.0])

    def test_averages_mode_means_every_stage_not_just_the_first(self, chart):
        chart.set_mode("averages")
        series = chart._compute_series()
        sort_series = series[ALL_STAGES.index("sort")]
        assert sort_series == pytest.approx([2.0, 3.0, 4.0])


class TestStackedAreaChartEdgeCases:
    def test_empty_records(self):
        chart = StackedAreaChart(RunHistory.of([]))
        series = chart._compute_series()
        for s in series:
            assert s.tolist() == []


def _two_runs(stage_durations_old, stage_durations_new) -> RunHistory:
    return RunHistory.of([
        _make_record(stage_durations_old, started_at="2026-03-30T00:00:00"),
        _make_record(stage_durations_new, started_at="2026-03-31T00:00:00"),
    ])


def _every_ten_minutes(**seconds_by_stage: np.ndarray) -> RunHistory:
    runs = len(next(iter(seconds_by_stage.values())))
    durations = np.zeros((len(ALL_STAGES), runs))
    for stage, seconds in seconds_by_stage.items():
        durations[ALL_STAGES.index(stage)] = seconds
    first_start = datetime(2026, 3, 30, tzinfo=UTC).timestamp()
    return RunHistory(started=first_start + 600.0 * np.arange(runs), durations=durations)


_ROWS_AROUND_THE_10_MINUTE_LINE_AT_THE_FIXED_SCALE = range(55, 81)
_A_RUN_OF_GRAY_NO_BAND_CAN_MAKE = 60


def _limit_line_rows(image: QImage) -> list[int]:
    rows = []
    for y in _ROWS_AROUND_THE_10_MINUTE_LINE_AT_THE_FIXED_SCALE:
        grays = sum(
            1
            for x in range(100, 640)
            if (c := _rgb(image, x, y))[0] == c[1] == c[2] and 150 <= c[0] <= 235
        )
        if grays >= _A_RUN_OF_GRAY_NO_BAND_CAN_MAKE:
            rows.append(y)
    return rows


_A_SLIVER_AT_THE_FIXED_SCALE = ({"sort": 50.0}, {"sort": 50.0})
_RAW_300_S_AT_THE_END_BUT_A_MEAN_OF_200 = ({"sort": 100.0}, {"sort": 300.0})


class TestStackedAreaChartPainting:
    def test_a_run_paints_each_stage_as_a_band_of_its_own_color(self):
        lower, upper = sorted(("withdrawn", "sort"), key=ALL_STAGES.index)
        chart = StackedAreaChart(
            _two_runs({lower: 200.0, upper: 200.0}, {lower: 200.0, upper: 200.0})
        )
        image = _render(chart)

        middle = _middle_of_the_plot()
        assert _is_band_fill(_rgb(image, middle, 300), lower)
        assert _is_band_fill(_rgb(image, middle, 230), upper)
        assert _rgb(image, middle, 120) == _WHITE

    def test_a_history_of_one_run_still_gets_its_axes_dated(self):
        image = _render(StackedAreaChart(RunHistory.of([_make_record({"sort": 300.0})])))

        assert _ink_count(image, range(60, 740, 2), range(352, 380)) > 50

    def test_an_empty_chart_says_so_instead_of_going_blank(self):
        image = _render(StackedAreaChart(RunHistory.of([])))
        assert _ink_count(image, range(71, 690, 2), range(21, 350, 2)) > 20

    def test_fit_mode_rescales_the_bands_to_fill_the_chart(self):
        historical = _render(StackedAreaChart(_two_runs(*_A_SLIVER_AT_THE_FIXED_SCALE)))
        fitted_chart = StackedAreaChart(_two_runs(*_A_SLIVER_AT_THE_FIXED_SCALE))
        fitted_chart.set_fit(True)
        fitted = _render(fitted_chart)
        middle = _middle_of_the_plot()
        assert _rgb(historical, middle, 185) == _WHITE
        assert _is_band_fill(_rgb(fitted, middle, 185), "sort")

    def test_averages_mode_charts_the_running_mean_not_the_raw_run(self):
        historical = _render(StackedAreaChart(_two_runs(*_RAW_300_S_AT_THE_END_BUT_A_MEAN_OF_200)))
        averaged_chart = StackedAreaChart(_two_runs(*_RAW_300_S_AT_THE_END_BUT_A_MEAN_OF_200))
        averaged_chart.set_mode("averages")
        averaged = _render(averaged_chart)
        newest_inside_the_font_measured_margin = 800 - chart_right_margin() - 10
        assert _is_band_fill(_rgb(historical, newest_inside_the_font_measured_margin, 230), "sort")
        assert _rgb(averaged, newest_inside_the_font_measured_margin, 230) == _WHITE

    def test_the_10_minute_line_appears_only_when_the_scale_reaches_it(self):
        tall = _render(StackedAreaChart(_two_runs({"sort": 100.0}, {"sort": 300.0})))
        assert _limit_line_rows(tall), "no dotted 10-minute line at the 700 s scale"
        fitted_chart = StackedAreaChart(_two_runs({"sort": 50.0}, {"sort": 50.0}))
        fitted_chart.set_fit(True)
        fitted = _render(fitted_chart)
        assert not _limit_line_rows(fitted)

    def test_the_legend_swatches_every_stage_in_its_chart_color(self):
        image = _render(StackedAreaChart(_two_runs({"sort": 100.0}, {"sort": 300.0})),
                        h=legend_bottom() + 20)
        margin_pixels = {
            _rgb(image, x, y)
            for x in range(800 - chart_right_margin(), 800)
            for y in range(20, image.height())
        }
        for stage_key in ALL_STAGES:
            color = STAGE_COLORS[stage_key]
            assert (color.red(), color.green(), color.blue()) in margin_pixels, (
                f"legend has no swatch for {stage_key!r}"
            )

    def test_the_legend_names_each_stage_rather_than_its_key(self):
        chart = StackedAreaChart(_two_runs({"sort": 100.0}, {"sort": 300.0}))
        text_band = (
            range(800 - chart_right_margin() + 26, 795),
            range(20, 20 + 16 * 13),
        )

        named = _ink_count(_render(chart), *text_band)
        with patch("gui.stats_window.STAGE_LABELS", dict.fromkeys(STAGE_LABELS, "")):
            blank = _ink_count(_render(chart), *text_band)

        assert named > blank + 100

    def test_the_legend_heads_each_sections_stages_with_its_heading(self):
        assert legend_lines() == tuple(
            line for section in SECTIONS
            for line in ((section.heading, None), *((stage.label, stage.key) for stage in section.stages)))

    def test_the_legend_writes_its_headings_larger_than_its_stages(self):
        assert _heading_font().pointSizeF() > _legend_font().pointSizeF()

    def test_the_legend_leaves_more_room_above_a_heading_than_between_two_stages(self):
        tops = [top for top, _text, _key in legend_rows()]
        keys = [key for _top, _text, key in legend_rows()]
        gaps = [later - earlier for earlier, later in itertools.pairwise(tops)]
        above_a_heading = [gap for gap, key in zip(gaps, keys[1:], strict=True) if key is None]
        between_stages = [gap for gap, earlier, later in zip(gaps, keys[:-1], keys[1:], strict=True)
                          if earlier is not None and later is not None]
        assert min(above_a_heading) > max(between_stages)

    def test_the_legend_is_wide_enough_for_the_longest_heading_in_bold(self):
        widest = max(QFontMetrics(_heading_font()).horizontalAdvance(section.heading) for section in SECTIONS)

        assert legend_width() > widest

    def test_the_chart_is_never_shorter_than_its_legend(self):
        window = _window_showing(_make_record({"sort": 1.0}))
        window.resize(800, 1)
        window.layout().activate()

        assert window._chart.height() > legend_bottom()

    def test_the_legend_is_wide_enough_for_the_longest_label(self):
        metrics = QFontMetrics(_legend_font())
        widest = max(metrics.horizontalAdvance(label) for label in STAGE_LABELS.values())

        assert legend_width() >= widest + 22

    def test_the_legend_widens_with_the_font(self):
        wider = _legend_font()
        wider.setPointSize(wider.pointSize() * 2)
        widest = max(QFontMetrics(wider).horizontalAdvance(label) for label in STAGE_LABELS.values())

        with patch("gui.stats_window._legend_font", return_value=wider):
            assert legend_width() >= widest + 22

    def test_the_runs_are_dated_along_the_x_axis(self):
        image = _render(StackedAreaChart(_two_runs({"sort": 100.0}, {"sort": 300.0})))
        assert _ink_count(image, range(60, 740, 2), range(352, 380)) > 50

    def test_one_long_run_among_thousands_still_reaches_its_full_height(self):
        seconds = np.full(2000, 30.0)
        seconds[1000] = 500.0
        chart = StackedAreaChart(_every_ten_minutes(sort=seconds))

        image = _render(chart)

        plot = chart._plot()
        long_run_x = round(plot.left + plot.width * 1000 / 1999)
        four_hundred_seconds_up = round(plot.y_of(400.0))
        assert any(_rgb(image, x, four_hundred_seconds_up) != _WHITE
                   for x in range(long_run_x - 1, long_run_x + 2))
        assert _rgb(image, plot.left + plot.width // 4, four_hundred_seconds_up) == _WHITE


_SECONDS_WINDOWS_WAITS_BEFORE_CALLING_A_WINDOW_NOT_RESPONDING = 5.0

_A_YEAR_OF_RUNS = 365 * 24 * 6


def _seconds_of_work(action) -> float:
    started = time.thread_time()
    action()
    return time.thread_time() - started


class TestAYearOfRuns:
    def test_a_paint_is_timed_by_the_work_it_does_not_by_how_long_a_busy_computer_keeps_it_waiting(self):
        assert _seconds_of_work(lambda: time.sleep(0.5)) < 0.1

    def test_no_paint_of_a_year_of_runs_keeps_windows_waiting_long_enough_to_say_not_responding(
            self):
        rng = np.random.default_rng(7)
        chart = StackedAreaChart(_every_ten_minutes(
            **{stage: rng.exponential(8.0, _A_YEAR_OF_RUNS) for stage in ALL_STAGES}))

        slowest = 0.0
        for mode, fit in (("historical", False), ("averages", False), ("historical", True)):
            chart.set_mode(mode)
            chart.set_fit(fit)
            slowest = max(slowest, _seconds_of_work(lambda: _render(chart, 1000, 560)))

        assert slowest < _SECONDS_WINDOWS_WAITS_BEFORE_CALLING_A_WINDOW_NOT_RESPONDING

    def test_a_slow_run_of_one_step_draws_its_line_in_that_steps_color_not_the_top_steps(
            self):
        lowest_step, top_step = ALL_STAGES[0], ALL_STAGES[-1]
        image = _render(StackedAreaChart(_every_ten_minutes(**{
            lowest_step: np.tile([0.0, 300.0], _A_YEAR_OF_RUNS // 2),
            top_step: np.full(_A_YEAR_OF_RUNS // 2 * 2, 0.002),
        })), 1000, 560)

        def pen_pixels(step: str) -> int:
            pen = STAGE_COLORS[step].getRgb()[:3]
            return sum(1 for y in range(image.height()) for x in range(PLOT_LEFT, 1000 - 200)
                       if _rgb(image, x, y) == pen)

        assert pen_pixels(top_step) < 200
        assert pen_pixels(lowest_step) > 1000

    def test_averages_draws_only_each_steps_average_with_no_vertical_lines(self):
        chart = StackedAreaChart(_every_ten_minutes(**{
            ALL_STAGES[0]: np.tile([0.0, 300.0], _A_YEAR_OF_RUNS // 2)}))
        chart.set_mode("averages")

        with patch("gui.stats_window._draw_vertical_lines") as draw:
            _render(chart, 1000, 560)

        assert all(not call.args[1] for call in draw.call_args_list)

    def test_a_year_of_runs_is_gathered_into_no_more_points_than_the_chart_has_pixels_across(
            self):
        width = 760
        xs = np.linspace(70.0, 70.0 + width, _A_YEAR_OF_RUNS)
        heights = np.ones((len(ALL_STAGES), _A_YEAR_OF_RUNS))

        columns = _PixelColumns.of(xs, heights, pixels_per_unit=1.0)

        assert len(columns.x) <= width + 1


def _window_showing(*records: RunRecord) -> StatsWindow:
    window = StatsWindow()
    window.show_history(RunHistory.of(records))
    return window


class TestStatsWindow:
    def test_window_title(self):
        window = StatsWindow()
        assert "Run statistics" in window.windowTitle()

    def test_the_two_measures_are_historical_and_averages(self):
        window = StatsWindow()
        assert [window._historical_btn.text(), window._averages_btn.text()] == [
            "Historical", "Averages"]

    def test_historical_button_starts_checked(self):
        window = StatsWindow()
        assert window._historical_btn.isChecked()
        assert not window._averages_btn.isChecked()

    def test_toggle_to_averages(self):
        window = _window_showing(_make_record({"sort": 1.0}))
        window._averages_btn.click()
        assert window._averages_btn.isChecked()
        assert not window._historical_btn.isChecked()
        assert window._chart._mode == "averages"

    def test_toggle_back_to_historical(self):
        window = _window_showing(_make_record({"sort": 1.0}))
        window._averages_btn.click()
        window._historical_btn.click()
        assert window._historical_btn.isChecked()
        assert not window._averages_btn.isChecked()
        assert window._chart._mode == "historical"

    def test_10m_button_starts_checked(self):
        window = StatsWindow()
        assert window._10m_btn.isChecked(), (
            "on the fixed scale a band the same height is the same seconds on any chart")
        assert not window._fit_btn.isChecked()

    def test_toggle_to_fit(self):
        window = _window_showing(_make_record({"sort": 1.0}))
        window._fit_btn.click()
        assert window._fit_btn.isChecked()
        assert not window._10m_btn.isChecked()
        assert window._chart._fit

    def test_toggle_back_to_10m(self):
        window = _window_showing(_make_record({"sort": 1.0}))
        window._fit_btn.click()
        window._10m_btn.click()
        assert window._10m_btn.isChecked()
        assert not window._fit_btn.isChecked()
        assert not window._chart._fit

    def test_a_window_opened_before_its_history_is_read_says_it_is_reading_it(self):
        window = StatsWindow()
        assert window._placeholder.text() == "Reading the run history…"

    def test_a_history_with_no_runs_says_there_is_no_run_data(self):
        window = _window_showing()
        assert window._chart is None
        assert window._placeholder.text() == "No run data available."

    def test_a_history_with_runs_puts_the_chart_where_the_notice_was(self):
        window = _window_showing(_make_record({"sort": 1.0}))
        assert window._layout.indexOf(window._chart) == 1
        assert window._layout.indexOf(window._placeholder) == -1
        assert window._placeholder.isHidden()

    def test_what_was_chosen_while_the_history_was_read_is_what_it_is_charted_with(self):
        window = StatsWindow()
        window._averages_btn.click()
        window._fit_btn.click()

        window.show_history(RunHistory.of([_make_record({"sort": 1.0})]))

        assert window._chart._mode == "averages"
        assert window._chart._fit


class TestXAxisLabels:
    _ZONE = ZoneInfo("America/Los_Angeles")

    @pytest.fixture(autouse=True)
    def _shown_in_one_zone(self):
        with override_config(DISPLAY_TIMEZONE=self._ZONE):
            yield

    def _at(self, *moments):
        return [datetime(*moment, tzinfo=self._ZONE).timestamp() for moment in moments]

    def test_spans_the_whole_range_end_to_end(self):
        first, last = self._at((2026, 3, 30), (2026, 4, 4))

        labels = _x_axis_labels(first, last, 3)

        assert labels == ["03/30", "04/01", "04/04"]

    def test_runs_inside_one_day_get_their_clock_time_too(self):
        first, last = self._at((2026, 3, 30, 12, 0), (2026, 3, 30, 13, 0))

        labels = _x_axis_labels(first, last, 3)

        assert labels == ["03/30\n12:00", "03/30\n12:30", "03/30\n13:00"]

    def test_only_the_dates_that_repeat_are_disambiguated(self):
        first, last = self._at((2026, 3, 30, 0, 0), (2026, 3, 31, 0, 0))

        labels = _x_axis_labels(first, last, 3)

        assert labels == ["03/30\n00:00", "03/30\n12:00", "03/31"]

    def test_a_single_moment_still_yields_a_label_per_tick(self):
        (only,) = self._at((2026, 3, 30, 9, 0))

        assert _x_axis_labels(only, only, 4) == ["03/30\n09:00"] * 4

    def test_the_dates_read_in_the_zone_the_run_history_shows(self):
        moment = datetime(2026, 7, 15, 3, 20, tzinfo=UTC).timestamp()

        with override_config(DISPLAY_TIMEZONE=ZoneInfo("Asia/Tokyo")):
            assert _x_axis_labels(moment, moment, 2) == ["07/15\n12:20"] * 2


class TestPickYTicks:
    _NICE_STEPS = (1, 2, 5, 10, 15, 30, 60, 120, 180, 300, 600)

    def _assert_readable(self, ticks, y_max):
        assert 3 <= len(ticks) <= 7, f"{len(ticks)} ticks is not a readable axis"
        assert all(0 < t <= y_max for t in ticks)
        steps = {b - a for a, b in pairwise(ticks)}
        assert len(steps) == 1, f"uneven tick spacing {sorted(steps)}"
        assert steps <= set(self._NICE_STEPS)

    def test_full_scale(self):
        ticks = _pick_y_ticks(700.0)
        assert 600 in ticks
        self._assert_readable(ticks, 700.0)

    def test_small_scale(self):
        self._assert_readable(_pick_y_ticks(10.0), 10.0)

    def test_medium_scale(self):
        self._assert_readable(_pick_y_ticks(45.0), 45.0)


class TestStatsActionExists:
    def test_tray_has_stats_action(self):
        tray = EvolverTray()
        assert tray.stats_action is not None

    def test_window_has_stats_action(self):
        window = EvolverMainWindow()
        assert window.stats_action is not None


class TestTheStageRegistry:
    def test_imports_without_qt_and_holds_plain_rgb(self):
        driver = ("import sys, content_overlay as c; c.LOCAL_CONTENT = c.EXAMPLE_CONTENT; import evolver;"
                  "print([m for m in sys.modules if m.startswith('PySide')]);"
                  "print(all(isinstance(s.color, tuple) and all(isinstance(v, int) for v in s.color)"
                  " for s in evolver.STAGES))")
        env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
        done = subprocess.run([sys.executable, "-c", driver], cwd=Path(__file__).resolve().parents[1],
                              env=env, capture_output=True, text=True, check=False)

        assert done.returncode == 0, done.stderr
        assert done.stdout.split() == ["[]", "True"]


def _moment(text: str) -> float:
    return datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp()


class TestTheChartsTimeRange:
    @pytest.fixture
    def chart(self):
        chart = StackedAreaChart(RunHistory.of([
            _make_record({"sort": 2.0}, started_at="2026-03-30T00:00:00"),
            _make_record({"sort": 4.0}, started_at="2026-03-30T00:10:00"),
            _make_record({"sort": 6.0}, started_at="2026-03-30T00:20:00"),
        ]))
        chart.resize(800, 400)
        return chart

    def test_the_chart_plots_only_the_runs_inside_its_time_range(self, chart):
        chart.set_time_range(_moment("2026-03-30T00:05:00"), _moment("2026-03-30T00:25:00"))
        plot = chart._plot()
        assert plot.started.tolist() == [_moment("2026-03-30T00:10:00"), _moment("2026-03-30T00:20:00")]
        assert plot.series[ALL_STAGES.index("sort")].tolist() == [4.0, 6.0]


_DAY = 24 * 60 * 60


class TestTheWindowsTimeRange:
    _NOW = _moment("2026-12-18T20:00:00")

    def _window(self, *records: RunRecord) -> StatsWindow:
        window = StatsWindow(now=lambda: self._NOW)
        window.show_history(RunHistory.of(records or [_make_record({"sort": 1.0})]))
        return window

    def test_the_ranges_are_1y_1m_1w_and_1d(self):
        window = StatsWindow()
        assert [button.text() for button in window._range.buttons()] == ["1y", "1m", "1w", "1d"]

    def test_the_window_opens_on_the_year_ending_now(self):
        window = self._window()
        assert window._range_buttons["1y"].isChecked()
        assert window._chart._time_range == (self._NOW - 365 * _DAY, self._NOW)

    def test_picking_a_shorter_range_shows_that_much_time_up_to_the_same_end(self):
        window = self._window()
        window._range_buttons["1w"].click()
        assert window._chart._time_range == (self._NOW - 7 * _DAY, self._NOW)

    def test_the_back_arrow_moves_the_range_back_by_its_own_length(self):
        window = self._window(_make_record({"sort": 1.0}, started_at="2026-01-01T00:00:00"))
        window._range_buttons["1w"].click()
        window._earlier_btn.click()
        assert window._chart._time_range == (self._NOW - 14 * _DAY, self._NOW - 7 * _DAY)

    def test_the_forward_arrow_moves_the_range_forward_by_its_own_length(self):
        window = self._window(_make_record({"sort": 1.0}, started_at="2026-01-01T00:00:00"))
        window._range_buttons["1w"].click()
        window._earlier_btn.click()
        window._earlier_btn.click()
        window._later_btn.click()
        assert window._chart._time_range == (self._NOW - 14 * _DAY, self._NOW - 7 * _DAY)

    def test_the_forward_arrow_is_grayed_while_the_range_ends_now(self):
        window = self._window(_make_record({"sort": 1.0}, started_at="2026-01-01T00:00:00"))
        window._range_buttons["1w"].click()
        assert not window._later_btn.isEnabled()
        window._earlier_btn.click()
        assert window._later_btn.isEnabled()

    def test_the_back_arrow_is_grayed_once_the_range_reaches_back_past_the_oldest_run(self):
        window = self._window(_make_record({"sort": 1.0}, started_at="2026-12-05T00:00:00"))
        window._range_buttons["1w"].click()
        assert window._earlier_btn.isEnabled()
        window._earlier_btn.click()
        assert not window._earlier_btn.isEnabled()

    def test_the_arrows_sit_after_the_range_buttons_and_say_which_way_they_go(self):
        window = StatsWindow()
        row = window._layout.itemAt(0).layout()
        widgets = [row.itemAt(i).widget() for i in range(row.count()) if row.itemAt(i).widget()]
        assert widgets.index(window._earlier_btn) == widgets.index(window._range_buttons["1d"]) + 1
        assert widgets.index(window._later_btn) == widgets.index(window._earlier_btn) + 1
        assert window._earlier_btn.toolTip() == "Back in time"
        assert window._later_btn.toolTip() == "Forward in time"

    def test_the_dates_the_range_covers_are_written_beside_the_arrows(self):
        window = self._window()
        window._range_buttons["1w"].click()
        assert window._range_label.text() == _range_text(self._NOW - 7 * _DAY, self._NOW)


class TestRangeText:
    def test_a_range_of_a_day_or_less_gives_the_clock_times(self):
        with patch("gui.stats_window.in_display_zone", side_effect=lambda moment: moment):
            assert _range_text(_moment("2026-12-17T20:00:00"), _moment("2026-12-18T20:00:00")) == (
                "12/17 20:00 \u2013 12/18 20:00")

    def test_a_longer_range_gives_the_dates(self):
        with patch("gui.stats_window.in_display_zone", side_effect=lambda moment: moment):
            assert _range_text(_moment("2026-12-11T20:00:00"), _moment("2026-12-18T20:00:00")) == (
                "12/11 \u2013 12/18")

    def test_a_range_across_new_year_gives_the_years_too(self):
        with patch("gui.stats_window.in_display_zone", side_effect=lambda moment: moment):
            assert _range_text(_moment("2025-12-18T20:00:00"), _moment("2026-12-18T20:00:00")) == (
                "12/18/25 \u2013 12/18/26")


class TestARangeWithNoRuns:
    def test_a_range_no_run_falls_in_says_there_is_no_run_data(self):
        chart = StackedAreaChart(RunHistory.of([_make_record({"sort": 1.0}, started_at="2026-03-30T00:00:00")]))
        chart.set_time_range(_moment("2026-12-11T00:00:00"), _moment("2026-12-18T00:00:00"))
        image = _render(chart)
        assert _ink_count(image, range(71, 690, 2), range(21, 350, 2)) > 20


class TestTheWindowsWidth:
    def test_the_window_is_never_narrower_than_its_row_of_buttons(self):
        window = StatsWindow()
        row = window._layout.itemAt(0).layout()
        margins = window._layout.contentsMargins()
        assert window.minimumWidth() >= margins.left() + row.minimumSize().width() + margins.right()


class TestARangeEndingNow:
    def test_the_forward_arrow_stays_grayed_while_the_range_ends_now_as_the_clock_moves_on(self):
        clock = itertools.count(_moment("2026-12-18T20:00:00"), 60)
        window = StatsWindow(now=lambda: float(next(clock)))
        window.show_history(RunHistory.of([_make_record({"sort": 1.0}, started_at="2026-01-01T00:00:00")]))
        window._range_buttons["1w"].click()
        assert not window._later_btn.isEnabled()

    def test_stepping_forward_back_to_the_latest_range_grays_the_forward_arrow(self):
        clock = itertools.count(_moment("2026-12-18T20:00:00"), 60)
        window = StatsWindow(now=lambda: float(next(clock)))
        window.show_history(RunHistory.of([_make_record({"sort": 1.0}, started_at="2026-01-01T00:00:00")]))
        window._range_buttons["1w"].click()
        window._earlier_btn.click()
        window._later_btn.click()
        assert not window._later_btn.isEnabled()
