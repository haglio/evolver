from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, Signal

from util import run_lock


class TurnWatch(QObject):
    changed = Signal(object)

    def __init__(self, lock: Path, mine: int, parent=None):
        super().__init__(parent)
        self._lock = lock
        self._mine = mine
        self._held_by = self.held_by()
        lock.parent.mkdir(parents=True, exist_ok=True)
        self._watcher = QFileSystemWatcher([str(lock.parent)], self)
        self._watcher.directoryChanged.connect(self._look)

    def held_by(self) -> run_lock.Holder | None:
        return run_lock.held_by_another(self._lock, self._mine)

    def _look(self, _folder: str) -> None:
        held_by = self.held_by()
        if held_by != self._held_by:
            self._held_by = held_by
            self.changed.emit(held_by)
