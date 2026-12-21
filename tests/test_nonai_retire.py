from __future__ import annotations

import inspect
import json
import unittest

from app_support import funscript, video_ids
from app_support.recorded_geometry import RECORDED_GEOMETRY

from tests.temp_helpers import (
    ORIGINAL,
    make_video,
    non_ai_enhanced,
    non_ai_originals,
    override_config,
    workspace_temp_dir,
    write_sidecar,
)
from tests.temp_helpers import (
    nonai_library_overrides as library_overrides,
)
from util import nonai_retire, script_library, sidecar


class TestRetireToAnArchive(unittest.TestCase):
    def test_archive_root_has_no_default(self):
        archive_root = inspect.signature(nonai_retire.retire_original).parameters["archive_root"]

        assert archive_root.default is inspect.Parameter.empty

    def test_an_unset_archive_leaves_the_original_where_it_is(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            source = make_video(non_ai_originals(overrides) / "lagoon" / "Lee-Poe.mp4")

            with override_config(**overrides):
                nonai_retire.retire_original(source, archive_root=None)

            assert source.exists()

    def test_the_original_lands_in_the_archive_where_it_was_filed(self):
        with workspace_temp_dir() as root:
            archive = root / "archive"
            overrides = library_overrides(root)
            source = make_video(non_ai_originals(overrides) / "lagoon" / "Lee-Poe.mp4")

            with override_config(**overrides):
                nonai_retire.retire_original(source, archive_root=archive)

            assert not source.exists()
            assert (archive / ORIGINAL / "lagoon" / "Lee-Poe.mp4").exists()

    def test_the_funscript_stays_for_the_enhanced_version_that_shares_it(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            source = make_video(non_ai_originals(overrides) / "lagoon" / "Lee-Poe.mp4")

            with override_config(**overrides):
                script = script_library.script_path_for_video(source)
                funscript.write(script, {"actions": [{"at": 0, "pos": 20}]})

                nonai_retire.retire_original(source, archive_root=root / "archive")

                assert funscript.read(script) == {"actions": [{"at": 0, "pos": 20}]}

    def test_the_sidecar_goes_with_it_so_the_archive_describes_itself(self):
        with workspace_temp_dir() as root:
            archive = root / "archive"
            overrides = library_overrides(root)
            source = make_video(non_ai_originals(overrides) / "lagoon" / "Lee-Poe.mp4")

            with override_config(**overrides):
                write_sidecar(
                    sidecar.sidecar_path(source),
                    {"clip": {"compilation": "Volume One", "index": 1}},
                )

                nonai_retire.retire_original(source, archive_root=archive)

                assert not sidecar.sidecar_path(source).exists()
            archived = archive / ORIGINAL / "lagoon" / "Lee-Poe.json"
            assert json.loads(archived.read_text(encoding="utf-8"))["clip"] == {"compilation": "Volume One", "index": 1}


class TestCarryMetadata(unittest.TestCase):
    def test_the_footage_crosses_and_the_originals_own_id_stays(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)
            source = make_video(non_ai / "lagoon" / "Lee-Poe.mp4")
            out = make_video(
                non_ai_enhanced(overrides) / "lagoon"
                / "Lee-Poe_apo8_iris2.mp4"
            )

            with override_config(**overrides):
                write_sidecar(sidecar.sidecar_path(source), {
                    "id": "the-originals-id",
                    "video": {"action": "alpha"},
                    "clip": {"compilation": "Volume One", "index": 1},
                })

                assert nonai_retire.carry_metadata(source, out)
                carried = sidecar.read(sidecar.sidecar_path(out))

            assert carried["video"] == {"action": "alpha"}
            assert carried["clip"] == {"compilation": "Volume One", "index": 1}
            assert "id" not in carried

    def test_the_upscale_keeps_its_own_length_since_an_encode_runs_a_little_longer_or_shorter(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)
            source = make_video(non_ai / "lagoon" / "Lee-Poe.mp4")
            out = make_video(
                non_ai_enhanced(overrides) / "lagoon" / "Lee-Poe_apo8_iris2.mp4"
            )

            with override_config(**overrides):
                write_sidecar(sidecar.sidecar_path(source), {
                    "video": {"type": "scene", RECORDED_GEOMETRY: "landscape",
                              "duration_seconds": 600.0},
                })
                write_sidecar(sidecar.sidecar_path(out),
                              {"video": {"duration_seconds": 600.04}})

                nonai_retire.carry_metadata(source, out)
                carried = sidecar.read(sidecar.sidecar_path(out))

            assert carried["video"] == {"type": "scene", RECORDED_GEOMETRY: "landscape",
                                        "duration_seconds": 600.04}

    def test_the_upscale_keeps_its_own_id_since_it_is_another_file(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)
            source = make_video(non_ai / "lagoon" / "scene one.mp4")
            out = make_video(
                non_ai_enhanced(overrides) / "lagoon" / "scene one_apo8_iris2.mp4"
            )

            with override_config(**overrides):
                write_sidecar(sidecar.sidecar_path(source), {"video": {"action": "alpha"}})
                originals = video_ids.id_of(sidecar.sidecar_path(source))
                upscales = video_ids.id_of(sidecar.sidecar_path(out))

                nonai_retire.carry_metadata(source, out)

                assert video_ids.recorded_id(sidecar.read(sidecar.sidecar_path(out))) == upscales
            assert upscales != originals

    def test_carrying_the_same_record_twice_writes_nothing_the_second_time(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)
            source = make_video(non_ai / "lagoon" / "Lee-Poe.mp4")
            out = make_video(
                non_ai_enhanced(overrides) / "lagoon"
                / "Lee-Poe_apo8_iris2.mp4"
            )

            with override_config(**overrides):
                write_sidecar(sidecar.sidecar_path(source),
                              {"clip": {"compilation": "Volume One", "index": 1}})

                assert nonai_retire.carry_metadata(source, out)
                assert not nonai_retire.carry_metadata(source, out)

    def test_an_original_with_nothing_to_say_carries_nothing(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)
            source = make_video(non_ai / "lagoon" / "Lee-Poe.mp4")
            out = make_video(non_ai_enhanced(overrides) / "lagoon" / "Lee-Poe_iris2.mp4")

            with override_config(**overrides):
                assert not nonai_retire.carry_metadata(source, out)
                assert not sidecar.sidecar_path(out).exists()


if __name__ == "__main__":
    unittest.main()
