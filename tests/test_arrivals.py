from __future__ import annotations

import os
from pathlib import Path

from tasks import arrivals

FILED = "videos/2D/{}/non_AI/full/other"
LAST_WRITTEN = 1_000_000


def _waiting(library: Path, name: str = "video one.mp4", filed: str = FILED) -> Path:
    video = library / "items/inbox" / filed.format("unspecified_geometry") / name
    video.parent.mkdir(parents=True, exist_ok=True)
    video.write_bytes(b"a video")
    os.utime(video, (LAST_WRITTEN, LAST_WRITTEN))
    return video


def test_an_arrival_is_filed_among_the_originals_under_the_geometry_it_measures(tmp_path):
    waiting = _waiting(tmp_path)

    result = arrivals.run(tmp_path / "items", orientation_of=lambda video: "landscape")

    assert (tmp_path / "items/originals" / FILED.format("landscape") / "video one.mp4").read_bytes() == b"a video"
    assert not waiting.exists()
    assert result.moved == 1


def _beside(library: Path, tree_and_stage: str, geometry: str, name: str) -> Path:
    return library / tree_and_stage / FILED.format(geometry) / name


def test_its_record_and_funscript_are_filed_with_it(tmp_path):
    _waiting(tmp_path)
    for tree_and_stage, name in (("metadata/inbox", "video one.json"), ("funscripts/non_trash", "video one.funscript")):
        kept = _beside(tmp_path, tree_and_stage, "unspecified_geometry", name)
        kept.parent.mkdir(parents=True)
        kept.write_text(name, encoding="utf-8")

    arrivals.run(tmp_path / "items", orientation_of=lambda video: "portrait")

    assert _beside(tmp_path, "metadata/originals", "portrait", "video one.json").read_text(
        encoding="utf-8") == "video one.json"
    assert _beside(tmp_path, "funscripts/non_trash", "portrait", "video one.funscript").read_text(
        encoding="utf-8") == "video one.funscript"


def test_an_arrival_whose_shape_cannot_be_measured_waits_in_the_inbox(tmp_path):
    waiting = _waiting(tmp_path)

    result = arrivals.run(tmp_path / "items", orientation_of=lambda video: "unknown")

    assert waiting.is_file()
    assert (result.moved, result.skipped_unknown) == (0, 1)


def test_a_copy_origenerator_sent_of_an_item_it_already_filed_is_left_for_enhancing(tmp_path):
    sent = _waiting(tmp_path)
    original = tmp_path / "items/originals" / FILED.format("portrait") / sent.name
    original.parent.mkdir(parents=True)
    original.write_bytes(b"a video")

    result = arrivals.run(tmp_path / "items", orientation_of=lambda video: "portrait")

    assert sent.is_file()
    assert result.moved == 0


def test_an_arrival_written_to_in_the_last_minutes_is_left_as_still_downloading(tmp_path):
    waiting = _waiting(tmp_path)

    result = arrivals.run(tmp_path / "items", orientation_of=lambda video: "landscape",
                          now=lambda: LAST_WRITTEN + arrivals.QUIET_SECONDS - 1)

    assert waiting.is_file()
    assert result.moved == 0


def test_an_arrival_is_held_open_for_as_long_as_any_program_has_it_open(tmp_path):
    waiting = _waiting(tmp_path)

    with waiting.open("rb"):
        while_open = arrivals.run(tmp_path / "items", orientation_of=lambda video: "landscape")
    once_closed = arrivals.run(tmp_path / "items", orientation_of=lambda video: "landscape")

    assert (while_open.moved, once_closed.moved) == (0, 1)


def test_a_vr_arrival_is_filed_under_the_projection_its_name_says_without_being_measured(tmp_path):
    in_vr = "videos/VR/{}/non_AI/full/other"
    _waiting(tmp_path, "video one_360.mp4", in_vr)
    _waiting(tmp_path, "video two.mp4", in_vr)

    result = arrivals.run(tmp_path / "items", orientation_of=lambda video: "unknown")

    originals = tmp_path / "items/originals"
    assert (originals / in_vr.format("equirect_360") / "video one_360.mp4").is_file()
    assert (originals / in_vr.format("equirect_180_sbs") / "video two.mp4").is_file()
    assert result.moved == 2
