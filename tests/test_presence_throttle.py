from __future__ import annotations

from unittest.mock import patch

from app_support.threading_utils import wait_until

from gui.presence_throttle import PresenceThrottle
from tests.gui_support import QAPP


class _SessionBell:
    def __init__(self):
        self.heard_by = None
        self.closed = False

    def when_one_begins(self, then):
        self.heard_by = then
        return self

    def close(self):
        self.closed = True


def test_a_session_beginning_parks_the_encode_at_once_without_waiting_for_the_next_look():
    bell = _SessionBell()
    throttle = PresenceThrottle(lambda: True, when_one_begins=bell.when_one_begins)
    throttle.start()
    try:
        with patch("evolver.throttle_nonai_to_presence") as parked:
            bell.heard_by()

            wait_until(lambda: parked.called, pump=QAPP.processEvents)
    finally:
        throttle.stop()


def test_a_stopped_throttle_stops_listening_for_a_session():
    bell = _SessionBell()
    throttle = PresenceThrottle(lambda: True, when_one_begins=bell.when_one_begins)
    throttle.start()

    throttle.stop()

    assert bell.closed
