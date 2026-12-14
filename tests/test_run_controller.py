from __future__ import annotations

import ast
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QThread

import gui.run_controller
from evolver import StageRecord
from gui.run_record import RunRecord
from tests.gui_support import build_evolver_app
from tests.product_sources import PROJECT_ROOT, gui_modules_imported_by, product_sources


def test_a_new_run_never_talks_to_the_last_runs_popup(request):
    app = build_evolver_app(request)
    app._window.hide()
    assert not app._window.isVisible(), "hidden, the window gets no popup of the new run's own"
    last_runs_popup = MagicMock()
    app._runs._progress_popup = last_runs_popup
    app._runs._on_finished(MagicMock(status="success", duration_seconds=12.0))
    last_runs_popup.reset_mock()

    with patch("gui.run_controller.PipelineWorker"):
        app._runs.start("scheduled")
        app._runs._on_finished(MagicMock(status="success", duration_seconds=12.0))

    assert last_runs_popup.mock_calls == []


def test_a_run_works_below_normal_priority_so_what_he_is_using_comes_first(request):
    app = build_evolver_app(request)

    with patch("gui.run_controller.PipelineWorker") as worker:
        app._runs.start("scheduled")

    worker.return_value.start.assert_called_once_with(QThread.Priority.LowPriority)


def test_it_passes_on_the_run_beginning_and_each_stage_it_finishes(request):
    app = build_evolver_app(request)

    with patch("gui.run_controller.PipelineWorker") as worker:
        app._runs.start("scheduled")

    worker.return_value.run_began.connect.assert_called_once_with(app._runs.run_began)
    worker.return_value.stage_completed.connect.assert_any_call(app._runs.stage_finished)


def test_the_run_going_shows_in_run_history_and_leaves_it_when_the_run_fails(request):
    app = build_evolver_app(request)
    going = RunRecord.going(datetime(2026, 7, 25, 15, 20, 2, tzinfo=UTC), None)

    app._runs.run_began.emit(going)
    app._runs.stage_finished.emit("sort", StageRecord("sort", "completed", 1.0))
    shown_while_going = [app._window._history_list.item(0).text(), [s["name"] for s in going.stages]]
    app._runs._on_error("boom")

    assert shown_while_going[0].endswith("(Running...)")
    assert shown_while_going[1] == ["sort"]
    assert all(not app._window._history_list.item(row).text().endswith("(Running...)")
               for row in range(app._window._history_list.count()))


def test_it_imports_nothing_that_reacts_to_its_runs():
    the_app_and_what_it_wires = {"gui.app", "gui.tray", "gui.scheduler", "gui.main_window"}

    assert gui_modules_imported_by(gui.run_controller) & the_app_and_what_it_wires == set(), (
        "the controller says what happened to a run; the tray, the schedule and the window react in the app")


def _callers_of(called: str) -> set[tuple[str, str]]:
    found = set()
    for relative in product_sources(PROJECT_ROOT):
        tree = ast.parse((PROJECT_ROOT / relative).read_text(encoding="utf-8"))
        for function in ast.walk(tree):
            if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                found |= {(relative, function.name) for node in ast.walk(function)
                          if isinstance(node, ast.Call) and ast.unparse(node.func) == called}
    return found


def test_only_the_runs_upscale_stage_starts_an_encode():
    assert _callers_of("nonai_encode.start") == {
        ("tasks/nonai_upscale.py", "_start_next_queued_video"),
        ("tasks/nonai_request.py", "start_requested"),
    }, "an encode asked for starts on the next run, never from the window that asked"
    assert {path for path, _ in _callers_of("nonai_request.start_requested")} == {"tasks/nonai_upscale.py"}
    assert _callers_of("nonai_encode.launch") == set()
