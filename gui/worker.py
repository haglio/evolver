
from __future__ import annotations

import logging
from datetime import datetime

from PySide6.QtCore import QThread, Signal

import config
import evolver
from evolver import StageRecord
from gui.run_record import RunRecord, save_run
from util.run_lock import Busy

log = logging.getLogger(__name__)


class PipelineWorker(QThread):
    # Qt queues a signal emitted on this thread to slots of objects living on the window's thread.
    run_began = Signal(object)
    stage_started = Signal(str)
    stage_completed = Signal(str, object)
    stage_progress = Signal(str, int, int)
    pipeline_finished = Signal(object)
    pipeline_error = Signal(str)

    def __init__(self, trigger: str = "scheduled", nonai_enabled: bool = False, parent=None):
        super().__init__(parent)
        self._trigger = trigger
        self._nonai_enabled = nonai_enabled

    def run(self):
        try:
            evolver.setup_logging()
            evolver.check_dependencies()
            result = evolver.run_pipeline(
                on_stage_start=self._on_stage_start,
                on_stage_complete=self._on_stage_complete,
                on_stage_progress=self._on_stage_progress,
                nonai_enabled=self._nonai_enabled,
                should_stop=self.isInterruptionRequested,
                on_run_start=self._on_run_start,
            )
            record = RunRecord.from_pipeline_result(result, trigger=self._trigger)
            try:
                save_run(record, config.RUNS_DIR)
            except Exception:
                log.exception("Failed to save run record")
            self.pipeline_finished.emit(record)
        except Busy as busy:
            log.info("Pipeline run not started: %s", busy)
            self.pipeline_error.emit(str(busy))
        except Exception as exc:
            log.exception("Pipeline run failed")
            self.pipeline_error.emit(str(exc))

    def _on_run_start(self, started: datetime, log_start: int | None):
        self.run_began.emit(RunRecord.going(started, log_start, trigger=self._trigger))

    def _on_stage_start(self, name: str):
        self.stage_started.emit(name)

    def _on_stage_complete(self, stage: StageRecord):
        self.stage_completed.emit(stage.name, stage)

    def _on_stage_progress(self, name: str, current: int, total: int):
        self.stage_progress.emit(name, current, total)
