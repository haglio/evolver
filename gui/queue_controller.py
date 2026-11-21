from __future__ import annotations

from functools import partial

from PySide6.QtCore import QObject, Signal

import evolver
from gui.background import BackgroundQueue
from gui.one_window import OneWindow
from gui.queue_window import UpscaleQueueWindow


class QueueController(QObject):
    run_wanted = Signal(str)
    presence_poll_wanted = Signal()

    def __init__(self, parent_window, background: BackgroundQueue, parent=None):
        super().__init__(parent)
        self._parent_window = parent_window
        self._background = background
        self._window = OneWindow()
        self._shown = None
        self._nonai_enabled = True

    @property
    def is_on_screen(self) -> bool:
        return self._window.is_on_screen

    def set_nonai_enabled(self, enabled: bool) -> None:
        self._nonai_enabled = enabled
        if self._window.current is not None:
            self._window.current.set_nonai_enabled(enabled)

    def show(self) -> None:
        if self._window.show(self._wired_window) is not None:
            self.refresh()

    def refresh(self) -> None:
        if self._window.current is not None:
            self._background.run(evolver.upscale_queue, then=self._draw)

    def _wired_window(self) -> UpscaleQueueWindow:
        window = UpscaleQueueWindow(self._parent_window)
        window.set_nonai_enabled(self._nonai_enabled)
        window.arranged.connect(self._arrange)
        window.placed_first.connect(self._put_first)
        window.now_requested.connect(self._ask_for_now)
        window.now_withdrawn.connect(self._withdraw)
        window.refresh_wanted.connect(self._ask_again)
        return window

    def _ask_again(self) -> None:
        if self._shown is None:
            self.refresh()
        elif self._window.current is not None:
            self._background.run(partial(evolver.upscale_queue_again, self._shown), then=self._draw)

    def _draw(self, queue) -> None:
        self._shown = queue
        if self._window.current is not None:
            self._window.current.show_queue(queue)

    def _arrange(self, videos: list) -> None:
        self._background.run(partial(evolver.arrange_upscale_queue, videos),
                             then=lambda _: self.refresh())

    def _put_first(self, video: str) -> None:
        self._background.run(partial(evolver.upscale_next, video), then=lambda _: self.refresh())

    def _ask_for_now(self, video: str) -> None:
        self._background.run(partial(evolver.upscale_now, video),
                             then=self._bring_the_run_forward)

    def _bring_the_run_forward(self, _) -> None:
        self.refresh()
        self.run_wanted.emit("manual")

    def _withdraw(self) -> None:
        self._background.run(evolver.withdraw_upscale_now, then=self._park_if_present)

    def _park_if_present(self, _) -> None:
        self.presence_poll_wanted.emit()
        self.refresh()
