from __future__ import annotations

import ast
import json
import sqlite3
import unittest
from fractions import Fraction
from pathlib import Path

import pytest
from app_support import gallery_rows

from tests.gallery_fakes import a_gallery_of, kept_at
from tests.product_sources import PROJECT_ROOT, product_sources
from tests.temp_helpers import override_config, workspace_temp_dir
from util import origenerator_gallery


class TestTheRateOrigeneratorsVideosAreGeneratedAt(unittest.TestCase):
    def test_is_read_from_the_document_its_checkout_publishes(self):
        assert _generated_fps_published_in(json.dumps({"generated_fps": 16.0})) == Fraction(16)

    def test_is_unknown_with_no_origenerator_beside_this_one(self):
        with workspace_temp_dir() as root:
            assert origenerator_gallery.generated_fps(root / "origenerator") is None

    def test_is_unknown_to_a_document_written_before_origenerator_published_it(self):
        assert _generated_fps_published_in('{"table": "generations"}') is None

    def test_is_unknown_to_a_document_that_cannot_be_read_as_a_rate(self):
        for document in ("{not json", "[]", '{"generated_fps": "sixteen"}',
                         '{"generated_fps": 0}'):
            with self.subTest(document=document):
                assert _generated_fps_published_in(document) is None

    def test_of_a_video_is_the_rate_of_the_workflow_that_made_it(self):
        with workspace_temp_dir() as root:
            video = root / "made" / "a woman waves.mp4"
            assert _generated_fps_of(root, video, "made_at_24") == Fraction(24)

    def test_of_a_video_whose_workflow_published_no_rate_of_its_own_is_the_rate_of_all_of_them(self):
        with workspace_temp_dir() as root:
            video = root / "made" / "a woman waves.mp4"
            assert _generated_fps_of(root, video, "made_before_rates_were_per_workflow") == Fraction(16)

    def test_of_a_video_the_gallery_does_not_hold_is_the_rate_of_all_of_them(self):
        with workspace_temp_dir() as root:
            assert _generated_fps_of(root, root / "elsewhere.mp4", "made_at_24") == Fraction(16)


def _generated_fps_of(root: Path, video: Path, workflow: str) -> Fraction | None:
    checkout = root / "origenerator"
    checkout.mkdir()
    (checkout / gallery_rows.CONTRACT_FILE).write_text(json.dumps(
        {"generated_fps": 16.0, "generated_fps_by_workflow": {"made_at_24": 24.0}}), encoding="utf-8")
    db = root / "gallery.db"
    a_gallery_of(db, [kept_at("made-1", root / "made" / "a woman waves.mp4", workflow_name=workflow)])
    with override_config(ORIGENERATOR_DB_PATH=db):
        return origenerator_gallery.generated_fps(checkout, video)


_READS_PCLOUDS_OWN_DATABASE = frozenset({"tasks/pcloud_place.py", "tasks/pcloud_stuck.py"})


def _connects_to_sqlite(node: ast.AST) -> bool:
    if isinstance(node, ast.ImportFrom):
        return node.module == "sqlite3" and any(alias.name == "connect" for alias in node.names)
    return (isinstance(node, ast.Attribute) and node.attr == "connect"
            and isinstance(node.value, ast.Name) and node.value.id == "sqlite3")


class TestTheGalleryDatabase(unittest.TestCase):
    @pytest.mark.repo_check
    def test_nothing_here_connects_to_sqlite_the_gallery_is_read_through_app_support(self):
        opening = [
            f"{name}:{node.lineno}" for name in product_sources(PROJECT_ROOT)
            if name not in _READS_PCLOUDS_OWN_DATABASE
            for node in ast.walk(ast.parse(Path(PROJECT_ROOT, name).read_text(encoding="utf-8")))
            if _connects_to_sqlite(node)]

        assert opening == []

    def test_the_rows_come_from_the_gallery_the_settings_name_at_the_time_of_reading(self):
        with workspace_temp_dir() as root:
            db_path = _gallery_with_columns(root, "output_files", [('[{"filename": "a.mp4"}]',)])

            with override_config(ORIGENERATOR_DB_PATH=db_path):
                found = origenerator_gallery.rows(("output_files",), optional=("remade_at",))

        assert found == [{"output_files": '[{"filename": "a.mp4"}]'}]


