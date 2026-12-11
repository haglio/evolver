from __future__ import annotations

import logging
from collections.abc import Callable

from app_support import live_session
from app_support.bell import ListeningBell
from PySide6.QtCore import QObject, QTimer, Signal

import config
import evolver

log = logging.getLogger(__name__)


class _SessionNews(QObject):
    began = Signal()


class PresenceThrottle:
    def __init__(self, is_enabled: Callable[[], bool],
                 interval_seconds: float | None = None, *,
                 when_one_begins: Callable[[Callable[[], None]], ListeningBell] = live_session.when_one_begins):
        self._is_enabled = is_enabled
        interval = (config.NONAI_PRESENCE_POLL_SECONDS if interval_seconds is None
                    else interval_seconds)
        self._timer = QTimer()
        self._timer.setInterval(int(interval * 1000))
        self._timer.timeout.connect(self.poll)
        self._when_one_begins = when_one_begins
        self._news = _SessionNews()
        self._news.began.connect(self.poll)
        self._listening: ListeningBell | None = None

    @property
    def is_running(self) -> bool:
        return self._timer.isActive()

    def start(self) -> None:
        self._timer.start()
        if self._listening is None:
            self._listening = self._when_one_begins(self._news.began.emit)

    def stop(self) -> None:
        self._timer.stop()
        if self._listening is not None:
            self._listening.close()
            self._listening = None

    def poll(self) -> None:
        if not self._is_enabled():
            return
        evolver.throttle_nonai_to_presence()
