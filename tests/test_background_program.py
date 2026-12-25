from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

from util import background_program


class FakePopen:
    def __init__(self) -> None:
        self.asked: list[tuple[list[str], dict]] = []

    def __call__(self, command: list[str], **how):
        self.asked.append((command, {**how, "stderr": Path(how["stderr"].name)}))
        return SimpleNamespace(pid=4242)


def test_a_program_starts_hidden_and_below_normal_with_its_errors_in_the_log_it_is_given(tmp_path):
    popen = FakePopen()
    log = tmp_path / "state" / "errors.log"

    pid = background_program.start(["goblin", "draft"], log, popen=popen)

    (command, how), = popen.asked
    assert (pid, command, how["stdout"], how["stderr"]) == (4242, ["goblin", "draft"], subprocess.DEVNULL, log)
    assert how["creationflags"] == subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
