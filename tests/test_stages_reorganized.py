from __future__ import annotations

from unittest.mock import patch

import pytest
from app_support import library_layout

import evolver
from tests.gallery_fakes import FakeGallery
from tests.temp_helpers import make_video, override_config

STAGES_THAT_ONLY_READ_VIDEOS_AND_WRITE_RECORDS = (
    "watch_weights", "video_types", "provenance", "clip_scripts", "scene_scripts")
FULL = "videos/2D/landscape/non_AI/full/other"


@pytest.mark.parametrize("key", STAGES_THAT_ONLY_READ_VIDEOS_AND_WRITE_RECORDS)
def test_the_stage_runs_on_a_reorganized_library_and_writes_only_records_that_mirror_its_items(key, tmp_path):
    filing = library_layout.Filing(tmp_path, reorganized=True)
    gone = tmp_path / "a folder of the library as it was"
    videos = [make_video(tmp_path / "items/originals" / FULL / "video one.mp4"),
              make_video(tmp_path / "items/enhanced" / FULL / "video one_apo8_iris2.mp4"),
              make_video(tmp_path / "items/originals/videos/2D/portrait/non_AI/clips/other/video two.mp4"),
              make_video(tmp_path / "items/originals/videos/2D/portrait/AI/origenerator/a_workflow/made_00001.mp4")]
    records_they_may_have = {filing.record_of(video) for video in videos}
    with override_config(FILING=filing, VIDEO_LIBRARY_DIR=filing.items, VIDEO_SEARCH_ROOT=tmp_path,
                         METADATA_DIR=filing.records, NON_AI_DIR=gone, SORTED_DIR=gone, INBOX_DIR=gone,
                         GENAU_DIR=gone, ORIGENERATOR_VIDEOS_DIR=gone, ORIGENERATOR_SCRIPTS_DIR=gone,
                         ORIGENERATOR_DB_PATH=gone / "gallery.db", SCRIPT_LIBRARY_DIR=gone, AI_DIR=gone,
                         FUN_TIME_WATCH_STATS_FILE=gone / "watch_stats.json", WARM_GUN_JOURNAL_DIRS=()), \
            patch("tasks.watch_weights.GalleryRecords", FakeGallery):
        result = next(stage for stage in evolver.STAGES if stage.key == key).run(evolver.ThisRun())

    written = {path for path in tmp_path.rglob("*") if path.is_file()} - set(videos)
    assert result.ok
    assert written <= records_they_may_have
