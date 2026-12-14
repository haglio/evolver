from __future__ import annotations

from pathlib import Path

import pytest
from app_support import library_layout

from tasks import funscript_drafts
from tests.temp_helpers import make_video, override_config, touch_video

A_WORKFLOWS = "videos/2D/landscape/AI/origenerator/a_workflow"
FULL = "videos/2D/landscape/non_AI/full/other"
CUT = "flicks/2D/landscape/non_AI/genaumacher/other"


class _Goblin:
    def __init__(self) -> None:
        self.sent: list[str] = []

    def start(self, command: list[str], log: Path) -> int:
        self.sent = [Path(video).name for video in command[command.index("draft") + 1:command.index("--out")]]
        return 1001


@pytest.fixture
def library(tmp_path):
    with override_config(FILING=library_layout.Filing(tmp_path, reorganized=True), GENAU_SOURCE="example-loop-clips"):
        yield tmp_path


def _kept(library: Path, stage: str, place: str, name: str) -> Path:
    return make_video(library / "items" / stage / place / name)


def _drafted(library: Path, goblin: _Goblin):
    home = library / "goblin"
    touch_video(home / "venv" / "Scripts" / "python.exe")
    touch_video(home / "GoblinTrainingGrounds" / "goblintrain.py")
    gone = library / "nowhere"
    return funscript_drafts.run(
        library=funscript_drafts.Library(videos=gone, sorted_videos=gone, gallery=gone / "gallery.db",
                                         origenerator_videos=gone, origenerator_scripts=gone),
        goblin=funscript_drafts.Goblin(home), drafting=funscript_drafts.Drafting.kept_in(library / "state"),
        start=goblin.start, still_running=lambda pid: False)


def test_each_video_kept_to_play_is_sent_once_through_its_enhanced_version_where_it_has_one(library):
    _kept(library, "originals", A_WORKFLOWS, "video one.mp4")
    enhanced = _kept(library, "enhanced", A_WORKFLOWS, "video one_topaz.mp4")
    never_enhanced = _kept(library, "originals", FULL, "video two.mp4")
    goblin = _Goblin()

    result = _drafted(library, goblin)

    assert sorted(goblin.sent) == sorted([enhanced.name, never_enhanced.name])
    assert result.started == 2


def test_a_flick_and_a_video_whose_funscript_is_kept_are_sent_nowhere(library):
    _kept(library, "originals", CUT, "flick one.mp4")
    scripted = _kept(library, "enhanced", FULL, "video three_apo8.mp4")
    kept = library_layout.funscript_of(scripted)
    kept.parent.mkdir(parents=True)
    kept.write_text('{"actions": [{"at": 0, "pos": 0}], "metadata": {"creator": "Jane Doe"}}', encoding="utf-8")
    goblin = _Goblin()

    result = _drafted(library, goblin)

    assert goblin.sent == []
    assert (result.started, result.already_scripted) == (0, 1)


def test_a_vr_flick_is_sent_nowhere(library):
    _kept(library, "originals", "flicks/VR/equirect_180_sbs/non_AI/genaumacher/other", "flick two.mp4")
    goblin = _Goblin()

    result = _drafted(library, goblin)

    assert goblin.sent == []
    assert result.started == 0
