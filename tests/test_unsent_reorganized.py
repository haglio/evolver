from __future__ import annotations

from pathlib import Path

import pytest
from app_support.testing import give_the_trash_a_place_in_pcloud

from tasks import unsent_videos
from tests.temp_helpers import make_video, override_config
from tests.test_unsent_videos import _gallery

A_WORKFLOWS = "{}/2D/{}/AI/origenerator/a_workflow"


@pytest.fixture
def library(tmp_path):
    gallery = _gallery(tmp_path / "gallery.db", [
        ("p1", "made_00001.mp4", "evolver_exported_at", "evolver_unsent_at"),
        ("p2", "made_00002.mp4", "evolver_exported_at"),
        ("p3", "made_00003.mp4", "genau_exported_at", "genau_unsent_at"),
    ])
    with override_config(ORIGENERATOR_DB_PATH=gallery, GENAU_SOURCE="example-loop-clips"):
        yield tmp_path


def _filed(library: Path, stage: str, item_type: str, geometry: str, name: str) -> Path:
    return make_video(library / "items" / stage / A_WORKFLOWS.format(item_type, geometry) / name)


def test_a_withdrawn_video_loses_its_sent_copy_and_its_enhanced_version_and_keeps_its_original(library):
    original = _filed(library, "originals", "videos", "portrait", "made_00001.mp4")
    sent = _filed(library, "inbox", "videos", "unspecified_geometry", "made_00001.mp4")
    enhanced = _filed(library, "enhanced", "videos", "portrait", "made_00001_topaz.mp4")
    trashed = _filed(library, "trash", "videos", "portrait", "made_00001_topaz.mp4")
    still_sent = _filed(library, "enhanced", "videos", "portrait", "made_00002_topaz.mp4")
    funscript = library / "funscripts/non_trash" / A_WORKFLOWS.format("videos", "portrait") / "made_00001.funscript"
    funscript.parent.mkdir(parents=True)
    funscript.write_text("{}", encoding="utf-8")

    result = unsent_videos.run(reorganized_items=library / "items")

    assert [gone.exists() for gone in (sent, enhanced, trashed)] == [False, False, False]
    assert [kept.exists() for kept in (original, still_sent, funscript)] == [True, True, True]
    assert (result.deleted, result.deleted_flicks, result.deleted_scripts) == (3, 0, 0)


def test_a_withdrawn_flick_is_counted_apart_and_a_trashed_original_is_left_in_the_trash(library):
    enhanced = _filed(library, "enhanced", "flicks", "landscape", "made_00003_topaz.mp4")
    trashed_original = _filed(library, "trash", "flicks", "landscape", "made_00003.mp4")

    result = unsent_videos.run(reorganized_items=library / "items")

    assert not enhanced.exists()
    assert trashed_original.exists()
    assert (result.deleted, result.deleted_flicks) == (0, 1)


def test_the_record_of_each_copy_deleted_goes_with_it_and_the_originals_record_stays(library):
    original = _filed(library, "originals", "videos", "portrait", "made_00001.mp4")
    copies = [_filed(library, "inbox", "videos", "unspecified_geometry", "made_00001.mp4"),
              _filed(library, "enhanced", "videos", "portrait", "made_00001_topaz.mp4")]
    records = [library / "metadata" / copy.relative_to(library / "items").with_suffix(".json")
               for copy in (original, *copies)]
    for record in records:
        record.parent.mkdir(parents=True)
        record.write_text("{}", encoding="utf-8")

    unsent_videos.run(reorganized_items=library / "items")

    assert [record.exists() for record in records] == [True, False, False]


def test_a_withdrawn_videos_enhanced_version_is_deleted_from_the_trash_in_pcloud_too(library, monkeypatch):
    in_pcloud = give_the_trash_a_place_in_pcloud(library, monkeypatch)
    trashed = _filed(in_pcloud, "trash", "videos", "portrait", "made_00001_topaz.mp4")

    unsent_videos.run(reorganized_items=library / "items")

    assert not trashed.exists()
