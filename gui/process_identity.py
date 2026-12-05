
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from app_support.win32 import TaskbarApp, dress_window, set_app_user_model_id
from PySide6.QtWidgets import QApplication, QWidget
from shared_ui.app_wide_events import when_a_window_shows
from shared_ui.preview_icon import app_icon, icon_file

import config
from gui import branch_session
from util.preview import shown_as

log = logging.getLogger(__name__)

# The Windows AppUserModelID: a pinned shortcut belongs to this string.
APP_MODEL_ID = "Evolver.TrayApp"
LETTER = config.PROJECT_DIR / "icon.ico"


def identity() -> str:
    return branch_session.model_id(APP_MODEL_ID)


def taskbar_app() -> TaskbarApp:
    return TaskbarApp(name=branch_session.app_name(), icon=icon_file(LETTER, shown_as(), config.LOCAL_STATE_DIR),
                      relaunch=branch_session.relaunch_command())


# Run by pythonw.exe, a Qt app is Python to the Windows shell: its taskbar buttons carry
# Python's icon, and a pin made from one starts bare Python.
def claim(app: QApplication) -> Callable[[], None]:
    claimed = identity()
    try:
        set_app_user_model_id(claimed)
    except OSError:
        log.warning("Could not claim the taskbar identity", exc_info=True)
    app.setWindowIcon(app_icon(LETTER, shown_as()))
    return when_a_window_shows(_DressedAs(claimed, taskbar_app()), app)


@dataclass(frozen=True)
class _DressedAs:
    identity: str
    taskbar_app: TaskbarApp

    def __call__(self, window: QWidget) -> None:
        try:
            dress_window(int(window.winId()), self.identity, self.taskbar_app)
        except OSError:
            log.warning("Could not tell the taskbar what %r is", window.windowTitle(), exc_info=True)
