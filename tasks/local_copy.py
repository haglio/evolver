from __future__ import annotations

import sys
from pathlib import Path

from app_support.whole_files import copy_a_whole_file


def main(arguments: list[str]) -> int:
    video, copy = map(Path, arguments)
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy_a_whole_file(video, copy)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
