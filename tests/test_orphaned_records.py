from __future__ import annotations

import pytest

from tests.temp_helpers import LaneLibrary, touch_video, write_sidecar
from util import orphaned_records, sidecar


@pytest.fixture
def library(tmp_path):
    lib = LaneLibrary(tmp_path)
    with lib.config():
        yield lib


def _recorded(library, name: str):
    video = touch_video(library.non_ai / "lagoon" / "0 unsorted" / name)
    write_sidecar(sidecar.sidecar_path(video), {"video": {"type": "excerpt"}})
    return video


def test_a_record_whose_video_is_gone_goes_and_the_others_stay(library):
    kept, gone = _recorded(library, "Scene-1.mp4"), _recorded(library, "Scene-2.mp4")
    gone.unlink()

    assert orphaned_records.prune() == 1
    assert sidecar.sidecar_path(kept).exists()
    assert not sidecar.sidecar_path(gone).exists()


def test_leaves_alone_the_copy_pcloud_made_of_a_conflict_over_a_record(library):
    record = sidecar.sidecar_path(_recorded(library, "Scene-3.mp4"))
    copies = [record.with_stem(f"{record.stem} [conflicted]"),
              record.with_stem(f"{record.stem} [conflicted 2]")]
    for copy in copies:
        write_sidecar(copy, {"title": "only this copy has it"})

    assert orphaned_records.prune() == 0
    assert [sidecar.read(copy) for copy in copies] == [{"title": "only this copy has it"}] * 2


def test_keeps_the_record_of_a_clip_marked_trash_until_it_is_reviewed(library):
    clip = _recorded(library, "Scene-2.mp4")
    library.trash.mkdir(parents=True)
    clip.replace(library.trash / f"{clip.stem}__dup1{clip.suffix}")

    assert orphaned_records.prune() == 0
    assert sidecar.sidecar_path(clip).exists()
