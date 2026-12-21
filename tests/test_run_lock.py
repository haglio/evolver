from __future__ import annotations

import os
import subprocess
import sys
import threading
import time

import pytest

import config
from tests.temp_helpers import another_process_running, workspace_temp_dir
from util import run_lock


def a_process_that_has_ended() -> int:
    ended = subprocess.Popen([sys.executable, "-c", "pass"],
                             creationflags=subprocess.CREATE_NO_WINDOW)
    ended.wait()
    return ended.pid


class TestTheTurn:
    def test_a_free_turn_is_taken_and_given_back(self):
        with workspace_temp_dir() as root:
            lock = root / "state" / "pipeline.lock"

            with run_lock.held(lock):
                assert lock.read_text(encoding="utf-8") == str(os.getpid())

            assert not lock.exists()

    def test_a_second_run_is_refused_the_held_turn(self):
        with workspace_temp_dir() as root, another_process_running() as the_trays:
            lock = root / "pipeline.lock"
            lock.write_text(str(the_trays), encoding="utf-8")

            with pytest.raises(run_lock.Busy), run_lock.held(lock):
                pytest.fail("a command-line run went ahead beside the tray's: two sorts of one inbox at once")

            assert lock.read_text(encoding="utf-8") == str(the_trays)

    def test_a_turn_this_process_left_behind_is_taken_back(self):
        with workspace_temp_dir() as root:
            lock = root / "pipeline.lock"
            lock.write_text(str(os.getpid()), encoding="utf-8")

            with run_lock.held(lock):
                assert lock.read_text(encoding="utf-8") == str(os.getpid())

            assert not lock.exists()

    def test_a_run_in_this_process_is_refused_the_turn_another_run_here_holds(self):
        with workspace_temp_dir() as root:
            lock = root / "pipeline.lock"

            with run_lock.held(lock), pytest.raises(run_lock.Busy), run_lock.held(lock):
                pytest.fail("two runs of one Evolver went ahead at once")

    def test_the_turn_is_given_back_though_the_tray_was_reading_it_at_that_moment(self):
        with workspace_temp_dir() as root:
            lock = root / "pipeline.lock"

            with run_lock.held(lock):
                reading = lock.open(encoding="utf-8")
                threading.Timer(0.3, reading.close).start()

            assert not lock.exists()

    def test_a_run_whose_turn_could_not_be_given_back_still_ends_well_and_the_next_run_goes_ahead(self, monkeypatch):
        monkeypatch.setattr(run_lock, "GIVING_BACK_SECONDS", 0.2)
        with workspace_temp_dir() as root:
            lock = root / "pipeline.lock"

            with run_lock.held(lock):
                reading = lock.open(encoding="utf-8")
            reading.close()

            with run_lock.held(lock):
                assert lock.read_text(encoding="utf-8") == str(os.getpid())

    def test_a_turn_left_by_a_process_that_has_ended_is_taken_over(self):
        with workspace_temp_dir() as root:
            lock = root / "pipeline.lock"
            lock.write_text(str(a_process_that_has_ended()), encoding="utf-8")

            with run_lock.held(lock):
                assert lock.read_text(encoding="utf-8") == str(os.getpid())

    def test_a_turn_older_than_any_run_is_taken_over_whoever_holds_its_number(self):
        with workspace_temp_dir() as root:
            lock = root / "pipeline.lock"
            lock.write_text(str(os.getpid()), encoding="utf-8")
            long_ago = time.time() - run_lock.LONGEST_RUN_SECONDS - 60
            os.utime(lock, (long_ago, long_ago))

            with run_lock.held(lock):
                assert lock.exists()

    def test_a_turn_outlasts_the_trays_watchdog_fivefold(self):
        assert run_lock.LONGEST_RUN_SECONDS >= 5 * config.PIPELINE_WALL_TIMEOUT_SECONDS, "a turn this old was left by a run that died"

    def test_an_unreadable_turn_is_taken_over(self):
        with workspace_temp_dir() as root:
            lock = root / "pipeline.lock"
            lock.write_text("", encoding="utf-8")

            with run_lock.held(lock):
                assert lock.read_text(encoding="utf-8") == str(os.getpid())


class TestWhoHoldsTheTurn:
    def test_a_library_move_holding_the_turn_says_so_to_everyone_else(self):
        with workspace_temp_dir() as root:
            with run_lock.the_pipelines_turn_held_in(root):
                assert run_lock.held_by_another(root / "pipeline.lock", mine=0) == run_lock.A_LIBRARY_MOVE

    def test_a_turn_held_by_the_asker_is_not_held_by_another(self):
        with workspace_temp_dir() as root:
            with run_lock.the_pipelines_turn_held_in(root):
                assert run_lock.held_by_another(root / "pipeline.lock", mine=os.getpid()) is None

    def test_a_free_turn_is_held_by_nobody(self):
        with workspace_temp_dir() as root:
            assert run_lock.held_by_another(root / "pipeline.lock", mine=0) is None

    def test_a_turn_held_with_no_word_on_who_is_another_evolver(self):
        with workspace_temp_dir() as root:
            with run_lock.held(root / "pipeline.lock"):
                assert run_lock.held_by_another(root / "pipeline.lock", mine=0) == run_lock.ANOTHER_EVOLVER

    def test_a_word_left_by_an_earlier_holder_does_not_name_the_next(self):
        with workspace_temp_dir() as root:
            lock = root / "pipeline.lock"
            run_lock.holder_note(lock).write_text(f"{a_process_that_has_ended()} {run_lock.A_LIBRARY_MOVE.key}",
                                                  encoding="utf-8")
            with run_lock.held(lock):
                assert run_lock.held_by_another(lock, mine=0) == run_lock.ANOTHER_EVOLVER

    def test_a_refused_run_names_the_library_move_that_holds_the_turn(self):
        with workspace_temp_dir() as root:
            with run_lock.the_pipelines_turn_held_in(root), \
                    pytest.raises(run_lock.Busy, match="a library move"), run_lock.held(root / "pipeline.lock"):
                pytest.fail("ran beside a library move")
