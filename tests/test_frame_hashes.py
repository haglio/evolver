from __future__ import annotations

import ast
import subprocess
from pathlib import Path
from unittest.mock import patch

import numpy as np
from app_support.black_margins import ShownPart

from tests.product_sources import PROJECT_ROOT
from util import frame_hashes as fh
from util.frame_hashes import (
    SAMPLE_HEIGHT,
    SAMPLE_WIDTH,
    align,
    cut_from,
    frame_hashes,
)


def _hashes(n: int, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.integers(0, 2**64, size=n, dtype=np.uint64)


class TestFrameHashes:
    def test_a_dimmer_copy_of_a_frame_hashes_the_same(self):
        rng = np.random.default_rng(3)
        frames = rng.integers(40, 200, size=(5, SAMPLE_HEIGHT, SAMPLE_WIDTH), dtype=np.uint8)

        assert list(frame_hashes(frames - 20)) == list(frame_hashes(frames))

    def test_a_video_ffmpeg_could_not_read_hashes_to_nothing(self):
        nothing = np.empty((0, SAMPLE_HEIGHT, SAMPLE_WIDTH), dtype=np.uint8)

        assert len(frame_hashes(nothing)) == 0
        assert align(frame_hashes(nothing), _hashes(400), fps=8.0) is None

    def test_different_frames_hash_differently(self):
        rng = np.random.default_rng(4)
        frames = rng.integers(0, 256, size=(20, SAMPLE_HEIGHT, SAMPLE_WIDTH), dtype=np.uint8)

        assert len(set(frame_hashes(frames).tolist())) == 20


class TestSampleFrames:
    def _filters(self, crop) -> str:
        seen: dict[str, list[str]] = {}

        class _Finished:
            stdout = b""
            stderr = b""

        with patch.object(fh, "shown_part_of", lambda video: crop), \
             patch.object(fh.subprocess, "run",
                          lambda command, **kwargs: seen.update(command=command) or _Finished()):
            fh.sample_frames(Path("scene.mp4"), 8.0)
        command = seen["command"]
        return command[command.index("-vf") + 1]

    def test_the_bars_come_off_before_the_frame_is_scaled_down(self):
        assert self._filters(ShownPart(1440, 1080, 240, 0)) == (
            f"fps=8.0,crop=1440:1080:240:0,scale={SAMPLE_WIDTH}:{SAMPLE_HEIGHT}:flags=area"
        )

    def test_a_video_with_no_bars_is_scaled_whole(self):
        assert self._filters(None) == (
            f"fps=8.0,scale={SAMPLE_WIDTH}:{SAMPLE_HEIGHT}:flags=area"
        )

    def _decoded(self, run):
        with patch.object(fh, "shown_part_of", lambda video: None), \
             patch.object(fh.subprocess, "run", run), \
             patch.object(fh.log, "warning") as warning:
            frames = fh.sample_frames(Path("scene.mp4"), 8.0)
        return frames, warning

    def test_ffmpeg_decodes_below_normal_priority(self):
        seen = {}

        class _Finished:
            stdout = b""
            stderr = b""

        self._decoded(lambda command, **kwargs: seen.update(kwargs) or _Finished())

        assert seen["creationflags"] & subprocess.BELOW_NORMAL_PRIORITY_CLASS, "whatever he is doing comes first"

    def test_an_unreadable_file_gives_no_frames(self):
        def refuses(command, **kwargs):
            raise subprocess.CalledProcessError(1, command, stderr=b"invalid data")

        frames, _warning = self._decoded(refuses)

        assert len(frames) == 0, "that one video matches nothing instead of stopping the batch"

    def test_a_damaged_decode_logs_none_of_ffmpegs_complaints(self):
        class _DecodedWhileComplaining:
            stdout = bytes(SAMPLE_HEIGHT * SAMPLE_WIDTH)
            stderr = b"corrupt macroblock"

        frames, warning = self._decoded(lambda command, **kwargs: _DecodedWhileComplaining())

        assert len(frames) == 1
        assert warning.call_count == 0, "a batch over hundreds of videos would bury the log"


class TestWhatItKnows:
    def test_it_imports_none_of_the_library_modules(self):
        tree = ast.parse((PROJECT_ROOT / "util" / "frame_hashes.py").read_text(encoding="utf-8"))
        imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import)
                    for alias in node.names}
        imported |= {f"{node.module}.{alias.name}" for node in ast.walk(tree)
                     if isinstance(node, ast.ImportFrom) for alias in node.names}

        assert {name for name in imported
                if name.split(".")[0] == "config"
                or name.startswith(("util.sidecar", "util.library_records", "util.media_files"))} == set(), (
            "it takes paths and returns numbers; tasks/clip_match.py walks the library")


