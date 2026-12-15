from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from app_support import haglio_settings
from app_support.json_store import read_json_or_empty

import rename_recorded_geometry
from rename_recorded_geometry import with_its_geometry_renamed
from tests.temp_helpers import LaneLibrary, write_sidecar


@pytest.fixture
def library(tmp_path, monkeypatch):
    monkeypatch.setenv(haglio_settings.SETTINGS_ENV, str(tmp_path / "made-up settings/settings.json"))
    made_up = LaneLibrary(tmp_path / "library")
    with made_up.config(LIBRARY_ROOT=tmp_path / "library", LOCAL_STATE_DIR=tmp_path / "state",
                        PIPELINE_LOCK_FILE=tmp_path / "state/pipeline.lock"):
        yield made_up


class Pcloud:
    def __init__(self):
        self.waited_for = 0

    def wait_until_caught_up(self) -> None:
        self.waited_for += 1


def _recorded(library, *names: str) -> list[Path]:
    records = [library.metadata / f"made up/{name}.json" for name in names]
    for record in records:
        write_sidecar(record, {"title": record.stem, "video": {"orientation": "portrait", "type": "excerpt"}})
    return records


def _run(*argv: str, pcloud=None, apps=()) -> tuple[int, dict]:
    out = io.StringIO()
    code = rename_recorded_geometry.main(list(argv), out=out, pcloud=pcloud or Pcloud(), apps_running=lambda: list(apps))
    return code, json.loads(out.getvalue())


def test_a_record_keeps_everything_else_it_says_and_the_order_it_says_it_in():
    renamed = with_its_geometry_renamed({"title": "t", "video": {"prompt": "p", "orientation": "portrait", "type": "x"}})

    assert json.dumps(renamed) == json.dumps(
        {"title": "t", "video": {"prompt": "p", "geometry": "portrait", "type": "x"}})


def test_a_record_already_saying_geometry_keeps_that_answer_and_loses_the_older_one():
    assert with_its_geometry_renamed({"video": {"geometry": "landscape", "orientation": "portrait"}}) == {
        "video": {"geometry": "landscape"}}


@pytest.mark.parametrize("record", [{}, {"video": None}, {"video": {"geometry": "portrait"}}])
def test_a_record_with_nothing_to_rename_is_left_alone(record):
    assert with_its_geometry_renamed(record) is None


def test_asked_for_nothing_it_counts_the_records_and_changes_none(library):
    [record] = _recorded(library, "one")
    before = record.read_bytes()

    assert _run() == (0, {"records to rename": 1})
    assert record.read_bytes() == before


def test_carried_out_every_record_says_geometry_and_pcloud_catches_up_after_each_batch(library):
    records = _recorded(library, "one", "two", "three")
    pcloud = Pcloud()

    assert _run("--carry-out", "2", pcloud=pcloud) == (0, {"renamed": 3, "records to rename": 0})
    assert pcloud.waited_for == 2
    assert [read_json_or_empty(record)["video"] for record in records] == [
        {"geometry": "portrait", "type": "excerpt"}] * 3


def test_told_to_stop_after_some_batches_it_leaves_the_rest_for_the_next_run(library):
    _recorded(library, "one", "two", "three")

    assert _run("--carry-out", "1", "2") == (0, {"renamed": 2, "records to rename": 1})
    assert _run("--carry-out", "1") == (0, {"renamed": 1, "records to rename": 0})


@pytest.mark.parametrize("sizes", [(), ("0",), ("some",), ("1", "2", "3")])
def test_without_a_batch_size_it_changes_nothing(library, sizes):
    _recorded(library, "one")

    code, said = _run("--carry-out", *sizes)

    assert (code, list(said)) == (1, ["refused"])
    assert _run() == (0, {"records to rename": 1})


def test_an_app_that_uses_the_library_stops_it_before_it_starts(library):
    _recorded(library, "one")

    code, said = _run("--carry-out", "1", apps=["origenerator.exe"])

    assert (code, said["running"]) == (1, ["origenerator.exe"])
    assert _run() == (0, {"records to rename": 1})
