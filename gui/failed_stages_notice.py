from __future__ import annotations

from collections.abc import Callable

from evolver import stage_label
from gui.run_record import RunRecord, format_run_start
from util.alert import forget_errors, show_error

TITLE = "Evolver - Stage error"


class FailedStagesNotice:
    def __init__(self, *, show: Callable[..., object] | None = None) -> None:
        self._show = show
        self._showing = False
        self._failed_last_run: set[str] = set()

    def after_run(self, record: RunRecord) -> None:
        failed = [stage_label(name) for name in self._failed_for_him_to_see(record)]
        forget_errors(TITLE, except_for=failed + _labels_of(_skipped(record)))
        if not failed or self._showing:
            return
        self._showing = True
        try:
            (self._show or show_error)(TITLE, _message(failed, record), same_errors=failed)
        finally:
            self._showing = False


    def _failed_for_him_to_see(self, record: RunRecord) -> list[str]:
        failed_stages = [stage for stage in record.stages if stage.get("status") == "error"]
        failed_last_run = self._failed_last_run
        self._failed_last_run = {stage.get("name", "") for stage in failed_stages}
        return [stage.get("name", "") for stage in failed_stages
                if not stage.get("ran_out_of_time") or stage.get("name", "") in failed_last_run]


def _skipped(record: RunRecord) -> list[str]:
    return [stage.get("name", "") for stage in record.stages if stage.get("status") == "skipped"]


def _labels_of(names: list[str]) -> list[str]:
    return [stage_label(name) for name in names]


def _message(failed: list[str], record: RunRecord) -> str:
    named = ", ".join(failed)
    stages = "stage" if len(failed) == 1 else "stages"
    return (f"The {named} {stages} failed in the run that started "
            f"{format_run_start(record.started_at)}.\n\n"
            "Click that run's title in Run history to read its log.")
