from __future__ import annotations

import json
import unittest
from pathlib import Path

import pytest
from app_support import library_layout

from tests.temp_helpers import override_config
from util import script_library


class TestTrim(unittest.TestCase):
    def test_keeps_actions_inside_the_window_rebased_to_zero(self):
        script = {
            "actions": [
                {"at": 5_000, "pos": 10},
                {"at": 10_000, "pos": 20},
                {"at": 11_000, "pos": 80},
                {"at": 12_000, "pos": 30},
                {"at": 20_000, "pos": 90},
            ],
        }

        trimmed = script_library.trim(script, start_seconds=10.0, duration_seconds=2.0)

        assert trimmed["actions"] == [{"at": 0, "pos": 20}, {"at": 1000, "pos": 80}, {"at": 2000, "pos": 30}]

    def test_a_cut_starts_where_the_scene_had_the_device(self):
        script = {
            "actions": [
                {"at": 9_400, "pos": 15},
                {"at": 10_500, "pos": 80},
                {"at": 11_000, "pos": 30},
            ],
        }

        trimmed = script_library.trim(script, start_seconds=10.0, duration_seconds=2.0)

        assert trimmed["actions"] == [{"at": 0, "pos": 15}, {"at": 500, "pos": 80}, {"at": 1000, "pos": 30}], "without it the device lurches at the clip's first motion"

    def test_keeps_the_scene_fields_but_redates_the_duration_to_the_clip(self):
        script = {
            "actions": [{"at": 10_000, "pos": 20}],
            "inverted": False,
            "range": 90,
            "version": "1.0",
            "metadata": {"creator": "someone", "type": "basic", "duration": 1402},
        }

        trimmed = script_library.trim(script, start_seconds=10.0, duration_seconds=126.5)

        assert not trimmed["inverted"]
        assert trimmed["range"] == 90
        assert trimmed["version"] == "1.0"
        assert trimmed["metadata"]["creator"] == "someone"
        assert trimmed["metadata"]["type"] == "basic"
        assert trimmed["metadata"]["duration"] == 126
        assert script["metadata"]["duration"] == 1402, "must not mutate the scene's script"

    def test_drops_annotations_whose_times_belong_to_the_scene(self):
        script = {
            "actions": [{"at": 10_000, "pos": 20}],
            "metadata": {
                "bookmarks": [{"name": "", "time": "00:25:54.503"}],
                "chapters": [{"name": "Beta", "startTime": "00:06:28.266", "endTime": "00:14:58.666"}],
                "title": "kept",
            },
        }

        trimmed = script_library.trim(script, start_seconds=10.0, duration_seconds=2.0)

        assert trimmed["metadata"]["bookmarks"] == []
        assert trimmed["metadata"]["chapters"] == []
        assert trimmed["metadata"]["title"] == "kept"


class TestPlace(unittest.TestCase):
    def test_places_the_clips_actions_and_invents_none(self):
        script = {"actions": [{"at": 500, "pos": 80}, {"at": 0, "pos": 15}]}

        placed = script_library.place(script, start_seconds=10.0, duration_seconds=126.5)

        assert placed["actions"] == [{"at": 10_000, "pos": 15}, {"at": 10_500, "pos": 80}], "a stretch nobody scripted leaves the device still"

    def test_redates_the_duration_and_drops_annotations_to_the_scene(self):
        script = {
            "actions": [],
            "metadata": {"duration": 3, "bookmarks": [{"name": "", "time": "00:00:01.000"}], "title": "kept"},
        }

        placed = script_library.place(script, start_seconds=10.0, duration_seconds=1402.9)

        assert placed["metadata"] == {"duration": 1402, "bookmarks": [], "title": "kept"}
        assert script["metadata"]["duration"] == 3, "must not mutate the clip's script"


class TestStampingAScript:
    def test_the_script_given_is_not_written_on(self):
        script = {"actions": [], "metadata": {"title": "scene one"}}

        script_library.stamped_in_its_own_metadata(script, "trim")

        assert script == {"actions": [], "metadata": {"title": "scene one"}}

    def test_a_script_with_no_metadata_gets_the_stamp_alone(self):
        stamped = script_library.stamped_in_its_own_metadata({"actions": []}, "trim")

        assert list(stamped["metadata"]["provenance"]) == ["trim"]


PLACE = "videos/2D/landscape/AI/origenerator/a_workflow"


@pytest.fixture
def library(tmp_path):
    with override_config(FILING=library_layout.Filing(tmp_path, reorganized=True)):
        yield tmp_path


def _script(library: Path) -> Path:
    return library / "funscripts/non_trash" / PLACE / "video one.funscript"


def _record_of_the_original(library: Path) -> Path:
    return library / "metadata/originals" / PLACE / "video one.json"


def test_a_generated_funscript_is_marked_in_the_record_of_the_video_it_is_for(library):
    record = _record_of_the_original(library)
    record.parent.mkdir(parents=True)
    record.write_text(json.dumps({"provider": "example"}), encoding="utf-8")

    script_library.mark_generated(_script(library))

    assert json.loads(record.read_text(encoding="utf-8")) == {"provider": "example", "funscript_generated": True}
    assert script_library.is_marked_generated(_script(library))


