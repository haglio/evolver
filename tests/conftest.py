from __future__ import annotations

from pathlib import Path

import pytest
from app_support import site_chrome, testing
from shared_ui.preview import Preview

import config
import gui.app
import util.preview
from tasks import origenerator_commands
from tests import gui_support  # noqa: F401  -- builds the shared QApplication
from util import alert, origenerator_gallery, run_lock


@pytest.fixture(autouse=True)
def _no_test_reads_a_page_on_his_signed_in_chrome(monkeypatch, tmp_path):
    monkeypatch.setattr(site_chrome, "the_computers_haglio_folder", lambda: tmp_path / "haglio")


@pytest.fixture(autouse=True)
def _no_session_of_his_is_live_unless_a_test_says_so():
    with testing.no_session_live():
        yield


@pytest.fixture(autouse=True)
def _a_preview_names_itself_without_reading_his_claude_sessions(monkeypatch):
    monkeypatch.setattr(util.preview, "preview_of",
                        lambda checkout: Preview(feature=None) if (checkout / ".git").is_file() else None)


@pytest.fixture(autouse=True)
def _a_restart_never_starts_a_real_evolver(monkeypatch):
    monkeypatch.setattr(gui.app.production_update, "start_again_after", lambda pid, launcher: None)


def _his_gallery_is_never_handed_a_test_s_records(*args, **options):
    raise AssertionError(f"a test reached Origenerator's real gallery: {args}")


@pytest.fixture(autouse=True)
def _a_test_hands_nothing_to_the_real_gallery(monkeypatch):
    monkeypatch.setattr(origenerator_commands, "run_process_tree",
                        _his_gallery_is_never_handed_a_test_s_records)



_HIS_GALLERY = Path(config.ORIGENERATOR_DB_PATH).resolve()
_read_the_gallery = origenerator_gallery.rows


def _anything_but_his_gallery(columns, *, optional=(), db_path=None):
    if Path(config.ORIGENERATOR_DB_PATH if db_path is None else db_path).resolve() == _HIS_GALLERY:
        raise AssertionError("a test reached Origenerator's real gallery; give it one of its own")
    return _read_the_gallery(columns, optional=optional, db_path=db_path)


@pytest.fixture(autouse=True)
def _records_are_staged_in_the_test_s_own_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "SCRAPED_RECORDS_FILE", tmp_path / "scraped_records.json")
    monkeypatch.setattr(alert, "ERRORS_SHOWN_FILE", tmp_path / "errors_shown.json")


@pytest.fixture(autouse=True)
def _nobody_holds_the_turn_unless_a_test_says_so(monkeypatch, tmp_path):
    monkeypatch.setattr(run_lock, "THE_PIPELINES_LOCK", tmp_path / "evolver/pipeline.lock")


@pytest.fixture(autouse=True)
def _an_unfinished_encode_is_written_in_the_test_s_own_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "AI_UNFINISHED_ENCODES_DIR", tmp_path / "unfinished/ai")
    monkeypatch.setattr(config, "NONAI_UNFINISHED_ENCODES_DIR", tmp_path / "unfinished/non_ai")


@pytest.fixture(autouse=True)
def _a_test_reads_no_real_gallery(monkeypatch):
    monkeypatch.setattr(origenerator_gallery, "rows", _anything_but_his_gallery)
