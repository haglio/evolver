from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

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

    result = arrivals.run(tmp_path / "items", geometry_of=lambda video: "landscape")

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

    arrivals.run(tmp_path / "items", geometry_of=lambda video: "portrait")

    assert _beside(tmp_path, "metadata/originals", "portrait", "video one.json").read_text(
        encoding="utf-8") == "video one.json"
    assert _beside(tmp_path, "funscripts/non_trash", "portrait", "video one.funscript").read_text(
        encoding="utf-8") == "video one.funscript"


def test_an_arrival_whose_shape_cannot_be_measured_waits_in_the_inbox(tmp_path):
    waiting = _waiting(tmp_path)

    result = arrivals.run(tmp_path / "items", geometry_of=lambda video: "unknown")

    assert waiting.is_file()
    assert (result.moved, result.skipped_unknown) == (0, 1)


def test_an_arrival_named_like_an_item_already_filed_waits_in_the_inbox_rather_than_take_its_place(tmp_path):
    waiting = _waiting(tmp_path)
    original = tmp_path / "items/originals" / FILED.format("portrait") / waiting.name
    original.parent.mkdir(parents=True)
    original.write_bytes(b"the video filed first")

    result = arrivals.run(tmp_path / "items", geometry_of=lambda video: "portrait")

    assert (waiting.is_file(), original.read_bytes(), result.moved) == (True, b"the video filed first", 0)


FROM_A_SITE = "videos/2D/{}/AI/external_site/a_site"


def test_an_ai_video_from_a_site_is_filed_among_the_originals_and_the_gallery_is_told(tmp_path):
    waiting = _waiting(tmp_path, filed=FROM_A_SITE)
    told = []

    arrivals.run(tmp_path / "items", geometry_of=lambda video: "portrait",
                 tell_the_gallery=lambda: told.append(True))

    assert (tmp_path / "items/originals" / FROM_A_SITE.format("portrait") / waiting.name).is_file()
    assert told == [True]


def test_the_gallery_is_not_told_when_nothing_was_filed(tmp_path):
    told = []

    arrivals.run(tmp_path / "items", geometry_of=lambda video: "portrait",
                 tell_the_gallery=lambda: told.append(True))

    assert told == []


def test_an_arrival_written_to_in_the_last_minutes_is_left_as_still_downloading(tmp_path):
    waiting = _waiting(tmp_path)

    result = arrivals.run(tmp_path / "items", geometry_of=lambda video: "landscape",
                          now=lambda: LAST_WRITTEN + arrivals.QUIET_SECONDS - 1)

    assert waiting.is_file()
    assert result.moved == 0


def test_an_arrival_is_held_open_for_as_long_as_any_program_has_it_open(tmp_path):
    waiting = _waiting(tmp_path)

    with waiting.open("rb"):
        while_open = arrivals.run(tmp_path / "items", geometry_of=lambda video: "landscape")
    once_closed = arrivals.run(tmp_path / "items", geometry_of=lambda video: "landscape")

    assert (while_open.moved, once_closed.moved) == (0, 1)


def test_a_vr_arrival_is_filed_under_the_projection_its_name_says_without_being_measured(tmp_path):
    in_vr = "videos/VR/{}/non_AI/full/other"
    _waiting(tmp_path, "video one_360.mp4", in_vr)
    _waiting(tmp_path, "video two.mp4", in_vr)

    result = arrivals.run(tmp_path / "items", geometry_of=lambda video: "unknown")

    originals = tmp_path / "items/originals"
    assert (originals / in_vr.format("equirect_360") / "video one_360.mp4").is_file()
    assert (originals / in_vr.format("equirect_180_sbs") / "video two.mp4").is_file()
    assert result.moved == 2


def test_a_flick_that_arrives_is_handed_on_to_have_the_sound_it_lacks_saved(tmp_path):
    cut = "flicks/2D/{}/non_AI/genaumacher/other"
    _waiting(tmp_path, "flick one.mp4", cut)
    saved = []

    with patch("util.genau_flicks.flick_sound.save_the_sound_it_lacks", side_effect=saved.append):
        arrivals.run(tmp_path / "items", geometry_of=lambda video: "landscape")

    assert saved == [tmp_path / "items/originals" / cut.format("landscape") / "flick one.mp4"]


def test_a_flick_whose_sound_could_not_be_saved_is_still_filed(tmp_path):
    _waiting(tmp_path, "flick one.mp4", "flicks/2D/{}/non_AI/genaumacher/other")

    with patch("util.genau_flicks.flick_sound.save_the_sound_it_lacks", side_effect=OSError("no ffmpeg")):
        assert arrivals.run(tmp_path / "items", geometry_of=lambda video: "landscape").moved == 1


def test_a_video_that_arrives_is_never_asked_for_its_sound(tmp_path):
    _waiting(tmp_path)

    with patch("util.genau_flicks.flick_sound.save_the_sound_it_lacks",
               side_effect=AssertionError("a video keeps no sound of its own")):
        assert arrivals.run(tmp_path / "items", geometry_of=lambda video: "landscape").moved == 1


CUT = "flicks/2D/{}/non_AI/genaumacher/other"
RIGHT_AFTER_IT_WAS_WRITTEN = LAST_WRITTEN + 1


def _cut_genaumacher_recorded(library: Path) -> Path:
    waiting = _waiting(library, "flick one.mp4", CUT)
    record = library / "metadata/inbox" / CUT.format("unspecified_geometry") / "flick one.json"
    record.parent.mkdir(parents=True)
    record.write_text(json.dumps({"provenance": {"cut": {"app": "genaumacher"}}}), encoding="utf-8")
    return waiting


def _its_sound(library: Path, geometry: str = "unspecified_geometry") -> Path:
    return library / "audio/non_trash" / CUT.format(geometry) / "flick one.mp3"


def test_a_cut_genaumacher_recorded_and_saved_the_sound_of_is_filed_without_the_wait_a_download_gets(tmp_path):
    _cut_genaumacher_recorded(tmp_path)
    _its_sound(tmp_path).parent.mkdir(parents=True)
    _its_sound(tmp_path).write_bytes(b"its sound")

    result = arrivals.run(tmp_path / "items", geometry_of=lambda video: "landscape",
                          now=lambda: RIGHT_AFTER_IT_WAS_WRITTEN)

    assert result.moved == 1
    assert _its_sound(tmp_path, "landscape").read_bytes() == b"its sound"


def test_a_cut_whose_sound_genaumacher_has_yet_to_save_waits_as_a_download_does(tmp_path):
    waiting = _cut_genaumacher_recorded(tmp_path)

    result = arrivals.run(tmp_path / "items", geometry_of=lambda video: "landscape",
                          now=lambda: RIGHT_AFTER_IT_WAS_WRITTEN)

    assert (result.moved, waiting.is_file()) == (0, True)


def test_a_cut_no_record_says_genaumacher_made_waits_as_a_download_does(tmp_path):
    waiting = _waiting(tmp_path, "flick one.mp4", CUT)
    _its_sound(tmp_path).parent.mkdir(parents=True)
    _its_sound(tmp_path).write_bytes(b"its sound")

    result = arrivals.run(tmp_path / "items", geometry_of=lambda video: "landscape",
                          now=lambda: RIGHT_AFTER_IT_WAS_WRITTEN)

    assert (result.moved, waiting.is_file()) == (0, True)
