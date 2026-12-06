from __future__ import annotations

import json
import sys
import time
from collections import Counter
from pathlib import Path

from app_support import haglio_settings, library_folder_setting, vr_projection
from app_support.pcloud.places import where_pcloud_drive_shows_pcloud

import config
from tasks import pcloud_stuck
from util import lanes, left_overs, library_as_it_was, library_reorganization

CARRY_OUT = "--carry-out"
PROVE = "--prove"
NO_BATCH_SIZE = f"say how many files to move between waits for pCloud: {CARRY_OUT} <files> [<batches to stop after>]"
IN_NEITHER_PLACE = "neither where it was nor in its home"
FOLDERS_TOLD_OF_WHAT_WANTS_ONE_HOME = 3
ORIGENERATORS_PLAN = "origenerators_library_move_plan.json"


def main(argv: list[str] | None = None, *, out=None, pcloud=None, now=time.monotonic) -> int:
    asked = sys.argv[1:] if argv is None else argv
    was = _the_library_as_it_was()
    if asked[:1] == [CARRY_OUT]:
        failed, told = _carried_out_in_batches(was, asked[1:], pcloud or pcloud_stuck.Pcloud(), now)
    elif asked == [PROVE]:
        kept = library_reorganization.kept(_plan_file())
        failed, told = _the_proof_reported(library_reorganization.unproved(kept), kept)
    else:
        plan = _plan_of(was)
        radio = _the_radios_videos_filed_by(plan)
        failed, told = False, {**plan.counts(), "wanting one home": library_reorganization.wanting_one_home(
            plan, was.library, folders_deep=FOLDERS_TOLD_OF_WHAT_WANTS_ONE_HOME),
            "radio's videos": {"to move": radio.files, "places": len(radio.places)}}
    print(json.dumps(told), file=out or sys.stdout)
    return 1 if failed else 0


def _the_library_as_it_was() -> library_as_it_was.AsItWas:
    return library_as_it_was.AsItWas(
        library=config.LIBRARY_ROOT, non_ai_videos=config.NON_AI_DIR, ai_originals=config.SORTED_DIR,
        ai_enhanced=lanes.kino_upscales_dir(), ai_enhanced_trash=lanes.kino_lane().trash,
        made_by_origenerator=lanes.ORIGENERATOR_SOURCE,
        made_for_genau=lanes.genau_source(),
        vr_videos=lanes.where_vr_videos_are_kept(), pcloud_drives=where_pcloud_drive_shows_pcloud(),
        genau=library_as_it_was.GenauAsItWas(
            flicks=lanes.genau_flicks_dir(), sounds=config.GENAU_AUDIO_DIR, sessions=config.GENAUMACHER_SESSIONS_DIR,
            kept_among=config.GENAU_FLICK_WORDS[1]))


def _plan_file() -> Path:
    return config.LOCAL_STATE_DIR / "library_move_plan.json"


def _plan_of(was: library_as_it_was.AsItWas) -> library_reorganization.Plan:
    files_filed = library_reorganization.with_spare_copies_to_delete(library_as_it_was.plan_of(
        was, library_as_it_was.PlannedElsewhere.kept_in(_plan_file().with_name(ORIGENERATORS_PLAN))))
    return left_overs.filed(library_as_it_was.with_generated_marks_into_records(files_filed, was), was)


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


def _carried_out_in_batches(was: library_as_it_was.AsItWas, sizes: list[str], pcloud, now) -> tuple[bool, dict]:
    if len(sizes) not in (1, 2) or not all(number.isdigit() and int(number) for number in sizes):
        return True, {"refused": NO_BATCH_SIZE}
    files, *stop_after = map(int, sizes)
    batch_by_batch = _BatchByBatch(pcloud, now, stop_after=next(iter(stop_after), None))
    try:
        failed, told = _carried_out(was, library_reorganization.Batches(of=files, then=batch_by_batch.after_a_batch))
    except _Stopped as stopped:
        failed, told = True, {"stopped after": stopped.args[0]}
    return failed, {**told, "seconds each batch took": batch_by_batch.seconds_each_took}


def _carried_out(was: library_as_it_was.AsItWas, batches: library_reorganization.Batches) -> tuple[bool, dict]:
    try:
        unproved = library_reorganization.moved_and_proved(
            _plan_file(), lambda: _with_the_radios_videos_in_one_place(_plan_of(was)), batches=batches,
            way_out=_plan_file().with_name("library_move_way_out"))
    except library_reorganization.SomethingIsLeft as left:
        return True, {"left where it is": left.counts}
    except library_folder_setting.FiledInSeveralPlaces as several:
        return True, {"refused": str(several)}
    kept = library_reorganization.kept(_plan_file())
    library_reorganization.make_every_folder(kept, was.library, projections=vr_projection.OF_VR_VIDEOS,
                                             flicks=was.genau.kept_among)
    return _the_proof_reported(unproved, kept)


def _the_radios_videos_filed_by(plan: library_reorganization.Plan) -> library_folder_setting.FiledByTheMove:
    return library_folder_setting.filed_by_the_move(haglio_settings.load(), haglio_settings.RADIO_VIDEOS,
                                                    ((move.source, move.home) for move in plan.moves))


def _with_the_radios_videos_in_one_place(plan: library_reorganization.Plan) -> library_reorganization.Plan:
    _the_radios_videos_filed_by(plan).setting()
    return plan


def _the_proof_reported(unproved: list[library_reorganization.Left],
                        kept: library_reorganization.Plan) -> tuple[bool, dict]:
    if not unproved:
        haglio_settings.say_the_library_is_reorganized(_the_radios_videos_filed_by(kept).setting())
    return bool(unproved), {"not proved": dict(Counter(wrong.why for wrong in unproved))}


if __name__ == "__main__":
    sys.exit(main())
