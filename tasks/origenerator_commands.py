from __future__ import annotations

import json
import logging
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from app_support.exit_codes import exit_code_said
from app_support.subprocess_utils import (
    hidden_subprocess_kwargs,
    on_its_own_installs,
    run_process_tree,
)

import config
from util import out_of_time
from util.origenerator_gallery import published
from util.stage_result import StageResult

log = logging.getLogger(__name__)

ORIGENERATOR_OPEN = "origenerator_open"
DOWNTIME = "downtime_command"
GALLERY_ENTRIES = "outside_video_entries_command"
RECORDS = "records_command"
PHONES_FILE = "phones_file_command"
_GIVEN_SECONDS = {DOWNTIME: 8 * 60, GALLERY_ENTRIES: 2 * 60, RECORDS: 2 * 60, PHONES_FILE: 2 * 60}
_LEFT_FOR_ONE_REWRITE: list[dict] = []
_UNANSWERED = (OSError, subprocess.TimeoutExpired, ValueError, KeyError, IndexError, TypeError)


@dataclass
class DowntimeResult(StageResult):
    did: str = ""
    holds_the_graphics_card: bool = False
    failed: bool = False
    unexpected_library_changes: tuple[str, ...] = ()
    origenerator_open: bool = False

    @property
    def ok(self) -> bool:
        return not self.failed

    @property
    def skip_reason(self) -> str | None:
        return ORIGENERATOR_OPEN if self.origenerator_open else None


def published_command(checkout: Path, name: str) -> tuple[str, ...] | None:
    try:
        command = tuple(str(part) for part in published(checkout)[name])
    except (KeyError, TypeError):
        return None
    return command or None


def _origenerators(checkout: Path | None) -> Path:
    return config.ORIGENERATOR_PROJECT_DIR if checkout is None else checkout


def _answer(name: str, checkout: Path | None, runner, *verb: str) -> dict | None:
    checkout = _origenerators(checkout)
    command = published_command(checkout, name)
    if command is None:
        return None
    interpreter, *arguments = command
    try:
        answered = (runner or run_process_tree)(
            [str(checkout / interpreter), *arguments, *verb], cwd=str(checkout), text=True,
            timeout=_GIVEN_SECONDS[name], env=on_its_own_installs(), **hidden_subprocess_kwargs())
    except subprocess.TimeoutExpired:
        out_of_time.note()
        raise
    said, complained = answered.stdout.strip().splitlines(), answered.stderr.strip().splitlines()
    if not said:
        raise ValueError(complained[-1] if complained else
                         f"it ended with {exit_code_said(answered.returncode)} and said nothing")
    return json.loads(said[-1])


def run_downtime(checkout: Path | None = None, *, runner=None) -> DowntimeResult:
    try:
        said = _answer(DOWNTIME, checkout, runner, "--within", str(_GIVEN_SECONDS[DOWNTIME]))
        if said is None:
            return DowntimeResult(did="Origenerator names no work for while it is closed")
        result = DowntimeResult(did=str(said["did"]),
                                holds_the_graphics_card=said["holds_the_graphics_card"] is True,
                                unexpected_library_changes=tuple(
                                    map(str, said.get("unexpected_library_changes", ()))),
                                origenerator_open=said.get("origenerator_open") is True)
    except _UNANSWERED as e:
        log.warning("Origenerator's work for while it is closed could not be asked for: %s", e)
        return DowntimeResult(failed=True)
    log.info("Origenerator, while closed: %s%s", result.did,
             "; a LoRA's training holds the graphics card" if result.holds_the_graphics_card else "")
    return result


def write_gallery_entries(checkout: Path | None = None, *, runner=None) -> bool:
    try:
        said = _answer(GALLERY_ENTRIES, checkout, runner)
        brought_in = 0 if said is None else int(said["brought_in"])
    except _UNANSWERED as e:
        log.warning("Origenerator's gallery could not be told what the library holds: %s", e)
        return False
    if brought_in:
        log.info("Origenerator's gallery took in %d video(s) other sites made", brought_in)
    return True



@dataclass(frozen=True)
class Handed:
    done: int
    no_row: int
    changed: int | None = None


@contextmanager
def one_rewrite_of_the_phones_file():
    left: dict = {}
    _LEFT_FOR_ONE_REWRITE.append(left)
    try:
        yield
    finally:
        _LEFT_FOR_ONE_REWRITE.remove(left)
        for checkout, runner in left.items():
            _rewrite_the_phones_file(checkout, runner)


def _rewrite_the_phones_file(checkout: Path, runner) -> None:
    try:
        _answer(PHONES_FILE, checkout, runner)
    except _UNANSWERED as e:
        log.warning("Origenerator could not rewrite the phone's records file: %s", e)


class GalleryRecords:
    def __init__(self, checkout: Path | None = None, *, runner=None) -> None:
        self._checkout = checkout
        self._runner = runner

    def record(self, video: Path, record: dict) -> Handed | None:
        return self._hand_over("record", "--video", str(video), record=record)

    def watched(self, totals: dict[Path, dict]) -> Handed | None:
        return self._hand_over("watched",
                               totals={str(video): counts for video, counts in totals.items()})

    def favorite(self, video: Path, is_favorite: bool) -> Handed | None:
        return self._hand_over("favorite", "--video", str(video), "--on" if is_favorite else "--off")

    def upscaled(self, video: Path, provenance: dict) -> Handed | None:
        return self._hand_over("upscaled", "--video", str(video), provenance=provenance)

    def _leaving_the_phones_file(self) -> tuple[str, ...]:
        checkout = _origenerators(self._checkout)
        if not _LEFT_FOR_ONE_REWRITE or published_command(checkout, PHONES_FILE) is None:
            return ()
        _LEFT_FOR_ONE_REWRITE[-1][checkout] = self._runner
        return ("--leave-the-phones-file",)

    def _hand_over(self, *verb: str, **handed: object) -> Handed | None:
        with tempfile.TemporaryDirectory(prefix="evolver-to-the-gallery-") as folder:
            files = []
            for flag, value in handed.items():
                file = Path(folder) / f"{flag}.json"
                file.write_text(json.dumps(value), encoding="utf-8")
                files += [f"--{flag}", str(file)]
            try:
                said = _answer(RECORDS, self._checkout, self._runner,
                               *verb, *files, *self._leaving_the_phones_file())
                answer = None if said is None else Handed(
                    int(said["done"]), int(said["no_row"]),
                    None if said.get("changed") is None else int(said["changed"]))
            except _UNANSWERED as e:
                log.warning("%s could not be handed to Origenerator's gallery: %s", verb[0], e)
                return None
        if answer is not None and answer.no_row:
            log.info("Origenerator's gallery has no row for %d of the videos handed it (%s)",
                     answer.no_row, verb[0])
        return answer
