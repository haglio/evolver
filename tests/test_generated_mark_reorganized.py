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


def test_carrying_the_mark_between_two_funscripts_that_share_one_record_keeps_it(library):
    _item(library, "enhanced", "video two_apo8_iris2.mp4")
    named_for_the_copy = _non_ai_script(library, name="video two_apo8_iris2.funscript")
    script_library.mark_generated(_non_ai_script(library))

    script_library.carry_mark(_non_ai_script(library), named_for_the_copy)

    assert script_library.is_marked_generated(named_for_the_copy)


def test_a_marked_funscript_someone_replaced_afterwards_is_no_longer_marked(library):
    script = _script(library)
    script.parent.mkdir(parents=True)
    script.write_text('{"actions": [], "metadata": {"creator": "GoblinScript"}}', encoding="utf-8")
    script_library.mark_generated(script)

    script.write_text('{"actions": [], "metadata": {"creator": "a person"}}', encoding="utf-8")

    assert not script_library.is_marked_generated(script)
