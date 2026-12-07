from __future__ import annotations

_WORDS = {
    "user_present": "waiting until you're away from the computer",
    "topaz_busy": "waiting for another Topaz enhancement to finish",
    "low_ram": "waiting for memory to free up",
    "ai_clips_waiting": "waiting for the newly downloaded AI videos, which go first",
    "cooldown": "waiting out the break Evolver takes after each enhancement",
    "low_disk": "waiting for room on the drive",
    "topaz_sign_in_expired": "waiting for you to sign in to the Topaz Video app",
}


def said(hold: str) -> str:
    return _WORDS.get(hold, hold)
