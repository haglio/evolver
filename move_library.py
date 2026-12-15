from __future__ import annotations

import json
import sys
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from app_support import (
    haglio_settings,
    library_folder_setting,
    library_layout,
    production_update,
    vr_projection,
)
from app_support.pcloud.places import where_pcloud_drive_shows_pcloud

import config
from tasks import pcloud_stuck
from util import lanes, left_overs, library_as_it_was, library_reorganization, run_lock

CARRY_OUT = "--carry-out"
STAGE = "--stage"
SWITCH = "--switch"
FINISH = "--finish"
_PARTS = {CARRY_OUT: library_reorganization.THE_WHOLE_MOVE, SWITCH: library_reorganization.THE_SWITCH}
PROVE = "--prove"
NO_BATCH_SIZE = "say how many files go between waits for pCloud: <files> [<batches to stop after>]"
THE_SWITCH_HAS_BEGUN = "the switch has begun, so nothing more is staged"
THE_APPS_ARE_NOT_SWITCHED_YET = "the apps are not switched to the reorganized library yet"
AN_APP_THAT_USES_THE_LIBRARY_IS_RUNNING = "an app that uses the library is running"
_APPS_THAT_USE_THE_LIBRARY = ("fun_time", "origenerator", "genaumacher", "scripture")
IN_NEITHER_PLACE = "neither where it was nor in its home"
ORIGENERATORS_PLAN = "origenerators_library_move_plan.json"
FOLDERS_KEPT_ONLY_IN_PCLOUD = "folders kept only in pCloud once moved"
THE_SETTINGS_DO_NOT_NAME_THEM = "the shared settings do not name every folder kept only in pCloud once moved"
_PCLOUD, _ITS_FOLDERS = "pcloud", "folders"


def apps_that_use_the_library_running() -> list[str]:
    return sorted({process.exe for process in production_update.running_from(
        [_where_the_apps_are_kept() / app / ".venv" for app in _APPS_THAT_USE_THE_LIBRARY])})


def _where_the_apps_are_kept() -> Path:
    return Path(sys.prefix).parent.parent


def main(argv: list[str] | None = None, *, out=None, pcloud=None, now=time.monotonic,
         apps_running=apps_that_use_the_library_running) -> int:
    asked = sys.argv[1:] if argv is None else argv
    was = _the_library_as_it_was()
    if asked[:1] in ([CARRY_OUT], [SWITCH]):
        failed, told = _in_batches(
            lambda was, batches: _carried_out_with_the_apps_closed(was, batches, _PARTS[asked[0]], apps_running),
            was, asked[1:], pcloud or pcloud_stuck.Pcloud(), now)
    elif asked[:1] == [STAGE]:
        failed, told = _in_batches(_staged, was, asked[1:], pcloud or pcloud_stuck.Pcloud(), now)
    elif asked[:1] == [FINISH]:
        failed, told = _in_batches(_finished, was, asked[1:], pcloud or pcloud_stuck.Pcloud(), now)
    elif asked == [PROVE]:
        kept = library_reorganization.kept(_plan_file())
        failed, told = _the_proof_reported(library_reorganization.unproved(kept), kept, was)
    else:
        plan = _plan_of(was)
        radio = _the_radios_videos_filed_by(plan, was)
        failed, told = False, {
            **plan.counts(), "radio's videos": {"to move": radio.files, "places": len(radio.places)},
            "moved within pCloud": sum(not move.home.is_relative_to(was.library) for move in plan.moves),
            FOLDERS_KEPT_ONLY_IN_PCLOUD: _told(library_as_it_was.folders_kept_only_in_pcloud_once_moved(plan, was))}
    print(json.dumps(told), file=out or sys.stdout)
    return 1 if failed else 0


def _the_library_as_it_was() -> library_as_it_was.AsItWas:
    return library_as_it_was.AsItWas(
        library=config.LIBRARY_ROOT, non_ai_videos=config.NON_AI_DIR, ai_originals=config.SORTED_DIR,
        ai_enhanced=lanes.kino_upscales_dir(), ai_enhanced_trash=lanes.kino_lane().trash,
        made_by_origenerator=lanes.ORIGENERATOR_SOURCE,
        made_for_genau=lanes.genau_source(),
        vr_videos=lanes.where_vr_videos_are_kept(), pcloud_drives=where_pcloud_drive_shows_pcloud(),
        kept_only_in_pcloud=_folders_kept_only_in_pcloud(),
        genau=library_as_it_was.GenauAsItWas(
            flicks=lanes.genau_flicks_dir(), sounds=config.GENAU_AUDIO_DIR, sessions=config.GENAUMACHER_SESSIONS_DIR,
            kept_among=config.GENAU_FLICK_WORDS[1]))


