from __future__ import annotations

import json
import sys
from collections import Counter

from app_support import vr_projection

import config
from util import lanes, library_as_it_was, library_reorganization

CARRY_OUT = "--carry-out"


def main(argv: list[str] | None = None, *, out=None) -> int:
    asked = sys.argv[1:] if argv is None else argv
    was = _the_library_as_it_was()
    failed, told = _carried_out(was) if asked == [CARRY_OUT] else (False, library_as_it_was.plan_of(was).counts())
    print(json.dumps(told), file=out or sys.stdout)
    return 1 if failed else 0


def _the_library_as_it_was() -> library_as_it_was.AsItWas:
    return library_as_it_was.AsItWas(
        library=config.LIBRARY_ROOT, non_ai_videos=config.NON_AI_DIR, ai_originals=config.SORTED_DIR,
        ai_enhanced=lanes.kino_upscales_dir(), made_by_origenerator=lanes.ORIGENERATOR_SOURCE)


def _carried_out(was: library_as_it_was.AsItWas) -> tuple[bool, dict]:
    plan_file = config.LOCAL_STATE_DIR / "library_move_plan.json"
    try:
        unproved = library_reorganization.moved_and_proved(plan_file, lambda: library_as_it_was.plan_of(was))
    except library_reorganization.SomethingIsLeft as left:
        return True, {"left where it is": left.counts}
    library_reorganization.make_every_folder(library_reorganization.kept(plan_file), was.library,
                                             projections=vr_projection.OF_VR_VIDEOS,
                                             flicks=config.GENAU_FLICK_WORDS[1])
    return bool(unproved), {"not proved": dict(Counter(wrong.why for wrong in unproved))}


if __name__ == "__main__":
    sys.exit(main())
