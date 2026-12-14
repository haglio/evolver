from __future__ import annotations

import unittest

import pytest

from gui.stage_details import SENTENCES
from tests.product_sources import PROJECT_ROOT, literals_in, product_sources
from util import geometries

_OWNER = "util/geometries.py"
_THE_DETAILS_COLUMN = "gui/stage_details.py"
_COUNTS_A_STAGE_RECORDS = {part.key for sentence in SENTENCES.values() for part in sentence.parts}


def _a_count_named_like_a_geometry(name: str, word: str) -> bool:
    return name == _THE_DETAILS_COLUMN and word in _COUNTS_A_STAGE_RECORDS

class TestTheGeometries(unittest.TestCase):
    def test_the_walk_order_is_the_two_folder_names(self):
        assert geometries.SORTED == (geometries.LANDSCAPE, geometries.PORTRAIT)

    def test_unknown_is_not_a_folder(self):
        assert geometries.UNKNOWN not in geometries.SORTED


class TestOnlyOneModuleSpellsThem(unittest.TestCase):
    @pytest.mark.repo_check
    def test_each_geometry_word_is_spelled_in_one_place(self):
        wanted = {geometries.LANDSCAPE, geometries.PORTRAIT, geometries.UNKNOWN}
        offenders = []
        for name in product_sources(PROJECT_ROOT):
            if name == _OWNER:
                continue
            offenders += [
                f"{name}:{node.lineno}" for node in literals_in(name)
                if node.value in wanted and not _a_count_named_like_a_geometry(name, node.value)
            ]

        assert offenders == [], "the geometries belong to util.geometries -- LANDSCAPE, PORTRAIT, UNKNOWN, and SORTED for the walk order"


if __name__ == "__main__":
    unittest.main()