def _gallery_with_columns(root, column: str, values: list[tuple]):
    db_path = root / "gallery.db"
    connection = sqlite3.connect(db_path)
    connection.execute(f"CREATE TABLE generations ({column} TEXT)")
    connection.executemany("INSERT INTO generations VALUES (?)", values)
    connection.commit()
    connection.close()
    return db_path


def _generated_fps_published_in(document: str) -> Fraction | None:
    with workspace_temp_dir() as checkout:
        (checkout / gallery_rows.CONTRACT_FILE).write_text(document, encoding="utf-8")
        return origenerator_gallery.generated_fps(checkout)


_FABRICATED = {"video": "made-up:", "image_to_video": "made-up image:",
               "text_to_video": "made-up words:", "image": "made-up still:"}


def _flick_workflows_published_in(document: str) -> frozenset[str]:
    with workspace_temp_dir() as checkout:
        (checkout / gallery_rows.CONTRACT_FILE).write_text(document, encoding="utf-8")
        return origenerator_gallery.flick_workflows(checkout)


class TestTheWorkflowsThatMakeGenauFlicks(unittest.TestCase):
    def test_are_the_ones_the_document_its_checkout_publishes_calls_flick(self):
        document = json.dumps({origenerator_gallery.ITEM_TYPE_BY_WORKFLOW: {
            "made-up still": "image", "made-up motion": "video", "made-up loop": "flick",
            "made-up other loop": "flick"}})

        assert _flick_workflows_published_in(document) == {"made-up loop", "made-up other loop"}

    def test_are_none_with_no_origenerator_beside_this_one(self):
        with workspace_temp_dir() as root:
            assert origenerator_gallery.flick_workflows(root / "origenerator") == frozenset()

    def test_are_none_to_a_document_written_before_origenerator_published_them(self):
        for document in ('{"table": "generations"}', "{not json", "[]",
                         json.dumps({origenerator_gallery.ITEM_TYPE_BY_WORKFLOW: ["made-up loop"]})):
            with self.subTest(document=document):
                assert _flick_workflows_published_in(document) == frozenset()


class TestHowASiteMadeAVideoIsReadFromOrigeneratorsWorkflowName(unittest.TestCase):
    def test_the_prefixes_are_read_from_the_document_its_checkout_publishes(self):
        with workspace_temp_dir() as checkout:
            (checkout / gallery_rows.CONTRACT_FILE).write_text(
                json.dumps({origenerator_gallery.WORKFLOW_PREFIXES: _FABRICATED}), encoding="utf-8")

            prefixes = origenerator_gallery.workflow_prefixes(checkout)

        assert (prefixes.made_from_words, prefixes.made_from_an_image) == (
            "made-up words:", "made-up image:")

    def test_an_origenerator_that_publishes_none_says_nothing_about_how_a_video_was_made(self):
        with workspace_temp_dir() as checkout:
            (checkout / gallery_rows.CONTRACT_FILE).write_text("{}", encoding="utf-8")

            assert origenerator_gallery.workflow_prefixes(checkout) is None

    def test_a_row_is_read_by_the_prefixes_published_and_not_by_any_spelled_here(self):
        with workspace_temp_dir() as root:
            checkout = root / "origenerator"
            checkout.mkdir()
            (checkout / gallery_rows.CONTRACT_FILE).write_text(
                json.dumps({origenerator_gallery.WORKFLOW_PREFIXES: _FABRICATED}), encoding="utf-8")
            video = root / "kino" / "2D" / "AI" / "landscape" / "a-site" / "clip_topaz.mp4"
            db = root / "gallery.db"
            a_gallery_of(db, [kept_at("outside-1", video, workflow_name="made-up words:a-site")])

            with override_config(ORIGENERATOR_PROJECT_DIR=checkout, ORIGENERATOR_DB_PATH=db):
                assert origenerator_gallery.made_from_words_alone(video) is True


if __name__ == "__main__":
    unittest.main()
