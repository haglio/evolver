from __future__ import annotations

from pathlib import Path

import pytest
from app_support import library_layout

from tests.temp_helpers import make_video, override_config
from util import contract, lanes

FROM_A_SITE = "videos/2D/portrait/AI/external_site/a_site"
A_WORKFLOWS = "videos/2D/landscape/AI/origenerator/a_workflow"
FULL = "videos/2D/landscape/non_AI/full/other"
CUT = "flicks/2D/landscape/non_AI/genaumacher/other"
IN_VR = "videos/VR/equirect_360/non_AI/full/other"


@pytest.fixture
def library(tmp_path):
    with override_config(FILING=library_layout.Filing(tmp_path, reorganized=True), GENAU_SOURCE="example-loop-clips"):
        yield tmp_path


def _kept(library: Path, stage: str, place: str, name: str) -> Path:
    return make_video(library / "items" / stage / place / name)


def test_the_ai_videos_are_every_original_a_model_made_each_with_where_its_enhanced_version_goes(library):
    from_a_site = _kept(library, "originals", FROM_A_SITE, "video one.mp4")
    enhanced = _kept(library, "originals", A_WORKFLOWS, "video two.mp4")
    _kept(library, "enhanced", A_WORKFLOWS, "video two_topaz.mp4")
    never_enhanced = _kept(library, "originals", A_WORKFLOWS, "video four.mp4")
    _kept(library, "originals", FULL, "video three.mp4")

    assert list(lanes.ai_videos()) == [
        lanes.AiVideo(never_enhanced, "origenerator", "landscape",
                      library / "items/enhanced" / A_WORKFLOWS / "video four_topaz.mp4"),
        lanes.AiVideo(enhanced, "origenerator", "landscape",
                      library / "items/enhanced" / A_WORKFLOWS / "video two_topaz.mp4"),
        lanes.AiVideo(from_a_site, "a_site", "portrait",
                      library / "items/enhanced" / FROM_A_SITE / "video one_topaz.mp4"),
    ]


def test_an_ai_video_plays_as_its_enhanced_version_when_there_is_one_and_as_itself_when_not(library):
    enhanced = _kept(library, "enhanced", A_WORKFLOWS, "video two_topaz.mp4")
    _kept(library, "originals", A_WORKFLOWS, "video two.mp4")
    never_enhanced = _kept(library, "originals", A_WORKFLOWS, "video four.mp4")

    assert [video.played() for video in lanes.ai_videos()] == [never_enhanced, enhanced]


def test_the_non_ai_videos_the_flicks_and_the_vr_videos_are_listed_from_the_originals_and_the_enhanced(library):
    videos = [_kept(library, "originals", FULL, "video one.mp4"),
              _kept(library, "enhanced", FULL, "video two_apo8_iris2.mp4")]
    flicks = [_kept(library, "originals", CUT, "flick one.mp4"), _kept(library, "enhanced", CUT, "flick one_topaz.mp4")]
    in_vr = _kept(library, "originals", IN_VR, "video four.mp4")
    _kept(library, "trash", FULL, "video five.mp4")
    _kept(library, "inbox", "videos/2D/unspecified_geometry/non_AI/full/other", "video six.mp4")

    assert sorted(lanes.non_ai_videos()) == sorted(videos)
    assert sorted(lanes.genau_flicks()) == sorted(flicks)
    assert list(lanes.vr_videos()) == [lanes.VrVideo(in_vr, in_vr)]
    assert lanes.upscale_folders() == (library / "items/enhanced",)
    assert lanes.kino_upscales_dir() == library / "items/enhanced/videos"


def test_a_video_still_being_written_is_not_listed(library):
    video = _kept(library, "originals", A_WORKFLOWS, "clip_a.mp4")
    _kept(library, "originals", A_WORKFLOWS, "clip_b.partial.mp4")
    flick = _kept(library, "originals", CUT, "loop_2.mp4")
    _kept(library, "originals", CUT, "loop_3.partial.mp4")

    assert [clip.video for clip in lanes.ai_videos()] == [video]
    assert list(lanes.genau_flicks()) == [flick]


def test_an_empty_library_has_no_videos(library):
    assert (list(lanes.ai_videos()), lanes.non_ai_videos(), list(lanes.genau_flicks())) == ([], [], [])


def test_genaus_source_folder_is_not_published_in_the_contract():
    with override_config(GENAU_SOURCE="example-loop-clips"):
        assert '"example-loop-clips"' not in contract.published_text(), (
            "a lane's folder is library vocabulary each app reads from its own settings")
