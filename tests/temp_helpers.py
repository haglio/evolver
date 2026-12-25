from __future__ import annotations

import json
import shutil
import string
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest.mock import Mock, patch

from app_support import library_layout, processes, topaz
from app_support.flick_folder import flat_flicks_in
from app_support.testing import (
    process_alive,
    process_exe,
    process_resumed,
    process_suspended,
    process_terminated,
    processes_listed,
)
from app_support.video_names import partial_path

import config
from gui.run_record import RunRecord
from tasks.pcloud_place import Upload
from tests.gallery_fakes import a_gallery_of, kept_at
from util import nonai_job, provenance

CASES_OUTSIDE_THE_CHECKOUT = Path(tempfile.gettempdir()) / "evolver-tests" / "unittest"


@contextmanager
def another_process_running() -> Iterator[int]:
    running = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"],
                               creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        yield running.pid
    finally:
        running.kill()
        running.wait()


@contextmanager
def workspace_temp_dir():
    CASES_OUTSIDE_THE_CHECKOUT.mkdir(parents=True, exist_ok=True)
    path = CASES_OUTSIDE_THE_CHECKOUT / f"case_{uuid.uuid4().hex}"
    path.mkdir()
    try:
        yield path
    finally:
        # Windows raises on a file a media backend holds open.
        shutil.rmtree(path, ignore_errors=True)


@contextmanager
def override_config(**overrides):
    with ExitStack() as stack:
        for key, value in overrides.items():
            stack.enter_context(patch.object(config, key, value))
        yield


def a_drive_that_is_not_there() -> Path:
    return next(drive for drive in (Path(f"{letter}:/") for letter in reversed(string.ascii_uppercase))
                if not drive.exists())


def write_sidecar(path: Path, payload: dict) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


class ReorganizedLibrary:
    def __init__(self, root: Path):
        self.root = root
        self.filing = library_layout.Filing(root)
        self.items = self.filing.items
        self.records = self.filing.records
        self.gallery_db = root / "gallery.db"

    def filed(self, stage: str, place: str, name: str) -> Path:
        return make_video(self.items / stage / place / name)

    def config(self, genau_source="example-loop-clips", **extra):
        return override_config(**{
            "LIBRARY_ROOT": self.root, "FILING": self.filing, "VIDEO_LIBRARY_DIR": self.items,
            "VIDEO_SEARCH_ROOT": self.root, "METADATA_DIR": self.records,
            "GENAU_SOURCE": genau_source, "ORIGENERATOR_DB_PATH": self.gallery_db, **extra})


class LaneLibrary:
    def __init__(self, root: Path):
        videos = root / "videos"
        self.library = videos / "videos"
        self.ai = self.library / "2D" / "AI"
        self.inbox = self.ai / "0_inbox"
        self.sorted_dir = self.ai / "1_sorted"
        self.kino = self.library / "kino"
        self.kino_upscales = self.kino / "2D" / "AI"
        self.non_ai = self.library / "2D" / "non_AI"
        self.trash = self.kino / "trash"
        self.genau = self.library / "genau"
        self.genau_flicks = self.genau / "flicks"
        self.genau_trash = self.genau / "trash"
        self.genau_audio = videos / "audio" / "genau"
        self.origenerator = self.library / "origenerator"
        self.metadata = videos / "metadata"
        self.scripts = videos / "scripts" / "scripts"
        self.unmatched = videos / "scripts" / "unmatched_scripts"
        self.generated = videos / "scripts" / "generated"
        self.search_root = videos
        self.gallery_db = root / "gallery.db"

    def config(self, genau_source="example-loop-clips", **extra):
        settings = {
            "VIDEO_LIBRARY_DIR": self.library, "VIDEO_SEARCH_ROOT": self.search_root,
            "METADATA_DIR": self.metadata, "GENAU_SOURCE": genau_source,
            "ORIGENERATOR_DB_PATH": self.gallery_db,
        }
        settings.update(extra)
        flat_flicks_in(self.genau_flicks).mkdir(parents=True, exist_ok=True)
        return override_config(**settings)


