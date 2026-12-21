from __future__ import annotations

import io
import itertools
import json
from pathlib import Path

import pytest
from app_support import processes

import config
import move_library
from util import run_lock


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "LOCAL_STATE_DIR", tmp_path / "evolver's own state")
    monkeypatch.setattr(config, "PIPELINE_LOCK_FILE", tmp_path / "evolver's own state/pipeline.lock")
    return tmp_path


class StandInForPcloud:
    def __init__(self):
        self.waited_for = 0
        self.takes_along: Path | None = None

    def wait_until_caught_up(self) -> None:
        self.waited_for += 1
        if self.takes_along is not None:
            self.takes_along.unlink()


def _said(*argv: str, pcloud: StandInForPcloud | None = None, apps_running=list) -> tuple[int, dict]:
    said = io.StringIO()
    code = move_library.main(list(argv), out=said, pcloud=pcloud or StandInForPcloud(),
                             now=itertools.count(step=7).__next__, apps_running=apps_running)
    return code, json.loads(said.getvalue())


def _files(tmp_path: Path, *names: str) -> list[Path]:
    made = []
    for name in names:
        file = tmp_path / "library/before" / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(name.encode())
        made.append(file)
    return made


def _listed(tmp_path: Path, files: list[Path]) -> str:
    listing = tmp_path / "the moves.json"
    listing.write_text(json.dumps([[str(file), str(_home_of(tmp_path, file))] for file in files]))
    return str(listing)


def _home_of(tmp_path: Path, file: Path) -> Path:
    return tmp_path / "library/after/a new folder" / file.name


def test_carried_out_in_batches_it_waits_for_pcloud_after_each_and_says_how_long_each_took(state):
    files = _files(state, "one.mp4", "two.mp4", "three.mp4")
    pcloud = StandInForPcloud()

    code, said = _said(move_library.CARRY_OUT, _listed(state, files), "2", pcloud=pcloud)

    assert (code, said, pcloud.waited_for) == (0, {"moved": 3, "not proved": {}, "seconds each batch took": [7, 7]}, 2)
    assert [(file.exists(), _home_of(state, file).read_bytes()) for file in files] == [
        (False, b"one.mp4"), (False, b"two.mp4"), (False, b"three.mp4")]


def test_told_how_many_batches_to_stop_after_it_stops_there_and_a_later_run_finishes(state):
    files = _files(state, "one.mp4", "two.mp4")
    listing = _listed(state, files)

    first = _said(move_library.CARRY_OUT, listing, "1", "1")
    second_still_there = files[1].exists()
    second = _said(move_library.CARRY_OUT, listing, "1")

    assert first == (1, {"stopped after": "1 batches", "seconds each batch took": [7]})
    assert second_still_there
    assert second == (0, {"moved": 1, "not proved": {}, "seconds each batch took": [7]})


def test_a_file_pcloud_takes_along_during_a_batch_stops_the_move_at_that_batch(state):
    files = _files(state, "one.mp4", "two.mp4")
    pcloud = StandInForPcloud()
    pcloud.takes_along = _home_of(state, files[0])

    code, said = _said(move_library.CARRY_OUT, _listed(state, files), "1", pcloud=pcloud)

    assert (code, said) == (1, {"stopped after": {"neither where it was nor in its new place": 1},
                                "seconds each batch took": [7]})
    assert files[1].exists()


def test_a_move_whose_new_place_is_taken_is_refused_before_anything_moves(state):
    files = _files(state, "one.mp4", "two.mp4")
    taken = _home_of(state, files[1])
    taken.parent.mkdir(parents=True)
    taken.write_bytes(b"another file")

    code, said = _said(move_library.CARRY_OUT, _listed(state, files), "1")

    assert (code, said) == (1, {"refused": move_library.A_NEW_PLACE_IS_TAKEN, "taken": 1})
    assert (files[0].exists(), taken.read_bytes()) == (True, b"another file")


@pytest.mark.parametrize("sizes", [[], ["many"], ["0"], ["5", "1", "1"]])
def test_asked_to_carry_out_with_a_batch_size_it_cannot_use_it_refuses(state, sizes):
    files = _files(state, "one.mp4")

    said = _said(move_library.CARRY_OUT, _listed(state, files), *sizes)

    assert (said, files[0].exists()) == ((1, {"refused": move_library.NO_BATCH_SIZE}), True)


def test_asked_for_anything_but_a_list_of_moves_to_carry_out_it_refuses(state):
    assert _said("--stage", "100") == (1, {"refused": move_library.HOW_TO_ASK})


def test_asked_to_move_files_while_an_app_that_uses_the_library_runs_it_refuses_and_moves_nothing(state):
    files = _files(state, "one.mp4")

    code, said = _said(move_library.CARRY_OUT, _listed(state, files), "100", apps_running=lambda: ["a made-up app"])

    assert (code, said) == (1, {"refused": move_library.AN_APP_THAT_USES_THE_LIBRARY_IS_RUNNING,
                                "running": ["a made-up app"], "seconds each batch took": []})
    assert files[0].exists()


def test_asked_to_move_files_while_evolvers_pipeline_runs_it_refuses_and_moves_nothing(state):
    files = _files(state, "one.mp4")

    with run_lock.held(config.PIPELINE_LOCK_FILE):
        code, said = _said(move_library.CARRY_OUT, _listed(state, files), "100")

    assert (code, said, files[0].exists()) == (1, {
        "refused": move_library.AN_APP_THAT_USES_THE_LIBRARY_IS_RUNNING, "running": ["Evolver's pipeline"],
        "seconds each batch took": []}, True)


def test_the_apps_it_looks_for_are_his_programs_running_out_of_the_venvs_of_the_apps_that_use_the_library(
        monkeypatch):
    asked_about = []

    def one_of_his_running(venvs):
        asked_about.extend(venv.parent.name for venv in venvs)
        return [processes.Process(pid=1, ppid=0, name="python.exe", exe="a made-up app.exe", cmdline="", started=0.0)]

    monkeypatch.setattr(move_library.production_update, "running_from", one_of_his_running)

    assert (move_library.apps_that_use_the_library_running(), asked_about) == (
        ["a made-up app.exe"], ["fun_time", "origenerator", "genaumacher", "scripture"])