class NoPcloudDriveShowsIt(Exception):
    pass


def _named_kept_only_in_pcloud() -> dict[str, str]:
    return haglio_settings.load().get(_PCLOUD, {}).get(_ITS_FOLDERS, {})


def _folders_kept_only_in_pcloud() -> dict[Path, Path]:
    return {Path(here): _where_a_pcloud_drive_shows(in_pcloud)
            for here, in_pcloud in _named_kept_only_in_pcloud().items()}


def _where_a_pcloud_drive_shows(in_pcloud: str) -> Path:
    for drive in where_pcloud_drive_shows_pcloud():
        if drive.is_dir():
            return library_as_it_was.shown_on_a_pcloud_drive(drive, in_pcloud)
    raise NoPcloudDriveShowsIt(in_pcloud)


def _told(folders: dict[Path, Path]) -> list[list[str]]:
    return sorted([str(here), str(in_pcloud)] for here, in_pcloud in folders.items())


class _TheSettingsDoNotNameThem(Exception):
    pass


def _with_its_pcloud_folders_named_in_the_settings(plan: library_reorganization.Plan,
                                                   was: library_as_it_was.AsItWas) -> library_reorganization.Plan:
    folders = library_as_it_was.folders_kept_only_in_pcloud_once_moved(plan, was)
    if not set(folders) <= set(map(Path, _named_kept_only_in_pcloud())):
        raise _TheSettingsDoNotNameThem(_told(folders))
    return plan


def _plan_file() -> Path:
    return config.LOCAL_STATE_DIR / "library_move_plan.json"


def _plan_of(was: library_as_it_was.AsItWas) -> library_reorganization.Plan:
    files_filed = library_reorganization.with_one_file_in_each_home(library_as_it_was.plan_of(
        was, library_as_it_was.PlannedElsewhere.kept_in(_plan_file().with_name(ORIGENERATORS_PLAN))))
    return library_reorganization.with_one_file_in_each_home(
        left_overs.filed(library_as_it_was.with_generated_marks_into_records(files_filed, was), was))


class _Stopped(Exception):
    pass


class _BatchByBatch:
    def __init__(self, pcloud, now, *, stop_after: int | None):
        self._pcloud, self._now, self._stop_after = pcloud, now, stop_after
        self._began = now()
        self.seconds_each_took: list[float] = []

    def after_a_batch(self, plan: library_reorganization.Plan) -> None:
        self._pcloud.wait_until_caught_up()
        self.seconds_each_took.append(round(self._now() - self._began, 1))
        self._began = self._now()
        if missing := library_reorganization.in_neither_place(plan):
            raise _Stopped({IN_NEITHER_PLACE: len(missing)})
        if len(self.seconds_each_took) == self._stop_after:
            raise _Stopped(f"{self._stop_after} batches")


def in_the_batches_asked_for(sizes: list[str], do: Callable[[int, int | None], tuple[bool, dict]]) -> tuple[bool, dict]:
    if len(sizes) not in (1, 2) or not all(number.isdigit() and int(number) for number in sizes):
        return True, {"refused": NO_BATCH_SIZE}
    files, *stop_after = map(int, sizes)
    return do(files, next(iter(stop_after), None))


def _in_batches(done, was: library_as_it_was.AsItWas, sizes: list[str], pcloud, now) -> tuple[bool, dict]:
    return in_the_batches_asked_for(sizes, lambda files, stop_after: _told_batch_by_batch(
        done, was, files, _BatchByBatch(pcloud, now, stop_after=stop_after)))


def _told_batch_by_batch(done, was: library_as_it_was.AsItWas, files: int,
                         batch_by_batch: _BatchByBatch) -> tuple[bool, dict]:
    try:
        failed, told = done(was, library_reorganization.Batches(of=files, then=batch_by_batch.after_a_batch))
    except _Stopped as stopped:
        failed, told = True, {"stopped after": stopped.args[0]}
    return failed, {**told, "seconds each batch took": batch_by_batch.seconds_each_took}


