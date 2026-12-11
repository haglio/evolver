from __future__ import annotations

import json
from pathlib import Path

import pytest
from app_support import library_layout

from tasks import nonai_queue, nonai_upscale
from tests.temp_helpers import (
    make_video,
    nonai_library_overrides,
    override_config,
    probes,
    write_sidecar,
)
from util import nonai_library

FULL = "videos/2D/landscape/non_AI/full/other"


@pytest.fixture
def library(tmp_path):
    overrides = nonai_library_overrides(tmp_path, FILING=library_layout.Filing(tmp_path, reorganized=True),
                                        VIDEO_LIBRARY_DIR=tmp_path / "items", VIDEO_SEARCH_ROOT=tmp_path,
                                        METADATA_DIR=tmp_path / "metadata")
    with override_config(**overrides):
        yield tmp_path


def _queued(library: Path) -> list[Path]:
    return [queued.path for queued in nonai_queue.collect_queued_videos(
        skip_list=library / "skip.txt", pin_list=library / "next.txt", watch_stats_file=library / "watch_stats.json")]


def test_every_flat_non_ai_original_with_no_enhanced_version_waits_to_be_enhanced(library):
    waiting = make_video(library / "items/originals" / FULL / "video one.mp4")
    make_video(library / "items/originals" / FULL / "video two.mp4")
    make_video(library / "items/enhanced" / FULL / "video two_apo8_iris2.mp4")
    make_video(library / "items/originals" / FULL / "video three.mp4")
    make_video(library / "items/trash" / FULL / "video three_apo8_iris2.mp4")
    make_video(library / "items/originals/videos/VR/equirect_360/non_AI/full/other/video four.mp4")
    make_video(library / "items/originals/videos/2D/landscape/AI/external_site/a_site/video five.mp4")
    make_video(library / "items/inbox/videos/2D/unspecified_geometry/non_AI/full/other/video six.mp4")

    assert _queued(library) == [waiting]


def _run() -> nonai_upscale.NonAiUpscaleResult:
    return nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))


def _enhanced_once_its_encode_ends(library: Path) -> Path:
    stack, _mocks = probes()
    with stack:
        started = _run()
    assert started.started == f"originals/{FULL}/video one.mp4"
    enhanced = library / "items/enhanced" / FULL / "video one_apo8_iris2.mp4"
    job = json.loads((library / "job.json").read_text(encoding="utf-8"))
    assert Path(job["out"]) == enhanced
    Path(job["tmp"]).write_bytes(b"enhanced")
    stack, _mocks = probes(is_running=False, duration=100.0)
    with stack:
        assert _run().promoted == f"originals/{FULL}/video one.mp4"
    return enhanced


def test_the_enhanced_version_is_filed_among_the_enhanced_and_the_original_stays_where_no_archive_is_set(library):
    original = make_video(library / "items/originals" / FULL / "video one.mp4")

    enhanced = _enhanced_once_its_encode_ends(library)

    assert enhanced.read_bytes() == b"enhanced"
    assert original.is_file()


def test_the_original_and_its_record_go_to_the_archive_and_its_funscript_stays_for_the_enhanced_version(library):
    original = make_video(library / "items/originals" / FULL / "video one.mp4")
    write_sidecar(library / "metadata/originals" / FULL / "video one.json", {"title": "Video One"})
    funscript = library / "funscripts/non_trash" / FULL / "video one.funscript"
    funscript.parent.mkdir(parents=True)
    funscript.write_text("{}", encoding="utf-8")

    with override_config(NONAI_RETIRED_ROOT=library / "archive"):
        _enhanced_once_its_encode_ends(library)

    assert not original.exists()
    assert (library / "archive/originals" / FULL / "video one.mp4").is_file()
    assert (library / "archive/originals" / FULL / "video one.json").is_file()
    assert funscript.is_file()
    assert (library / "metadata/enhanced" / FULL / "video one_apo8_iris2.json").is_file()


def test_the_versions_of_a_video_are_looked_for_among_the_videos_filed_under_its_own_kind_and_collection(library):
    original = make_video(library / "items/originals" / FULL / "video one.mp4")
    enhanced = make_video(library / "items/enhanced" / FULL / "video one_apo8_iris2.mp4")
    elsewhere = make_video(library / "items/originals/videos/2D/portrait/non_AI/clips/a_collection/video one.mp4")

    assert sorted(map(sorted, nonai_library.videos_by_bucket().values())) == [[enhanced, original], [elsewhere]]


def test_an_original_left_beside_its_enhanced_version_stays_among_the_originals_where_no_archive_is_set(library):
    original = make_video(library / "items/originals" / FULL / "video one.mp4")
    make_video(library / "items/enhanced" / FULL / "video one_apo8_iris2.mp4")

    stack, mocks = probes(is_running=False)
    with stack:
        nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

    assert original.is_file()
    assert mocks["in_the_cloud"].call_count == 0


def test_an_original_left_beside_its_enhanced_version_goes_to_the_archive_once_one_is_set(library):
    original = make_video(library / "items/originals" / FULL / "video one.mp4")
    make_video(library / "items/enhanced" / FULL / "video one_apo8_iris2.mp4")

    stack, _mocks = probes(is_running=False)
    with override_config(NONAI_RETIRED_ROOT=library / "archive"), stack:
        nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

    assert not original.exists()
    assert (library / "archive/originals" / FULL / "video one.mp4").is_file()


def test_an_original_of_the_other_orientation_is_not_taken_for_the_original_of_an_enhanced_version(library):
    portrait = "videos/2D/portrait/non_AI/full/other"
    landscape_original = make_video(library / "items/originals" / FULL / "video one.mp4")
    make_video(library / "items/originals" / portrait / "video one.mp4")
    make_video(library / "items/enhanced" / portrait / "video one_apo8_iris2.mp4")

    stack, _mocks = probes(is_running=False)
    with override_config(NONAI_RETIRED_ROOT=library / "archive"), stack:
        nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

    assert landscape_original.is_file()
    assert not (library / "archive/originals" / FULL / "video one.mp4").exists()
