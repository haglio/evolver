from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

from app_support.subprocess_utils import hidden_subprocess_kwargs


def start(command: list[str], errors_go_to: Path, *, env: dict[str, str] | None = None,
          popen: Callable[..., subprocess.Popen] | None = None) -> int:
    errors_go_to.parent.mkdir(parents=True, exist_ok=True)
    with open(errors_go_to, "w", encoding="utf-8") as errors:
        return (popen or subprocess.Popen)(
            command, env=env, stdout=subprocess.DEVNULL, stderr=errors,
            **hidden_subprocess_kwargs(creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS)).pid
