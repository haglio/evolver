from __future__ import annotations

from contextlib import ExitStack
from fractions import Fraction
from pathlib import Path

import pytest
from app_support import testing

from util.ffprobe import frame_rate, geometry_of, has_sound, video_dimensions, videoai_tag

GEOMETRY = "stream=width,height:stream_tags=rotate"


@pytest.fixture
def answering():
    with ExitStack() as stack:
        yield lambda answers: stack.enter_context(testing.ffprobe_answering(answers))


def _first_command(ffprobe) -> list[str]:
    return ffprobe.call_args_list[0].args[0]


def test_the_first_video_streams_rate_is_read_exactly(answering):
    ffprobe = answering({"stream=r_frame_rate": "30000/1001"})

    assert frame_rate(Path("x.mp4")) == Fraction(30000, 1001)
    assert "-select_streams" in _first_command(ffprobe)


@pytest.mark.parametrize("said", ["", "N/A", "0/0"])
def test_a_rate_ffprobe_cannot_read_is_unknown(answering, said):
    answering({"stream=r_frame_rate": said})

    assert frame_rate(Path("x.mp4")) is None


def test_the_topaz_tag_names_the_models_used(answering):
    answering({"format_tags=videoai": "Enhanced using iris-2"})

    assert videoai_tag(Path("x.mp4")) == "Enhanced using iris-2"


def test_the_topaz_tag_is_read_as_written_though_it_holds_a_comma(answering):
    ffprobe = answering({"format_tags=videoai": "Processed using a, keeping b"})

    assert videoai_tag(Path("x.mp4")) == "Processed using a, keeping b"
    command = ffprobe.call_args_list[0].args[0]
    assert command[command.index("-of") + 1] == "default=noprint_wrappers=1:nokey=1"


def test_an_untagged_video_reads_as_empty(answering):
    answering({})

    assert videoai_tag(Path("x.mp4")) == ""


@pytest.mark.parametrize(("said", "expected"), [
    ("1920,1080", "landscape"),
    ("1080,1920", "portrait"),
    ("1920,1080,90", "portrait"),
    ("1080,1080", "landscape"),
    (",1080", "unknown"),
])
def test_a_videos_geometry_is_what_the_viewer_sees(answering, said, expected):
    answering({GEOMETRY: said})

    assert geometry_of(Path("x.mp4")) == expected


def test_a_rotated_video_is_measured_as_stored(answering):
    answering({GEOMETRY: "1920,1080,90"})

    assert video_dimensions(Path("x.mp4")) == (1920, 1080), (
        "a caller that needs what the viewer sees applies the rotate tag itself")


@pytest.mark.parametrize("said", [",1080", "N/A,1080"])
def test_no_dimensions_when_one_is_missing_or_not_a_number(answering, said):
    answering({GEOMETRY: said})

    assert video_dimensions(Path("x.mp4")) is None


def test_a_file_with_an_audio_stream_has_sound(answering):
    ffprobe = answering({"stream=codec_type": "audio"})

    assert has_sound(Path("x.mp4"))
    assert _first_command(ffprobe)[_first_command(ffprobe).index("-select_streams") + 1] == "a"


def test_a_file_with_no_audio_stream_has_none(answering):
    answering({})

    assert not has_sound(Path("x.mp4"))


def test_a_missing_ffprobe_is_no_answer_not_a_crash():
    with testing.ffprobe_missing():
        assert video_dimensions(Path("x.mp4")) is None, "Evolver runs windowless, with no console to show a crash in"
        assert geometry_of(Path("x.mp4")) == "unknown"
        assert videoai_tag(Path("x.mp4")) == ""
        assert not has_sound(Path("x.mp4"))
