from __future__ import annotations

import json
from pathlib import Path

from app_support.video_names import PARTIAL_MARK

import config
from util import library_records, warm_gun

CONTRACT_FILE = "evolver_contract.json"

DELETE_FROM_TRASH_COMMAND = (".venv/Scripts/python.exe", "-m", "delete_from_trash")

_EVOLVER_CHECKOUT = Path(__file__).resolve().parent.parent


def library_relative() -> dict[str, str]:
    return {"inbox_dir": config.INBOX_DIR.relative_to(config.LIBRARY_ROOT).as_posix()}


def published_for_origenerator_and_fun_time() -> dict:
    return {
        "library_relative": library_relative(),
        "partial_marker": PARTIAL_MARK,
        "library_record": library_records.promised_to_fun_time(),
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
