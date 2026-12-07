from __future__ import annotations

from gui import hold_words
from tasks import nonai_encode


def test_every_hold_on_a_start_has_words_of_its_own(tmp_path):
    checks = dict(nonai_encode.busy_checks(tmp_path / "cooldown", nonai_encode.EncodeSettings(),
                                           asked_for=False, ai_waiting=False))

    assert {hold: hold_words.said(hold) for hold in [*checks, nonai_encode.LOW_DISK]} == {
        "user_present": "waiting until you're away from the computer",
        "topaz_busy": "waiting for another Topaz enhancement to finish",
        "low_ram": "waiting for memory to free up",
        "ai_clips_waiting": "waiting for the newly downloaded AI videos, which go first",
        "cooldown": "waiting out the break Evolver takes after each enhancement",
        "low_disk": "waiting for room on the drive",
        "topaz_sign_in_expired": "waiting for you to sign in to the Topaz Video app",
    }