def recorded_kind(payload: dict) -> str:
    return (payload.get("video") or {}).get("type", "")


def touch_video(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"video")
    return path


def each_folder_on_a_drive_of_its_own():
    rename = Path.replace

    def refused_across_drives(moved: Path, target: Path) -> Path:
        if moved.parent != Path(target).parent:
            raise OSError(0, "The system cannot move the file to a different disk drive", str(moved), 17)
        return rename(moved, target)

    return patch.object(Path, "replace", refused_across_drives)


def make_video(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"video")
    return path


STARTED_UNDER = provenance.reconstructed("evolver", method="non_ai_upscale",
                                         method_version="v000")


PROCESS_STARTED = 133_000_000_000_000_000

_JOB_DEFAULTS = {
    "pid": 4242, "started_seconds_ago": 60.0, "expected": 100.0, "source": None,
    "tmp_bytes": b"partial", "suspended": False, "suspended_at": 0.0,
    "suspended_seconds": 0.0, "job_file": None, "stamp": STARTED_UNDER, "on_request": False,
    "copying": False,
}


def _given_over(defaults, given):
    unknown = given.keys() - defaults.keys()
    if unknown:
        raise TypeError(f"unknown option: {', '.join(sorted(unknown))}")
    return {**defaults, **given}


def write_job(root, overrides, **given):
    options = _given_over(_JOB_DEFAULTS, given)
    source = options["source"] or make_video(non_ai_originals(overrides) / "lagoon" / "busy.mp4")
    out = non_ai_enhanced(overrides) / "lagoon" / f"{source.stem}_apo8_iris2.mp4"
    tmp = partial_path(overrides["NONAI_UNFINISHED_ENCODES_DIR"], source.stem)
    if options["tmp_bytes"] is not None:
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(options["tmp_bytes"])
    job = {
        "pid": options["pid"],
        "source": str(source),
        "tmp": str(tmp),
        "out": str(out),
        "expected_duration": options["expected"],
        "started_at": time.time() - options["started_seconds_ago"],
        "suspended": options["suspended"],
        "suspended_at": options["suspended_at"],
        "suspended_seconds": options["suspended_seconds"],
        "process_started": PROCESS_STARTED,
    }
    if options["stamp"] is not None:
        job["provenance"] = options["stamp"]
    if options["copying"]:
        job["copying"] = True
    if options["on_request"]:
        job["on_request"] = True
    job_file = options["job_file"] or overrides["NONAI_JOB_STATE_FILE"]
    job_file.parent.mkdir(parents=True, exist_ok=True)
    job_file.write_text(json.dumps(job), encoding="utf-8")
    return source, tmp, out


NON_AI_FULL = "videos/2D/landscape/non_AI/full"


def non_ai_originals(overrides: dict) -> Path:
    return overrides["VIDEO_LIBRARY_DIR"] / library_layout.ORIGINALS / NON_AI_FULL


def non_ai_enhanced(overrides: dict) -> Path:
    return overrides["VIDEO_LIBRARY_DIR"] / library_layout.ENHANCED / NON_AI_FULL


def nonai_library_overrides(root: Path, **extra):
    filing = library_layout.Filing(root / "library")
    overrides = {
        "LIBRARY_ROOT": filing.library,
        "FILING": filing,
        "VIDEO_LIBRARY_DIR": filing.items,
        "VIDEO_SEARCH_ROOT": filing.library,
        "METADATA_DIR": filing.records,
        "NONAI_RETIRED_ROOT": None,
        "NONAI_PIN_LIST": root / "next.txt",
        "NONAI_SKIP_LIST": root / "skip.txt",
        "NONAI_JOB_STATE_FILE": root / "job.json",
        "NONAI_ATTEMPTS_FILE": root / "attempts.json",
        "NONAI_COOLDOWN_FILE": root / "cooldown.json",
        "NONAI_REQUEST_FILE": root / "request.json",
        "NONAI_FFMPEG_LOG": root / "ffmpeg.log",
        "NONAI_UNFINISHED_ENCODES_DIR": root / "unfinished encodes",
        "FUN_TIME_WATCH_STATS_FILE": root / "watch_stats.json",
        "ORIGENERATOR_DB_PATH": root / "gallery.db",
    }
    overrides.update(extra)
    return overrides


