from __future__ import annotations

import json
import unittest
from pathlib import Path

from app_support import gallery_rows

import config
from tasks import origenerator_commands, prompt_scrape
from util import origenerator_gallery

CONTRACT = Path("origenerator") / gallery_rows.CONTRACT_FILE


def _origenerator_on_disk_beside_this_checkout() -> Path | None:
    for parent in Path(__file__).resolve().parents:
        if (parent / CONTRACT).is_file():
            return parent / CONTRACT.parent
    return None


class OrigeneratorGalleryContract(unittest.TestCase):
    def setUp(self):
        self.origenerator = _origenerator_on_disk_beside_this_checkout()
        if self.origenerator is None:
            self.skipTest(f"no {CONTRACT.as_posix()} beside this checkout")
        self.promise = json.loads(
            (self.origenerator / gallery_rows.CONTRACT_FILE).read_text(encoding="utf-8"))

    def test_the_command_for_origenerators_work_while_closed_is_read_as_it_promises_it(self):
        promised = self.promise.get(origenerator_commands.DOWNTIME)
        read = origenerator_commands.published_command(
            self.origenerator, origenerator_commands.DOWNTIME)

        assert read == (None if promised is None else tuple(promised))

    def test_the_command_that_writes_gallery_entries_is_read_as_it_promises_it(self):
        promised = self.promise.get(origenerator_commands.GALLERY_ENTRIES)
        read = origenerator_commands.published_command(
            self.origenerator, origenerator_commands.GALLERY_ENTRIES)

        assert read == (None if promised is None else tuple(promised))

    def test_the_command_that_takes_the_ai_videos_records_is_read_as_it_promises_it(self):
        promised = self.promise.get(origenerator_commands.RECORDS)
        read = origenerator_commands.published_command(
            self.origenerator, origenerator_commands.RECORDS)

        assert read == (None if promised is None else tuple(promised))

    def test_every_column_read_here_is_one_origenerator_promises(self):
        promised = {*self.promise["columns"], *self.promise["optional_columns"]}
        read = {
            *prompt_scrape.GALLERY_COLUMNS,
            origenerator_gallery.EVOLVER_UPSCALE,
            origenerator_gallery.WEB_URL,
        }

        assert read <= promised

    def test_the_database_s_path_inside_origenerator_s_checkout_is_the_one_it_publishes(self):
        relative = Path(self.promise["database_path"])

        assert config.ORIGENERATOR_PROJECT_DIR / relative == config.ORIGENERATOR_DB_PATH


if __name__ == "__main__":
    unittest.main()
