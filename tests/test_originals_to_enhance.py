from __future__ import annotations

from pathlib import Path

import config
from tasks import originals_to_enhance
from tests.gallery_fakes import a_gallery_of, kept_at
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

    assert lanes.enhanced_of(tmp_path / "items/originals" / filed / "video one.mp4") == (
        tmp_path / "items/enhanced" / filed / "video one_topaz.mp4")
    assert lanes.enhanced_of(tmp_path / "elsewhere/video one.mp4") is None


def test_a_flick_origenerator_marks_as_sent_is_queued_though_its_inbox_copy_is_gone(tmp_path):
    original = _filed(tmp_path, "originals", "flicks/2D/portrait/AI/origenerator/a_workflow")

    assert list(originals_to_enhance.queued(tmp_path / "items", genau_source="genau",
                                            still_sent={"video one"})) == [
        (original, "genau", "portrait")]


def test_what_origenerator_still_marks_as_sent_is_read_from_its_gallery(tmp_path, monkeypatch):
    gallery = a_gallery_of(tmp_path / "gallery.db", [
        kept_at("p1", tmp_path / "sent.mp4", genau_exported_at="2026-12-01"),
        kept_at("p2", tmp_path / "taken_back.mp4", genau_exported_at="2026-12-01",
                genau_unsent_at="2026-12-02"),
        kept_at("p3", tmp_path / "kept_in_kino.mp4", evolver_exported_at="2026-12-01"),
        kept_at("p4", tmp_path / "never_sent.mp4"),
    ])
    monkeypatch.setattr(config, "ORIGENERATOR_DB_PATH", gallery)

    assert originals_to_enhance.still_sent() == {"sent", "kept_in_kino"}


def test_nothing_is_marked_as_sent_where_origenerator_has_no_gallery(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ORIGENERATOR_DB_PATH", tmp_path / "gallery.db")

    assert originals_to_enhance.still_sent() == set()
