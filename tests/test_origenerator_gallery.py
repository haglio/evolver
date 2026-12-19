from __future__ import annotations

import ast
import json
import sqlite3
import unittest
from pathlib import Path

import pytest
from app_support import gallery_rows

from tests.product_sources import PROJECT_ROOT, product_sources
from tests.temp_helpers import override_config, workspace_temp_dir
from util import origenerator_gallery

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
                found = origenerator_gallery.rows(("output_files",), optional=("evolver_upscale",))

        assert found == [{"output_files": '[{"filename": "a.mp4"}]'}]


def _gallery_with_columns(root, column: str, values: list[tuple]):
    db_path = root / "gallery.db"
    connection = sqlite3.connect(db_path)
    connection.execute(f"CREATE TABLE generations ({column} TEXT)")
    connection.executemany("INSERT INTO generations VALUES (?)", values)
    connection.commit()
    connection.close()
    return db_path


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


if __name__ == "__main__":
    unittest.main()
