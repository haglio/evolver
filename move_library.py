from __future__ import annotations

import json
import sys
from collections import Counter

import config
from util import lanes, library_as_it_was, library_reorganization

CARRY_OUT = "--carry-out"


def main(argv: list[str] | None = None, *, out=None) -> int:
    asked = sys.argv[1:] if argv is None else argv
    failed, told = _carried_out() if asked == [CARRY_OUT] else (False, _the_plan().counts())
    print(json.dumps(told), file=out or sys.stdout)
    return 1 if failed else 0


def _the_plan() -> library_reorganization.Plan:
    return library_as_it_was.plan_of(library_as_it_was.AsItWas(
        library=config.LIBRARY_ROOT, non_ai_videos=config.NON_AI_DIR, ai_originals=config.SORTED_DIR,
        ai_enhanced=lanes.kino_upscales_dir(), made_by_origenerator=lanes.ORIGENERATOR_SOURCE))


def _carried_out() -> tuple[bool, dict]:
    try:
        unproved = library_reorganization.moved_and_proved(config.LOCAL_STATE_DIR / "library_move_plan.json", _the_plan)
    except library_reorganization.SomethingIsLeft as left:
        return True, {"left where it is": left.counts}
    return bool(unproved), {"not proved": dict(Counter(wrong.why for wrong in unproved))}


if __name__ == "__main__":
    sys.exit(main())
