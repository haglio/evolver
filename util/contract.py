from __future__ import annotations

import json
from pathlib import Path

from app_support import library_layout

import config
from util import library_records, warm_gun
from util.media_files import PARTIAL_MARKER

CONTRACT_FILE = "evolver_contract.json"

DELETE_FROM_TRASH_COMMAND = (".venv/Scripts/python.exe", "-m", "delete_from_trash")

_EVOLVER_CHECKOUT = Path(__file__).resolve().parent.parent


def library_relative() -> dict[str, str]:
    return {"inbox_dir": _relative_to_the_private_library_root(config.INBOX_DIR)}


def _relative_to_the_private_library_root(path: Path) -> str:
    return path.relative_to(config.LIBRARY_ROOT).as_posix()


def _records_of_the_reorganized_library() -> Path:
    return library_layout.Filing(config.LIBRARY_ROOT, reorganized=True).records


def published_for_origenerator_and_fun_time() -> dict:
    return {
        "library_relative": library_relative(),
        "partial_marker": PARTIAL_MARKER,
        "library_record": {"folder": _relative_to_the_private_library_root(_records_of_the_reorganized_library()),
                           **library_records.promised_to_fun_time()},
        "journals": {"fields": list(warm_gun.FIELDS),
                     "favorite_events": list(warm_gun.FAVORITE_EVENTS)},
        "delete_from_trash_command": list(DELETE_FROM_TRASH_COMMAND),
    }


def published_text() -> str:
    return json.dumps(published_for_origenerator_and_fun_time(), indent=2) + "\n"


def contract_path(root: Path | None = None) -> Path:
    return (root if root is not None else _EVOLVER_CHECKOUT) / CONTRACT_FILE


def publish(root: Path | None = None) -> Path:
    path = contract_path(root)
    path.write_text(published_text(), encoding="utf-8")
    return path


if __name__ == "__main__":
    print(publish())
