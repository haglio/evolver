from __future__ import annotations

import json
from pathlib import Path

import pytest
from app_support import library_layout

from tests.temp_helpers import override_config
from util import script_library

PLACE = "videos/2D/landscape/AI/origenerator/a_workflow"


@pytest.fixture
def library(tmp_path):
    with override_config(FILING=library_layout.Filing(tmp_path, reorganized=True),
                         GENERATED_SCRIPTS_DIR=tmp_path / "marks"):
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
    assert not (library / "marks").exists()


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


def _non_ai_script(library: Path, stage: str = "non_trash") -> Path:
    return library / "funscripts" / stage / NON_AI_PLACE / "video two.funscript"


def _record(library: Path, stage: str, name: str) -> Path:
    return library / "metadata" / stage / NON_AI_PLACE / name


def test_the_mark_of_a_video_kept_only_as_its_enhanced_copy_is_in_that_copys_record(library):
    _item(library, "enhanced", "video two_apo8_iris2.mp4")

    script_library.mark_generated(_non_ai_script(library))

    assert json.loads(_record(library, "enhanced", "video two_apo8_iris2.json").read_text(encoding="utf-8")) == {
        "funscript_generated": True}
    assert not _record(library, "originals", "video two.json").exists()
    assert script_library.is_marked_generated(_non_ai_script(library))


def test_the_mark_of_a_video_whose_every_version_is_in_the_trash_is_in_the_trashed_versions_record(library):
    _item(library, "trash", "video two_apo8_iris2.mp4")

    script_library.mark_generated(_non_ai_script(library, "trash"))

    assert json.loads(_record(library, "trash", "video two_apo8_iris2.json").read_text(encoding="utf-8")) == {
        "funscript_generated": True}


def test_a_mark_carried_between_two_funscripts_of_one_video_stays_in_its_record(library):
    _item(library, "enhanced", "video two_apo8_iris2.mp4")
    misnamed = library / "funscripts/non_trash" / NON_AI_PLACE / "video two_apo8_iris2.funscript"
    script_library.mark_generated(misnamed)

    script_library.carry_mark(misnamed, _non_ai_script(library))

    assert script_library.is_marked_generated(_non_ai_script(library))


def _moved(library: Path) -> int:
    return script_library.move_marks_out_of_records_of_no_item(library_layout.Filing(library, reorganized=True))


def _orphan(library: Path, stage: str, held: dict) -> Path:
    record = _record(library, stage, "video two.json")
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps(held), encoding="utf-8")
    return record


def test_a_mark_left_in_the_record_of_no_item_moves_to_the_record_of_the_version_that_exists(library):
    _item(library, "enhanced", "video two_apo8_iris2.mp4")
    orphan = _orphan(library, "originals", {"funscript_generated": True})

    assert _moved(library) == 1

    assert not orphan.exists()
    assert json.loads(_record(library, "enhanced", "video two_apo8_iris2.json").read_text(encoding="utf-8")) == {
        "funscript_generated": True}


def test_moving_the_marks_a_second_time_moves_nothing(library):
    _item(library, "enhanced", "video two_apo8_iris2.mp4")
    _orphan(library, "originals", {"funscript_generated": True})
    _moved(library)

    assert _moved(library) == 0


def test_a_record_of_no_item_keeps_what_it_holds_besides_the_mark(library):
    _item(library, "enhanced", "video two_apo8_iris2.mp4")
    orphan = _orphan(library, "originals", {"funscript_generated": True, "provider": "example"})

    _moved(library)

    assert json.loads(orphan.read_text(encoding="utf-8")) == {"provider": "example"}


def test_a_mark_in_the_trash_for_an_item_among_the_originals_moves_to_the_originals_record(library):
    _item(library, "originals", "video two_enh.mp4")
    orphan = _orphan(library, "trash", {"funscript_generated": True})

    assert _moved(library) == 1

    assert not orphan.exists()
    assert json.loads(_record(library, "originals", "video two_enh.json").read_text(encoding="utf-8")) == {
        "funscript_generated": True}


def test_the_mark_of_a_video_no_version_of_which_exists_stays_where_it_is(library):
    orphan = _orphan(library, "originals", {"funscript_generated": True})

    assert _moved(library) == 0

    assert json.loads(orphan.read_text(encoding="utf-8")) == {"funscript_generated": True}


def test_the_record_of_an_item_that_exists_is_left_alone(library):
    _item(library, "originals", "video two.mp4")
    _item(library, "enhanced", "video two_apo8_iris2.mp4")
    record = _orphan(library, "originals", {"funscript_generated": True})

    assert _moved(library) == 0

    assert json.loads(record.read_text(encoding="utf-8")) == {"funscript_generated": True}
    assert not _record(library, "enhanced", "video two_apo8_iris2.json").exists()


def test_a_record_outside_every_place_is_passed_over(library):
    loose = library / "metadata/originals/videos/loose.json"
    loose.parent.mkdir(parents=True)
    loose.write_text(json.dumps({"funscript_generated": True}), encoding="utf-8")

    assert _moved(library) == 0
