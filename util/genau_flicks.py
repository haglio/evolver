from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from util import lanes
from util.ffprobe import has_sound
from util.sound import save_as_mp3

log = logging.getLogger(__name__)


def save_its_sound(flick: Path) -> None:
    if not has_sound(flick):
        return
    try:
        save_as_mp3(flick, lanes.genau_sound_of(flick))
    except (OSError, subprocess.CalledProcessError):
        log.warning("Could not save the audio of %s", flick.name, exc_info=True)


def save_the_sound_it_lacks(flick: Path) -> None:
    if lanes.is_a_flick_of_the_reorganized_library(flick) and not lanes.genau_sound_of(flick).is_file():
        save_its_sound(flick)

