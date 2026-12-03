from __future__ import annotations

from pathlib import Path

from tasks import originals_to_enhance
from util import lanes


def _filed(library: Path, stage: str, filed: str, name: str = "video one.mp4") -> Path:
    item = library / "items" / stage / filed / name
    item.parent.mkdir(parents=True, exist_ok=True)
    item.write_bytes(b"a video")
    return item


def _queued(library: Path) -> list[tuple[Path, str, str]]:
    return list(originals_to_enhance.queued(library / "items", genau_source="genau"))


def test_a_video_from_a_site_is_queued_under_its_site_and_shape(tmp_path):
    original = _filed(tmp_path, "originals", "videos/2D/portrait/AI/external_site/a_site")

    assert _queued(tmp_path) == [(original, "a_site", "portrait")]


def test_a_video_origenerator_made_is_queued_only_once_a_copy_of_it_was_sent_to_the_inbox(tmp_path):
    workflow = "videos/2D/{}/AI/origenerator/a_workflow"
    original = _filed(tmp_path, "originals", workflow.format("landscape"))
    before = _queued(tmp_path)
    _filed(tmp_path, "inbox", workflow.format("unspecified_geometry"))

    assert before == []
    assert _queued(tmp_path) == [(original, lanes.ORIGENERATOR_SOURCE, "landscape")]


def test_a_flick_origenerator_made_and_sent_is_queued_as_genaus(tmp_path):
    workflow = "flicks/2D/{}/AI/origenerator/a_workflow"
    original = _filed(tmp_path, "originals", workflow.format("portrait"))
    _filed(tmp_path, "inbox", workflow.format("unspecified_geometry"))

    assert _queued(tmp_path) == [(original, "genau", "portrait")]


def test_a_flick_genaumacher_cut_is_queued_as_genaumachers(tmp_path):
    original = _filed(tmp_path, "originals", "flicks/2D/landscape/non_AI/genaumacher/other")

    assert _queued(tmp_path) == [(original, lanes.GENAUMACHER_SOURCE, "landscape")]


def test_what_this_stage_never_enhances_is_not_queued(tmp_path):
    _filed(tmp_path, "originals", "videos/2D/landscape/non_AI/full/other")
    _filed(tmp_path, "originals", "videos/VR/equirect_180_sbs/AI/external_site/a_site")
    _filed(tmp_path, "originals", "images/2D/landscape/AI/external_site/a_site", "image one.png")

    assert _queued(tmp_path) == []


def test_the_enhanced_version_is_filed_at_the_same_place_among_the_enhanced(tmp_path):
    filed = "videos/2D/portrait/AI/external_site/a_site"

    assert originals_to_enhance.enhanced_of(tmp_path / "items/originals" / filed / "video one.mp4") == (
        tmp_path / "items/enhanced" / filed / "video one_topaz.mp4")
    assert originals_to_enhance.enhanced_of(tmp_path / "elsewhere/video one.mp4") is None


def test_the_copy_that_was_sent_waits_in_the_inbox_with_no_shape(tmp_path):
    assert originals_to_enhance.sent_copy_of(
        tmp_path / "items/originals/videos/2D/portrait/AI/origenerator/a_workflow/video one.mp4") == (
        tmp_path / "items/inbox/videos/2D/unspecified_geometry/AI/origenerator/a_workflow/video one.mp4")
