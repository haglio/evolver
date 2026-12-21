from __future__ import annotations

import os
from pathlib import Path

import pytest
from app_support import library_layout
from app_support.video_names import partial_path

from tasks import stray_files
from tests.temp_helpers import override_config

WAITING = "inbox/videos/2D/unspecified_geometry/non_AI/full/other"


@pytest.fixture
def library(tmp_path):
    root = tmp_path / "library"
    filing = library_layout.Filing(root, reorganized=True)
    with override_config(FILING=filing, VIDEO_LIBRARY_DIR=filing.items):
        yield root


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


FULL = "videos/2D/landscape/non_AI/full/example"


def _in(library, *names_and_contents, place=FULL):
    folder = library / "items" / "originals" / place
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in names_and_contents:
        (folder / name).write_bytes(content)
    return folder


def _kept_funscript(library, name, place=FULL):
    return library / "funscripts" / "non_trash" / place / name


def test_a_space_before_the_extension_token_becomes_a_dot(library):
    folder = _in(library, ("clip mp4", b"video"))

    result = stray_files.run()

    assert result.renamed == 1
    assert (folder / "clip.mp4").is_file()
    assert not (folder / "clip mp4").exists()


def test_an_ordinary_video_is_left_alone(library):
    folder = _in(library, ("clip.mp4", b"video"))

    assert stray_files.run().renamed == 0
    assert (folder / "clip.mp4").is_file()


def test_a_title_ending_in_an_extension_word_and_a_real_extension_is_left_alone(library):
    folder = _in(library, ("a mp4.txt", b"text"))

    assert stray_files.run().renamed == 0
    assert (folder / "a mp4.txt").is_file()


@pytest.mark.parametrize(("name", "repaired"), [("clip_mkv", "clip.mkv"), ("clip-webm", "clip.webm")])
def test_an_underscore_or_a_hyphen_separator_is_repaired_too(library, name, repaired):
    folder = _in(library, (name, b"video"))

    assert stray_files.run().renamed == 1
    assert (folder / repaired).is_file()


def test_a_taken_repaired_name_is_reported_rather_than_overwritten(library):
    folder = _in(library, ("clip mp4", b"malformed"), ("clip.mp4", b"already here"))

    result = stray_files.run()

    assert result.renamed == 0
    assert result.reported == [str(Path("originals", FULL, "clip mp4"))]
    assert (folder / "clip mp4").read_bytes() == b"malformed"
    assert (folder / "clip.mp4").read_bytes() == b"already here"


def test_a_funscript_naming_no_video_still_moves_to_its_place_among_the_funscripts(library):
    folder = _in(library, ("scene one.funscript", b"{}"))

    result = stray_files.run()

    assert (result.rehomed_scripts, result.reported) == (1, [])
    assert not (folder / "scene one.funscript").exists()
    assert _kept_funscript(library, "scene one.funscript").is_file()


def test_a_malformed_script_name_is_repaired_and_then_rehomed(library):
    _in(library, ("scene one_funscript", b"{}"))

    result = stray_files.run()

    assert (result.renamed, result.rehomed_scripts, result.reported) == (1, 1, [])
    assert _kept_funscript(library, "scene one.funscript").is_file()


def test_a_taken_place_among_the_funscripts_is_reported_rather_than_overwritten(library):
    folder = _in(library, ("scene one.funscript", b"stray"))
    kept = _kept_funscript(library, "scene one.funscript")
    kept.parent.mkdir(parents=True)
    kept.write_bytes(b"already here")

    result = stray_files.run()

    assert result.rehomed_scripts == 0
    assert result.reported == [str(Path("originals", FULL, "scene one.funscript"))]
    assert (folder / "scene one.funscript").read_bytes() == b"stray"
    assert kept.read_bytes() == b"already here"


def test_a_foreign_file_is_reported_and_left_where_it_is(library):
    folder = _in(library, ("cover.jpg", b"image"))

    assert stray_files.run().reported == [str(Path("originals", FULL, "cover.jpg"))]
    assert (folder / "cover.jpg").is_file()


def test_files_the_os_writes_itself_are_never_reported(library):
    folder = _in(library, ("desktop.ini", b"[.ShellClassInfo]"), ("Thumbs.db", b"thumbs"), (".DS_Store", b"finder"))

    assert stray_files.run().reported == [], "a file the OS writes into every folder would keep the report from ever emptying"
    assert (folder / "desktop.ini").is_file()


def test_a_funscript_beside_an_archived_original_is_not_a_stray(library):
    archived = library.parent / "archive" / FULL / "scene one.mp4"
    archived.parent.mkdir(parents=True)
    archived.write_bytes(b"video")
    beside_it = archived.with_suffix(".funscript")
    beside_it.write_text("{}", encoding="utf-8")

    with override_config(NONAI_RETIRED_ROOT=library.parent / "archive"):
        result = stray_files.run()

    assert (result.rehomed_scripts, result.reported) == (0, [])
    assert beside_it.is_file()


def test_a_partial_upscale_output_is_left_alone(library):
    folder = _in(library)
    partial = partial_path(folder, "clip")
    partial.write_bytes(b"in flight")

    assert stray_files.run().reported == []
    assert partial.is_file()