def test_a_funscript_nothing_marked_is_not_generated(library):
    assert not script_library.is_marked_generated(_script(library))


def test_dropping_the_mark_leaves_the_rest_of_the_record(library):
    script_library.mark_generated(_script(library))
    record = _record_of_the_original(library)
    record.write_text(json.dumps({"provider": "example", "funscript_generated": True}), encoding="utf-8")

    script_library.drop_mark(_script(library))

    assert json.loads(record.read_text(encoding="utf-8")) == {"provider": "example"}
    assert not script_library.is_marked_generated(_script(library))


def test_the_mark_of_a_funscript_in_the_trash_is_in_the_record_trashed_with_its_video(library):
    trashed = library / "funscripts/trash" / PLACE / "video one.funscript"
    record = library / "metadata/trash" / PLACE / "video one.json"
    record.parent.mkdir(parents=True)
    record.write_text(json.dumps({"funscript_generated": True, "trashed_from": "originals"}), encoding="utf-8")

    assert script_library.is_marked_generated(trashed)


NON_AI_PLACE = "videos/2D/landscape/non_AI/full/a_studio"


def _item(library: Path, stage: str, name: str) -> Path:
    item = library / "items" / stage / NON_AI_PLACE / name
    item.parent.mkdir(parents=True, exist_ok=True)
    item.write_bytes(b"")
    return item


def _non_ai_script(library: Path, stage: str = "non_trash", name: str = "video two.funscript") -> Path:
    return library / "funscripts" / stage / NON_AI_PLACE / name


def _marked_records(library: Path) -> list[str]:
    records = library / "metadata"
    return [record.relative_to(records).as_posix() for record in sorted(records.rglob("*.json"))
            if json.loads(record.read_text(encoding="utf-8")).get("funscript_generated")]


def test_the_mark_of_a_video_kept_only_as_its_enhanced_copy_is_in_that_copys_record(library):
    _item(library, "enhanced", "video two_apo8_iris2.mp4")

    script_library.mark_generated(_non_ai_script(library))

    assert _marked_records(library) == [f"enhanced/{NON_AI_PLACE}/video two_apo8_iris2.json"]
    assert script_library.is_marked_generated(_non_ai_script(library))


def test_the_mark_of_a_trashed_video_kept_only_as_its_enhanced_copy_is_in_that_copys_record(library):
    _item(library, "trash", "video two_apo8_iris2.mp4")

    script_library.mark_generated(_non_ai_script(library, stage="trash"))

    assert _marked_records(library) == [f"trash/{NON_AI_PLACE}/video two_apo8_iris2.json"]


def test_a_marked_funscript_someone_replaced_afterwards_is_no_longer_marked(library):
    script = _script(library)
    script.parent.mkdir(parents=True)
    script.write_text('{"actions": [], "metadata": {"creator": "GoblinScript"}}', encoding="utf-8")
    script_library.mark_generated(script)

    script.write_text('{"actions": [], "metadata": {"creator": "a person"}}', encoding="utf-8")

    assert not script_library.is_marked_generated(script)


def test_a_video_and_its_enhanced_version_share_the_funscript_kept_outside_the_stages(library):
    filed = Path("videos/2D/portrait/non_AI/full/other")
    assert [script_library.script_path_for_video(library / "items" / stage / filed / name)
            for stage, name in (("originals", "scene one.mp4"), ("enhanced", "scene one_apo8_iris2.mp4"))] == \
        [library / "funscripts" / "non_trash" / filed / "scene one.funscript"] * 2


def test_a_video_outside_the_library_has_no_script_here(library):
    with pytest.raises(ValueError, match="not in the video library"):
        script_library.script_path_for_video(Path("C:/archive/an original keeping its own script beside it.mkv"))


def _written(script: Path) -> Path:
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("{}", encoding="utf-8")
    return script


def test_a_copied_script_keeps_the_mark_its_original_had(library):
    _item(library, "originals", "video two.mp4")
    _item(library, "originals", "video three.mp4")
    original = _written(_non_ai_script(library))
    script_library.mark_generated(original)
    copy = _non_ai_script(library, name="video three.funscript")

    script_library.copy_script(original, copy)

    assert script_library.is_marked_generated(copy)


def test_a_copy_of_a_script_a_person_wrote_is_not_marked(library):
    _item(library, "originals", "video two.mp4")
    _item(library, "originals", "video three.mp4")
    copy = _non_ai_script(library, name="video three.funscript")

    script_library.copy_script(_written(_non_ai_script(library)), copy)

    assert not script_library.is_marked_generated(copy)


def test_deleting_a_script_deletes_its_mark_too(library):
    _item(library, "originals", "video two.mp4")
    script = _written(_non_ai_script(library))
    script_library.mark_generated(script)

    script_library.delete_script(script)

    assert not script_library.is_marked_generated(script)