class TestFramesAt:
    def _commands(self, seconds: list[float]) -> list[list[str]]:
        commands: list[list[str]] = []

        class _Finished:
            stdout = bytes(SAMPLE_HEIGHT * SAMPLE_WIDTH)

        with patch.object(fh, "shown_part_of", lambda video: ShownPart(1440, 1080, 240, 0)), \
             patch.object(fh.subprocess, "run",
                          lambda command, **kwargs: commands.append(command) or _Finished()):
            frames = fh.frames_at(Path("scene.mp4"), seconds)
        assert frames.shape == (len(seconds), SAMPLE_HEIGHT, SAMPLE_WIDTH)
        return commands

    def test_each_moment_is_one_frame_read_after_seeking_to_it(self):
        commands = self._commands([12.5, 40.0])

        assert [command[command.index("-ss") + 1] for command in commands] == ["12.500", "40.000"]
        for command in commands:
            assert command.index("-ss") < command.index("-i")
            assert command[command.index("-frames:v") + 1] == "1"

    def test_the_bars_come_off_a_moment_as_they_do_a_run_of_frames(self):
        (command,) = self._commands([12.5])

        assert command[command.index("-vf") + 1] == (
            f"crop=1440:1080:240:0,scale={SAMPLE_WIDTH}:{SAMPLE_HEIGHT}:flags=area"
        )

    def test_a_moment_ffmpeg_cannot_read_is_left_out(self):
        class _Nothing:
            stdout = b""

        with patch.object(fh, "shown_part_of", lambda video: None), \
             patch.object(fh.subprocess, "run", lambda command, **kwargs: _Nothing()):
            assert len(fh.frames_at(Path("scene.mp4"), [1.0, 2.0])) == 0


class TestAlign:
    def test_bars_stop_a_clip_aligning_with_the_scene_it_came_from(self):
        rng = np.random.default_rng(21)
        scene = rng.integers(40, 220, size=(60, SAMPLE_HEIGHT, SAMPLE_WIDTH), dtype=np.uint8)
        excerpt = scene[20:50]
        narrow = np.linspace(0, SAMPLE_WIDTH - 1, SAMPLE_WIDTH - 8).round().astype(int)
        pillarboxed = np.zeros_like(excerpt)
        pillarboxed[:, :, 4:-4] = excerpt[:, :, narrow]

        assert align(frame_hashes(excerpt), frame_hashes(scene), fps=8.0) is not None
        assert align(frame_hashes(pillarboxed), frame_hashes(scene), fps=8.0) is None

    def test_finds_where_the_excerpt_sits(self):
        scene = _hashes(400)
        clip = scene[120:160]

        found = align(clip, scene, fps=8.0)

        assert found is not None
        assert found.offset == 15.0

    def test_an_excerpt_a_few_bits_off_still_aligns(self):
        scene = _hashes(400)
        clip = scene[120:160] ^ np.uint64(0b1011)

        found = align(clip, scene, fps=8.0)

        assert found is not None, "re-encoding, rescaling and upscaling nudge a frame's hash"
        assert found.offset == 15.0

    def test_a_still_moment_counts_each_clip_frame_once(self):
        scene = _hashes(400)
        still = scene[300]
        scene[300:340] = still
        clip = np.concatenate([np.full(10, still, dtype=np.uint64), _hashes(30, seed=5)])

        found = align(clip, scene, fps=8.0)

        assert found is not None
        assert found.score == 10 / 40, "one still frame matches every offset it spans"

    def test_scattered_lookalikes_never_agree_on_one_offset(self):
        clip, scene = _hashes(40, seed=1), _hashes(400, seed=2)
        for clip_frame, scene_frame in ((3, 17), (11, 250), (12, 88), (30, 301), (37, 130)):
            scene[scene_frame] = clip[clip_frame]

        assert align(clip, scene, fps=8.0) is None, "unrelated frames collide often on the 72-cell hash"

    def test_an_excerpt_jittering_by_a_frame_counts_whole(self):
        scene = _hashes(400)
        clip = np.array([scene[200 + i + (i % 2)] for i in range(40)], dtype=np.uint64)

        found = align(clip, scene, fps=8.0)

        assert found is not None
        assert found.score == 1.0, "clip and scene come off different frame rates"
        assert abs(found.offset - 25.0) <= 1 / 8


class TestCutFrom:
    def test_finds_every_candidate_whose_frames_are_in_the_scene_and_where(self):
        scene = _hashes(400)
        candidates = {
            Path("wrong.mp4"): _hashes(40, seed=7),
            Path("right.mp4"): scene[200:240],
            Path("right too.mp4"): scene[80:120],
        }

        found = cut_from(scene, candidates, fps=8.0)

        assert {clip: alignment.offset for clip, alignment in found.items()} == {
            Path("right.mp4"): 25.0, Path("right too.mp4"): 10.0}

    def test_no_candidate_belongs_to_this_scene(self):
        candidates = {Path(f"{i}.mp4"): _hashes(40, seed=10 + i) for i in range(3)}

        assert cut_from(_hashes(400), candidates, fps=8.0) == {}