NON_AI = Path("videos") / "2D" / "landscape" / "non_AI"


class CarvedClipLibraryCase(unittest.TestCase):
    def setUp(self):
        self._workspace = workspace_temp_dir()
        self.root = self._workspace.__enter__()
        self.addCleanup(self._workspace.__exit__, None, None, None)
        self.filing = library_layout.Filing(self.root / "library")
        self.videos = self.filing.items / library_layout.ORIGINALS / NON_AI
        self.scripts = self.filing.library / "funscripts" / "non_trash" / NON_AI
        self.metadata = self.filing.records / library_layout.ORIGINALS / NON_AI
        self.gallery = self.root / "gallery.db"
        self._gallery_rows: dict[str, dict] = {}

    def make_scene(self, name="scene", actions=None):
        scene = self.videos / "full" / "lagoon" / f"{name}.mp4"
        scene.parent.mkdir(parents=True, exist_ok=True)
        scene.write_bytes(b"scene")
        if actions is not None:
            self.write_scene_script(scene, actions)
        return scene

    def write_scene_script(self, scene, actions, **extra):
        script = self.scene_script(scene.stem)
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text(json.dumps({"actions": actions, **extra}), encoding="utf-8")
        return script

    def make_clip(self, scene, name="clip", scene_offset=10.0, clip=None, actions=None):
        video = self.videos / "clips" / "lagoon" / f"{name}.mp4"
        video.parent.mkdir(parents=True, exist_ok=True)
        video.write_bytes(b"clip")
        sidecar = self.metadata / "clips" / "lagoon" / f"{name}.json"
        sidecar.parent.mkdir(parents=True, exist_ok=True)
        if clip is None:
            clip = {"compilation": "Vol1", "index": 1}
            self.cut_from(video, scene, scene_offset)
        sidecar.write_text(json.dumps({"clip": clip}), encoding="utf-8")
        if actions is not None:
            script = self.clip_script(name)
            script.parent.mkdir(parents=True, exist_ok=True)
            script.write_text(json.dumps({"actions": actions}), encoding="utf-8")
        return video

    def cut_from(self, video, scene, offset):
        self._gallery_rows.setdefault(str(scene), kept_at(f"full {scene.stem}", scene, params_json="{}"))
        self._gallery_rows[str(video)] = kept_at(
            f"cut {video.stem}", video, params_json=json.dumps({"seconds_into_full_video": offset}),
            trimmed_from=f"full {scene.stem}")
        self.gallery.unlink(missing_ok=True)
        a_gallery_of(self.gallery, list(self._gallery_rows.values()))

    def scene_script(self, name="scene"):
        return self.scripts / "full" / "lagoon" / f"{name}.funscript"

    def clip_script(self, name="clip"):
        return self.scripts / "clips" / "lagoon" / f"{name}.funscript"

    def library_overrides(self):
        return override_config(
            LIBRARY_ROOT=self.filing.library,
            FILING=self.filing,
            VIDEO_LIBRARY_DIR=self.filing.items,
            METADATA_DIR=self.filing.records,
            ORIGENERATOR_DB_PATH=self.gallery,
        )


def make_run_record(**overrides):
    fields = {
        "id": "2026-07-25T15-20-02",
        "started_at": "2026-07-25T15:20:02",
        "finished_at": "2026-07-25T15:20:14",
        "duration_seconds": 12.0,
        "trigger": "scheduled",
        "status": "success",
        "stages": [],
        "log_start": None,
        "log_end": None,
    }
    fields.update(overrides)
    return RunRecord(**fields)


IDLE_SECONDS_AWAY = 10_000.0

