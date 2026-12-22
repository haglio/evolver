from __future__ import annotations

import json
import subprocess
import sys
from unittest.mock import MagicMock, patch

from app_support.testing import stood_down, stood_down_asking

import config
from gui import peer_watch
from tests.gui_support import build_evolver_app


class _Board:
    def __init__(self, said: bytes = b"") -> None:
        self._said = said

    def read(self) -> bytes:
        return self._said


class TestIsTheBrokerUp:
    def test_a_held_tray_mutex_is_a_running_broker(self):
        assert peer_watch.broker_tray_is_up(is_held=lambda name: True, board=_Board()) is True

    def test_a_free_tray_mutex_is_a_broker_that_is_gone(self):
        assert peer_watch.broker_tray_is_up(is_held=lambda name: False, board=_Board()) is False

    def test_a_tray_mutex_windows_still_holds_for_a_tray_that_has_ended_is_a_broker_that_is_gone(self):
        ended = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"],
                               capture_output=True, text=True, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        written_by_the_ended_tray = _Board(json.dumps({"pid": int(ended.stdout), "started": 1}).encode())

        assert peer_watch.broker_tray_is_up(is_held=lambda name: True, board=written_by_the_ended_tray) is False, (
            "Evolver would never start the broker again while Windows held an ended tray's name")

    def test_it_asks_after_the_tray_rather_than_the_broker_process(self):
        asked: list[str] = []

        peer_watch.broker_tray_is_up(is_held=lambda name: asked.append(name) or True, board=_Board())

        assert asked == ["Global\\OSR2Broker.Tray"], "the tray may have paused the broker on purpose"


def _launched(tmp_path):
    launcher = tmp_path / "launch_broker_tray.vbs"
    launcher.write_text("' launcher", encoding="utf-8")
    popen = MagicMock()
    with patch("gui.peer_watch.crash_log.write_info"):
        peer_watch.launch_broker_tray(launcher=launcher, popen=popen)
    return popen


class TestStartingTheBroker:
    def test_it_runs_the_launcher_through_the_script_host(self, tmp_path):
        popen = _launched(tmp_path)

        argv = popen.call_args[0][0]
        assert argv == ["wscript.exe", str(tmp_path / "launch_broker_tray.vbs")]

    def test_it_runs_the_launcher_from_the_brokers_own_directory(self, tmp_path):
        popen = _launched(tmp_path)

        assert popen.call_args.kwargs["cwd"] == str(tmp_path)

    def test_it_never_flashes_a_console_over_whatever_is_on_screen(self, tmp_path):
        popen = _launched(tmp_path)

        assert popen.call_args.kwargs["creationflags"] & subprocess.CREATE_NO_WINDOW

    def test_the_broker_runs_on_its_own_installs_rather_than_evolvers_python_path(
            self, tmp_path, monkeypatch):
        monkeypatch.setenv("PYTHONPATH", str(tmp_path / "an older app_support"))
        popen = _launched(tmp_path)

        assert "PYTHONPATH" not in popen.call_args.kwargs["env"]

    def test_a_checkout_with_no_broker_beside_it_starts_nothing(self, tmp_path):
        popen = MagicMock()

        peer_watch.launch_broker_tray(launcher=tmp_path / "absent.vbs", popen=popen)

        popen.assert_not_called()

    def test_a_launch_is_written_where_the_tray_log_always_works(self, tmp_path):
        launcher = tmp_path / "launch_broker_tray.vbs"
        launcher.write_text("' launcher", encoding="utf-8")

        with patch("gui.peer_watch.crash_log.write_info") as write_info:
            peer_watch.launch_broker_tray(launcher=launcher, popen=MagicMock())

        write_info.assert_called_once()
        assert "broker" in write_info.call_args[0][0].lower()

    def test_the_default_launcher_is_the_brokers_own(self):
        assert config.BROKER_TRAY_LAUNCHER.name == "launch_broker_tray.vbs"
        assert config.BROKER_TRAY_LAUNCHER.parent.name == "broker"


class TestEvolversHalfOfTheWatch:
    def test_a_broker_that_is_up_is_left_alone(self):
        with patch("gui.peer_watch.broker_tray_is_up", return_value=True), \
             patch("gui.peer_watch.launch_broker_tray") as launch:
            peer_watch.watch_the_broker().start_it_if_it_is_gone()

        launch.assert_not_called()

    def test_a_broker_that_is_gone_is_started(self):
        with patch("gui.peer_watch.broker_tray_is_up", return_value=False), \
             patch("gui.peer_watch.launch_broker_tray") as launch, \
             stood_down(False):
            peer_watch.watch_the_broker().start_it_if_it_is_gone()

        assert launch.call_count == 1, "with the broker's scheduled task switched off, Evolver is its only reviver"

    def test_a_broker_the_user_closed_is_left_closed(self):
        with patch("gui.peer_watch.broker_tray_is_up", return_value=False), \
             patch("gui.peer_watch.launch_broker_tray") as launch, \
             stood_down(True):
            peer_watch.watch_the_broker().start_it_if_it_is_gone()

        launch.assert_not_called()

    def test_the_watch_asks_after_the_key_the_broker_stands_itself_down_under(self):
        asked: list[str] = []

        with patch("gui.peer_watch.broker_tray_is_up", return_value=False), \
             patch("gui.peer_watch.launch_broker_tray"), \
             stood_down_asking(side_effect=lambda key, **kw: asked.append(key) or False):
            peer_watch.watch_the_broker().start_it_if_it_is_gone()

        assert asked == ["broker"]

    def test_evolver_stands_itself_down_under_the_key_the_broker_spells_evolver(self):
        assert peer_watch.EVOLVER_KEY == "evolver"


class TestTheAppKeepsTheWatch:
    def test_the_app_checks_on_the_broker_as_it_starts(self, request):
        app = build_evolver_app(request)

        with patch.object(app._peer, "start") as watched, \
             patch("gui.app.process_identity.claim"):
            app.start()

        watched.assert_called_once_with()

    def test_starting_takes_evolver_off_any_earlier_stand_down(self, request):
        app = build_evolver_app(request)

        with patch("gui.app.peer_watch.clear_evolver_stand_down") as clear, \
             patch.object(app._peer, "start"), patch("gui.app.process_identity.claim"):
            app.start()

        clear.assert_called_once()

    def test_quitting_from_the_tray_stands_evolver_down(self, request):
        app = build_evolver_app(request)

        with patch("gui.peer_watch.stand_evolver_down") as stand_down, \
             patch.object(app._app, "quit"):
            app._tray.quit_action.trigger()

        stand_down.assert_called_once()

    def test_windows_ending_the_session_leaves_no_stand_down(self, request):
        app = build_evolver_app(request)

        with patch("gui.app.peer_watch.stand_evolver_down") as stand_down, \
             patch.object(app, "_shutdown"), patch("gui.app.crash_log.write_info"):
            app._on_session_end(MagicMock())

        stand_down.assert_not_called()

    def test_restarting_does_not(self, request):
        app = build_evolver_app(request)

        with patch("gui.app.peer_watch.stand_evolver_down") as stand_down, \
             patch("gui.app.production_update.start_again_after"), patch.object(app, "_shutdown"):
            app._restart()

        stand_down.assert_not_called()

    def test_shutting_down_ends_the_watch(self, request):
        app = build_evolver_app(request)

        with patch.object(app._peer, "close") as ended, patch.object(app._app, "quit"):
            app._shutdown()

        ended.assert_called_once_with()
