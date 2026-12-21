from __future__ import annotations

import io
import json
import unittest

import delete_from_trash
from tests.temp_helpers import ReorganizedLibrary, make_video, workspace_temp_dir

FROM_A_SITE = "videos/2D/portrait/AI/external_site/example-source"
MADE_HERE = "flicks/2D/portrait/AI/origenerator/other"


class _InALibrary(unittest.TestCase):
    def setUp(self):
        workspace = workspace_temp_dir()
        self.lib = ReorganizedLibrary(workspace.__enter__())
        self.addCleanup(workspace.__exit__, None, None, None)
        configured = self.lib.config()
        configured.__enter__()
        self.addCleanup(configured.__exit__, None, None, None)

    def _delete(self, *videos) -> dict:
        said = io.StringIO()
        delete_from_trash.main([str(video) for video in videos], out=said,
                               log_to=lambda: None)
        return json.loads(said.getvalue().strip().splitlines()[-1])


class TestDeletingWhatAnotherAppSentToTrash(_InALibrary):
    def test_a_video_goes_with_its_record_and_its_funscript(self):
        marked = self.lib.filed("trash", FROM_A_SITE, "scene one_topaz.mp4")
        followed = [make_video(self.lib.root / "metadata/trash" / FROM_A_SITE / "scene one_topaz.json"),
                    make_video(self.lib.root / "funscripts/trash" / FROM_A_SITE / "scene one.funscript")]

        said = self._delete(marked)

        assert said == {"deleted": 1}
        assert [gone.exists() for gone in (marked, *followed)] == [False, False, False]

    def test_a_flick_goes_with_its_sound(self):
        marked = self.lib.filed("trash", MADE_HERE, "loop_one_topaz.mp4")
        sound = make_video(self.lib.root / "audio/trash" / MADE_HERE / "loop_one.mp3")

        said = self._delete(marked)

        assert said == {"deleted": 1}
        assert not marked.exists()
        assert not sound.exists()

    def test_a_video_outside_the_trash_folders_is_never_deleted(self):
        playing = self.lib.filed("enhanced", FROM_A_SITE, "scene two_topaz.mp4")

        said = self._delete(playing)

        assert said == {"deleted": 0}
        assert playing.is_file()

    def test_a_video_already_gone_is_counted_as_nothing(self):
        said = self._delete(self.lib.items / "trash" / FROM_A_SITE / "scene three_topaz.mp4")

        assert said == {"deleted": 0}

    def test_only_the_videos_it_was_named_go(self):
        named = self.lib.filed("trash", FROM_A_SITE, "scene four_topaz.mp4")
        other = self.lib.filed("trash", FROM_A_SITE, "scene five_topaz.mp4")

        self._delete(named)

        assert not named.exists()
        assert other.is_file()


if __name__ == "__main__":
    unittest.main()