_PROBE_DEFAULTS = {
    "videoai": "", "geometry": "landscape", "duration": 100.0, "free_bytes": 10**15,
    "popen": None, "is_running": True, "image": "ffmpeg.exe", "terminate": True,
    "topaz_pids": (), "arguments": (), "available_ram": 64.0,
    "idle_seconds": IDLE_SECONDS_AWAY, "computer_started_at": 0.0, "pcloud_started_at": None, "upload": Upload.NOT_PCLOUDS,
}


def _topaz_encodes(pids, arguments) -> list[processes.Process]:
    return [processes.Process(pid=pid, ppid=1, started=0.0, name=Path(topaz.ffmpeg()).name,
                              exe=topaz.ffmpeg(), cmdline=" ".join(arguments),
                              arguments=tuple(arguments))
            for pid in pids]


def probes(**given):
    options = _given_over(_PROBE_DEFAULTS, given)
    stack = ExitStack()
    # CPython's patch() on a dotted path through a module attribute (tasks.x.processes.suspend)
    # sets the owner's attribute anyway, so those are written on the owner; a name taken in
    # with a from-import is patched where it was imported.
    mocks = {
        "idle_seconds": stack.enter_context(
            patch("tasks.nonai_encode.seconds_since_he_was_here",
                  return_value=options["idle_seconds"])),
        "suspend": stack.enter_context(process_suspended(return_value=True)),
        "resume": stack.enter_context(process_resumed(return_value=True)),
        "videoai": stack.enter_context(
            patch("util.ffprobe.videoai_tag", return_value=options["videoai"])),
        "geometry": stack.enter_context(
            patch("util.ffprobe.geometry_of", return_value=options["geometry"])),
        "duration": stack.enter_context(
            patch("util.ffprobe.duration_seconds", return_value=options["duration"])),
        "free_bytes": stack.enter_context(
            patch("util.system_resources.free_bytes", return_value=options["free_bytes"])),
        "available_ram": stack.enter_context(
            patch("util.system_resources.available_ram_gb",
                  return_value=options["available_ram"])),
        "popen": stack.enter_context(
            patch("subprocess.Popen",
                  options["popen"] or Mock(return_value=Mock(pid=4242)))),
        "is_running": stack.enter_context(process_alive(return_value=options["is_running"])),
        "exe": stack.enter_context(process_exe(return_value=options["image"])),
        "terminate": stack.enter_context(process_terminated(return_value=options["terminate"])),
        "running": stack.enter_context(processes_listed(
            side_effect=lambda: _topaz_encodes(options["topaz_pids"], options["arguments"]))),
        "sign_in_expired": stack.enter_context(
            patch("tasks.nonai_encode.sign_in_expired", return_value=False)),
        "computer_started_at": stack.enter_context(
            patch("util.computer.started_at", return_value=options["computer_started_at"])),
        "pcloud_started_at": stack.enter_context(
            patch("tasks.pcloud_stuck.Pcloud.started_at", return_value=options["pcloud_started_at"])),
        "process_started": stack.enter_context(
            patch("util.nonai_job.process_started", return_value=PROCESS_STARTED)),
        "upload": stack.enter_context(
            patch("tasks.pcloud_place.upload_of", return_value=options["upload"])),
    }
    return stack, mocks


def local_copy_of(overrides, original: str) -> Path:
    return overrides["NONAI_UNFINISHED_ENCODES_DIR"] / "originals" / original


def the_copy_finishes(overrides, mocks, source: Path) -> Path:
    copy = local_copy_of(overrides, source.relative_to(overrides["VIDEO_LIBRARY_DIR"]).as_posix())
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_bytes(source.read_bytes())
    mocks["is_running"].return_value = False
    return copy


def ask_for(overrides, video):
    nonai_job.save_request(overrides["NONAI_REQUEST_FILE"], nonai_job.Request(video))


def request_of(overrides):
    return nonai_job.load_request(overrides["NONAI_REQUEST_FILE"])


ORIGINAL = f"{library_layout.ORIGINALS}/{NON_AI_FULL}/"


def a_process_that_has_ended() -> int:
    ended = subprocess.Popen([sys.executable, "-c", "pass"],
                             creationflags=subprocess.CREATE_NO_WINDOW)
    ended.wait()
    return ended.pid
