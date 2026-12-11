from __future__ import annotations

import os

import pytest
from app_support import library_layout

from tasks import stray_files
from tests.temp_helpers import override_config

WAITING = "inbox/videos/2D/unspecified_geometry/non_AI/full/other"


@pytest.fixture
def library(tmp_path):
    filing = library_layout.Filing(tmp_path, reorganized=True)
    with override_config(FILING=filing, VIDEO_LIBRARY_DIR=filing.items):
        yield tmp_path


def test_a_funscript_that_arrived_with_a_video_goes_to_the_same_place_among_the_funscripts(library):
    arrived = library / "items" / WAITING / "video one.funscript"
    arrived.parent.mkdir(parents=True)
    arrived.write_text("{}", encoding="utf-8")

    result = stray_files.run()

    kept = library / "funscripts/non_trash/videos/2D/unspecified_geometry/non_AI/full/other/video one.funscript"
    assert kept.read_text(encoding="utf-8") == "{}"
    assert not arrived.exists()
    assert (result.rehomed_scripts, result.reported) == (1, [])


def test_an_image_filed_among_the_images_is_no_stray(library):
    image = library / "items/originals/images/2D/portrait/AI/origenerator/a_workflow/image one.png"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"an image")

    assert stray_files.run().reported == []


def test_an_animated_image_origenerator_filed_among_its_videos_is_no_stray(library):
    looping = library / "items/originals/videos/2D/landscape/AI/origenerator/a_workflow/loop one.webp"
    looping.parent.mkdir(parents=True)
    looping.write_bytes(b"an animated image")

    assert stray_files.run().reported == []


@pytest.mark.parametrize("download", ["video one.mp4.part", "video one.mp4.crdownload"])
def test_a_download_the_browser_is_still_writing_is_no_stray(library, download):
    downloading = library / "items/originals/videos/2D/landscape/non_AI/full/other" / download
    downloading.parent.mkdir(parents=True)
    downloading.write_bytes(b"the start of a video")

    assert stray_files.run().reported == []


def test_a_download_left_unfinished_long_ago_is_reported(library):
    abandoned = library / "items/originals/videos/2D/landscape/non_AI/full/other/video one.mp4.part"
    abandoned.parent.mkdir(parents=True)
    abandoned.write_bytes(b"the start of a video")
    os.utime(abandoned, (0, 0))

    assert stray_files.run().reported == [str(abandoned.relative_to(library / "items"))]


def test_a_file_that_is_no_video_among_the_videos_is_reported(library):
    foreign = library / "items" / WAITING / "notes.txt"
    foreign.parent.mkdir(parents=True)
    foreign.write_text("notes", encoding="utf-8")

    assert stray_files.run().reported == [str(foreign.relative_to(library / "items"))]


def test_a_funscript_mark_left_in_the_record_of_no_item_is_moved_to_the_record_of_its_item(library):
    place = "videos/2D/landscape/non_AI/full/other"
    enhanced = library / "items/enhanced" / place / "video one_apo8_iris2.mp4"
    enhanced.parent.mkdir(parents=True)
    enhanced.write_bytes(b"")
    orphan = library / "metadata/originals" / place / "video one.json"
    orphan.parent.mkdir(parents=True)
    orphan.write_text('{"funscript_generated": true}', encoding="utf-8")

    stray_files.run(filing=library_layout.Filing(library, reorganized=True))

    assert not orphan.exists()
    assert (library / "metadata/enhanced" / place / "video one_apo8_iris2.json").is_file()
