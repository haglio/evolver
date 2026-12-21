from __future__ import annotations

from pathlib import Path

import pytest
from app_support import library_layout
from app_support.testing import give_the_trash_a_place_in_pcloud

from tests.temp_helpers import make_video, override_config
from util import nonai_library, trash_folders

FULL = "videos/2D/landscape/non_AI/full/other"
CUT = "flicks/2D/landscape/non_AI/genaumacher/other"
MADE = "videos/2D/portrait/AI/origenerator/a_workflow"


@pytest.fixture
def library(tmp_path):
    with override_config(FILING=library_layout.Filing(tmp_path, reorganized=True)):
        yield tmp_path


def _kept(library: Path, tree_and_stage: str, place: str, name: str) -> Path:
    return make_video(library / tree_and_stage / place / name)


def test_the_non_ai_trash_lists_videos_as_well_as_flicks_and_where_each_was(library):
    video = _kept(library, "items/trash", FULL, "video one_apo8_iris2.mp4")
    flick = _kept(library, "items/trash", CUT, "flick one.mp4")
    made_by_a_model = _kept(library, "items/trash", MADE, "made_00001_topaz.mp4")
    _kept(library, "items/trash", "images/2D/portrait/non_AI/poses/unsorted", "image one.png")

    assert trash_folders.non_ai_in_trash() == [
        trash_folders.InTrash(flick, library / "items/originals" / CUT / "flick one.mp4"),
        trash_folders.InTrash(video, library / "items/enhanced" / FULL / "video one_apo8_iris2.mp4"),
    ]
    assert trash_folders.videos_in_trash() == [flick, made_by_a_model, video]


def test_restoring_puts_a_video_back_where_it_was_and_says_so(library, caplog):
    video = _kept(library, "items/trash", FULL, "video one.mp4")
    marked, = trash_folders.non_ai_in_trash()

    with caplog.at_level("INFO", logger="util.trash_folders"):
        trash_folders.restore(marked)

    assert ((library / "items/originals" / FULL / "video one.mp4").is_file(), video.exists()) == (True, False)
    assert [record.args for record in caplog.records] == [(video, marked.restores_to)]


def test_a_video_with_nowhere_to_go_back_to_stays_in_the_trash(library):
    video = _kept(library, "items/trash", FULL, "video one.mp4")

    with pytest.raises(ValueError, match="was sent to Trash from"):
        trash_folders.restore(trash_folders.InTrash(video, None))

    assert video.is_file()


def test_a_place_taken_since_the_list_was_read_keeps_what_took_it(library):
    video = _kept(library, "items/trash", FULL, "video one.mp4")
    marked, = trash_folders.non_ai_in_trash()
    taker = _kept(library, "items/originals", FULL, "video one.mp4")
    taker.write_bytes(b"another")

    with pytest.raises(FileExistsError):
        trash_folders.restore(marked)

    assert (video.is_file(), taker.read_bytes()) == (True, b"another")


def test_deleting_permanently_takes_what_followed_it_into_the_trash_and_nothing_outside_it(library):
    flick = _kept(library, "items/trash", CUT, "flick one_topaz.mp4")
    followed = [_kept(library, "metadata/trash", CUT, "flick one_topaz.json"),
                _kept(library, "audio/trash", CUT, "flick one.mp3")]
    original = _kept(library, "items/originals", CUT, "flick one.mp4")
    still_played = _kept(library, "audio/non_trash", CUT, "flick one.mp3")
    marked, = trash_folders.non_ai_in_trash()

    trash_folders.delete_permanently(marked)

    assert [gone.exists() for gone in (flick, *followed)] == [False, False, False]
    assert (original.is_file(), still_played.is_file()) == (True, True)


def test_deleting_one_version_permanently_leaves_the_funscript_the_other_version_in_the_trash_still_needs(library):
    original = _kept(library, "items/trash", MADE, "made_00001.mp4")
    enhanced = _kept(library, "items/trash", MADE, "made_00001_topaz.mp4")
    funscript = _kept(library, "funscripts/trash", MADE, "made_00001.funscript")

    trash_folders.delete_permanently(trash_folders.InTrash(enhanced, None))
    assert (enhanced.exists(), original.is_file(), funscript.is_file()) == (False, True, True)

    trash_folders.delete_permanently(trash_folders.InTrash(original, None))
    assert (original.exists(), funscript.exists()) == (False, False)


@pytest.fixture
def trash_in_pcloud(library, monkeypatch):
    return give_the_trash_a_place_in_pcloud(library, monkeypatch)


def test_a_video_in_the_trash_in_pcloud_is_listed_and_restored_like_any_other(library, trash_in_pcloud):
    video = _kept(trash_in_pcloud, "items/trash", FULL, "video one.mp4")
    marked, = trash_folders.marked_as([video])

    assert trash_folders.non_ai_in_trash() == [marked]
    trash_folders.restore(marked)

    assert ((library / "items/originals" / FULL / "video one.mp4").is_file(), video.exists()) == (True, False)


def test_a_video_in_the_trash_in_pcloud_is_deleted_permanently_like_any_other(library, trash_in_pcloud):
    video = _kept(trash_in_pcloud, "items/trash", FULL, "video one.mp4")
    funscript = _kept(library, "funscripts/trash", FULL, "video one.funscript")
    marked, = trash_folders.marked_as([video])

    trash_folders.delete_permanently(marked)

    assert (video.exists(), funscript.exists()) == (False, False)


def test_a_video_trashed_in_pcloud_was_enhanced_once_so_it_is_not_enhanced_again(library, trash_in_pcloud):
    _kept(trash_in_pcloud, "items/trash", FULL, "video one_apo8_iris2.mp4")

    assert nonai_library.filed().enhanced_then_trashed() == {"video one"}