def _staged_file() -> Path:
    return _plan_file().with_name("library_move_staged.json")


def _staged(was: library_as_it_was.AsItWas, batches: library_reorganization.Batches) -> tuple[bool, dict]:
    if _plan_file().exists():
        return True, {"refused": THE_SWITCH_HAS_BEGUN}
    items = was.library / library_layout.ITEMS
    return False, {"staged": library_reorganization.stage(
        _plan_of(was), _staged_file(), batches=batches,
        can_be_staged=lambda move: move.home.is_relative_to(items) and move.source.is_relative_to(was.library))}


def _finished(was: library_as_it_was.AsItWas, batches: library_reorganization.Batches) -> tuple[bool, dict]:
    if not (haglio_settings.library_is_reorganized() and _plan_file().exists()):
        return True, {"refused": THE_APPS_ARE_NOT_SWITCHED_YET}
    return _carried_out(was, batches, library_reorganization.THE_CLEANUP)


def _carried_out_with_the_apps_closed(was: library_as_it_was.AsItWas, batches: library_reorganization.Batches,
                                      part: library_reorganization.Part, apps_running) -> tuple[bool, dict]:
    return with_the_apps_closed(lambda: _carried_out(was, batches, part), apps_running)


def with_the_apps_closed(do: Callable[[], tuple[bool, dict]], apps_running) -> tuple[bool, dict]:
    try:
        with run_lock.the_pipelines_turn_held_in(_plan_file().parent):
            if running := apps_running():
                return True, {"refused": AN_APP_THAT_USES_THE_LIBRARY_IS_RUNNING, "running": running}
            return do()
    except run_lock.Busy:
        return True, {"refused": AN_APP_THAT_USES_THE_LIBRARY_IS_RUNNING, "running": ["Evolver's pipeline"]}


def _carried_out(was: library_as_it_was.AsItWas, batches: library_reorganization.Batches,
                 part: library_reorganization.Part) -> tuple[bool, dict]:
    try:
        unproved = library_reorganization.moved_and_proved(
            _plan_file(), lambda: _with_its_pcloud_folders_named_in_the_settings(
                _with_the_radios_videos_in_one_place(_plan_of(was), was), was), batches=batches, part=part,
            way_out=_plan_file().with_name("library_move_way_out"), staging=library_reorganization.Staging(
                _staged_file(), set_aside=_plan_file().with_name("library_move_set_aside")))
    except library_reorganization.SomethingIsLeft as left:
        return True, {"left where it is": left.counts}
    except library_folder_setting.FiledInSeveralPlaces as several:
        return True, {"refused": str(several)}
    except _TheSettingsDoNotNameThem as unnamed:
        return True, {"refused": THE_SETTINGS_DO_NOT_NAME_THEM, FOLDERS_KEPT_ONLY_IN_PCLOUD: unnamed.args[0]}
    kept = library_reorganization.kept(_plan_file())
    library_reorganization.make_every_folder(kept, was.library, projections=vr_projection.OF_VR_VIDEOS,
                                             flicks=was.genau.kept_among)
    return _the_proof_reported(unproved, kept, was)


def _the_radios_videos_filed_by(plan: library_reorganization.Plan,
                                was: library_as_it_was.AsItWas) -> library_folder_setting.FiledByTheMove:
    return library_folder_setting.filed_by_the_move(
        haglio_settings.load(), haglio_settings.RADIO_VIDEOS,
        ((was.as_the_library_names(move.source), move.home) for move in plan.moves))


def _with_the_radios_videos_in_one_place(plan: library_reorganization.Plan,
                                         was: library_as_it_was.AsItWas) -> library_reorganization.Plan:
    _the_radios_videos_filed_by(plan, was).setting()
    return plan


def _the_proof_reported(unproved: list[library_reorganization.Left], kept: library_reorganization.Plan,
                        was: library_as_it_was.AsItWas) -> tuple[bool, dict]:
    if not unproved:
        haglio_settings.say_the_library_is_reorganized(_the_radios_videos_filed_by(kept, was).setting())
    return bool(unproved), {"not proved": dict(Counter(wrong.why for wrong in unproved))}


if __name__ == "__main__":
    sys.exit(main())
