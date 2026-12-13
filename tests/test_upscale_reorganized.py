from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from app_support.testing import give_the_trash_a_place_in_pcloud

from tasks import upscale
from tests.gallery_fakes import FakeGallery
from tests.temp_helpers import override_config

FROM_A_SITE = "videos/2D/portrait/AI/external_site/a_site"
A_WORKFLOWS = "videos/2D/{}/AI/origenerator/a_workflow"


def _filed(library: Path, tree_and_stage: str, filed: str, name: str = "video one.mp4") -> Path:
    item = library / tree_and_stage / filed / name
    item.parent.mkdir(parents=True, exist_ok=True)
    item.write_bytes(b"a video")
    return item


def _folders(library: Path) -> upscale.UpscaleFolders:
    return upscale.UpscaleFolders(sorted=library / "no sorted folder", origenerator=library / "origenerator",
                                  unfinished=library / "unfinished",
                                  reorganized_items=library / "items")


@pytest.fixture
def library(tmp_path):
    with override_config(KINO_DIR=tmp_path / "kino", ORIGENERATOR_DB_PATH=tmp_path / "gallery.db"):
        yield tmp_path


def _encoded(_in_file, tmp, _env, _settings=None, **_how):
    tmp.write_bytes(b"enhanced")
    return True


def _run(library: Path) -> upscale.UpscaleResult:
    with patch("tasks.upscale._run_ffmpeg", side_effect=_encoded), \
            patch("tasks.upscale.system_resources.free_bytes", return_value=10 ** 15):
        return upscale.run(gallery=FakeGallery(), folders=_folders(library),
                           low_disk=upscale.LowDiskWarning.configured(floor_gb=1))


def test_an_original_waits_until_its_enhanced_version_is_among_the_enhanced_or_in_the_trash(library):
    original = _filed(library, "items/originals", FROM_A_SITE)
    waiting = upscale.collect_queued_videos(_folders(library))
    _filed(library, "items/trash", FROM_A_SITE, "video one_topaz.mp4")
    once_trashed = upscale.collect_queued_videos(_folders(library))
    _filed(library, "items/enhanced", FROM_A_SITE, "video one_topaz.mp4")

    assert waiting == [(original, "a_site", "portrait")]
    assert once_trashed == []
    assert upscale.collect_queued_videos(_folders(library)) == []


def test_the_enhanced_version_is_filed_among_the_enhanced_and_the_original_stays(library):
    original = _filed(library, "items/originals", FROM_A_SITE)

    result = _run(library)

    assert result.processed == 1
    assert (library / "items/enhanced" / FROM_A_SITE / "video one_topaz.mp4").read_bytes() == b"enhanced"
    assert original.read_bytes() == b"a video"


def test_the_copy_origenerator_sent_and_its_record_leave_the_inbox_once_it_is_enhanced(library):
    original = _filed(library, "items/originals", A_WORKFLOWS.format("landscape"))
    sent = _filed(library, "items/inbox", A_WORKFLOWS.format("unspecified_geometry"))
    its_record = _filed(library, "metadata/inbox", A_WORKFLOWS.format("unspecified_geometry"), "video one.json")

    result = _run(library)

    assert result.processed == 1
    assert (library / "items/enhanced" / A_WORKFLOWS.format("landscape") / "video one_topaz.mp4").is_file()
    assert original.is_file()
    assert not sent.exists()
    assert not its_record.exists()


def test_a_half_written_enhanced_version_an_earlier_run_left_is_cleared_away(library):
    left = _filed(library, "unfinished", "", "video one.partial.0123")

    _run(library)

    assert not left.exists()


def test_a_flick_origenerator_made_has_its_sound_saved_from_its_enhanced_version(library):
    workflow = "flicks/2D/{}/AI/origenerator/a_workflow"
    _filed(library, "items/originals", workflow.format("portrait"), "flick one.mp4")
    _filed(library, "items/inbox", workflow.format("unspecified_geometry"), "flick one.mp4")
    saved = []

    with patch("util.genau_flicks.has_sound", return_value=True),             patch("util.genau_flicks.save_as_mp3", side_effect=lambda flick, mp3: saved.append((flick, mp3))):
        _run(library)

    assert saved == [(library / "items/enhanced" / workflow.format("portrait") / "flick one_topaz.mp4",
                      library / "audio/non_trash" / workflow.format("portrait") / "flick one.mp3")]


def test_an_original_whose_enhanced_version_waits_in_the_trash_in_pcloud_is_not_enhanced_again(library, monkeypatch):
    _filed(library, "items/originals", FROM_A_SITE)
    in_pcloud = give_the_trash_a_place_in_pcloud(library, monkeypatch)
    _filed(in_pcloud, "items/trash", FROM_A_SITE, "video one_topaz.mp4")

    assert upscale.collect_queued_videos(_folders(library)) == []
