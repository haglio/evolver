from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from app_support import flick_sound

from util import lanes

log = logging.getLogger(__name__)


def save_the_sound_it_lacks(flick: Path) -> None:
    if not lanes.is_a_flick_of_the_reorganized_library(flick):
        return
    try:
        flick_sound.save_the_sound_it_lacks(flick)
    except (OSError, subprocess.CalledProcessError):
        log.warning("Could not save the audio of %s", flick.name, exc_info=True)
