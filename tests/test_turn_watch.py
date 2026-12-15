from __future__ import annotations

from app_support.threading_utils import wait_until

from gui.turn_watch import TurnWatch
from tests.gui_support import QAPP
from tests.temp_helpers import workspace_temp_dir
from util import run_lock


def test_a_library_move_taking_and_giving_back_the_turn_is_told_each_time():
    with workspace_temp_dir() as root:
        watch = TurnWatch(root / "pipeline.lock", mine=0)
        told = []
        watch.changed.connect(told.append)

        with run_lock.the_pipelines_turn_held_in(root):
            wait_until(lambda: told == [run_lock.A_LIBRARY_MOVE], pump=QAPP.processEvents)
        wait_until(lambda: told == [run_lock.A_LIBRARY_MOVE, None], pump=QAPP.processEvents)
