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
