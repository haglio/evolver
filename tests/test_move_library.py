from __future__ import annotations

import io
import json

import pytest
from app_support import video_kind

import move_library
from tests.temp_helpers import LaneLibrary, make_video, write_sidecar
from util import library_reorganization


@pytest.fixture
def library(tmp_path):
    made_up = LaneLibrary(tmp_path / "library")
    with made_up.config(LIBRARY_ROOT=tmp_path / "library", LOCAL_STATE_DIR=tmp_path / "evolver's own state"):
        yield made_up


def _said(*argv: str) -> tuple[int, dict]:
    said = io.StringIO()
    code = move_library.main(list(argv), out=said)
    return code, json.loads(said.getvalue())


def _a_full_video(library: LaneLibrary):
    video = make_video(library.non_ai / "a source/video one.mp4")
    write_sidecar(library.metadata / "2D/non_AI/a source/video one.json",
                  {"video": {"type": video_kind.FULL_LENGTH, "orientation": "landscape"}})
    return video


def test_asked_for_nothing_it_tells_the_plan_in_counts_and_touches_no_file(library, tmp_path):
    video = _a_full_video(library)
    stray = make_video(library.search_root / "a folder nothing plans/odd.txt")
    there_before = sorted(tmp_path.rglob("*"))

    code, said = _said()

    assert (code, said) == (0, {"to move": {"originals non_AI videos": 1, "records": 1},
                                "left where it is": {"nothing plans a home for it": 1},
                                "wanting one home": {}})
    assert sorted(tmp_path.rglob("*")) == there_before
    assert (video.exists(), stray.exists()) == (True, True)


def test_asked_to_carry_out_it_moves_the_library_and_says_that_nothing_is_unproved(library, tmp_path):
    video = _a_full_video(library)

    code, said = _said(move_library.CARRY_OUT)

    assert (code, said) == (0, {"not proved": {}})
    assert not video.exists()
    assert (tmp_path / "library/items/originals/videos/2D/landscape/non_AI/full/a source/video one.mp4").is_file()
    assert (tmp_path / "evolver's own state/library_move_plan.json").is_file()


def test_asked_to_carry_out_while_anything_would_be_left_it_moves_nothing_and_says_what_is_left(library):
    video = _a_full_video(library)
    make_video(library.search_root / "a folder nothing plans/odd.txt")

    code, said = _said(move_library.CARRY_OUT)

    assert (code, said) == (1, {"left where it is": {"nothing plans a home for it": 1}})
    assert video.exists()


def test_carrying_out_makes_every_folder_of_the_layout_for_what_it_filed_even_the_empty_ones(library, tmp_path):
    _a_full_video(library)

    _said(move_library.CARRY_OUT)

    assert (tmp_path / "library/items/enhanced/videos/2D/portrait/non_AI/full/a source").is_dir()
    assert (tmp_path / "library/funscripts/trash/videos/VR").is_dir()


def test_asked_to_prove_it_checks_the_kept_plan_again_and_moves_nothing(library, tmp_path):
    _a_full_video(library)
    _said(move_library.CARRY_OUT)
    taken_along = tmp_path / "library/items/originals/videos/2D/landscape/non_AI/full/a source/video one.mp4"
    taken_along.unlink()
    there_before = sorted(tmp_path.rglob("*"))

    code, said = _said(move_library.PROVE)

    assert (code, said) == (1, {"not proved": {library_reorganization.NOT_IN_ITS_HOME: 1}})
    assert sorted(tmp_path.rglob("*")) == there_before
