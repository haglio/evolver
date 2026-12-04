from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from app_support import vr_projection

import config
from util import lanes, library_as_it_was, library_reorganization

CARRY_OUT = "--carry-out"
PROVE = "--prove"
FOLDERS_TOLD_OF_WHAT_WANTS_ONE_HOME = 5


def main(argv: list[str] | None = None, *, out=None) -> int:
    asked = sys.argv[1:] if argv is None else argv
    was = _the_library_as_it_was()
    if asked == [CARRY_OUT]:
        failed, told = _carried_out(was)
    elif asked == [PROVE]:
        failed, told = _what_is_not_proved(library_reorganization.unproved(library_reorganization.kept(_plan_file())))
    else:
        plan = library_as_it_was.plan_of(was)
        failed, told = False, {**plan.counts(), "wanting one home": library_reorganization.wanting_one_home(
            plan, was.library, folders_deep=FOLDERS_TOLD_OF_WHAT_WANTS_ONE_HOME)}
    print(json.dumps(told), file=out or sys.stdout)
    return 1 if failed else 0


def _the_library_as_it_was() -> library_as_it_was.AsItWas:
    return library_as_it_was.AsItWas(
        library=config.LIBRARY_ROOT, non_ai_videos=config.NON_AI_DIR, ai_originals=config.SORTED_DIR,
        ai_enhanced=lanes.kino_upscales_dir(), made_by_origenerator=lanes.ORIGENERATOR_SOURCE)


def _plan_file() -> Path:
    return config.LOCAL_STATE_DIR / "library_move_plan.json"


def _carried_out(was: library_as_it_was.AsItWas) -> tuple[bool, dict]:
    try:
        unproved = library_reorganization.moved_and_proved(_plan_file(), lambda: library_as_it_was.plan_of(was))
    except library_reorganization.SomethingIsLeft as left:
        return True, {"left where it is": left.counts}
    library_reorganization.make_every_folder(library_reorganization.kept(_plan_file()), was.library,
                                             projections=vr_projection.OF_VR_VIDEOS,
                                             flicks=config.GENAU_FLICK_WORDS[1])
    return _what_is_not_proved(unproved)


def _what_is_not_proved(unproved: list[library_reorganization.Left]) -> tuple[bool, dict]:
    return bool(unproved), {"not proved": dict(Counter(wrong.why for wrong in unproved))}


if __name__ == "__main__":
    sys.exit(main())
