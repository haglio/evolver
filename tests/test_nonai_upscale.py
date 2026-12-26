from __future__ import annotations

import json
import os
import sys
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

from app_support import funscript, topaz, video_probe
from app_support.video_names import partial_path

import config
from tasks import local_copy, nonai_encode, nonai_files, nonai_upscale
from tasks.pcloud_place import Upload
from tests.temp_helpers import (
    IDLE_SECONDS_AWAY,
    ORIGINAL,
    STARTED_UNDER,
    a_drive_that_is_not_there,
    ask_for,
    each_folder_on_a_drive_of_its_own,
    local_copy_of,
    make_video,
    non_ai_enhanced,
    non_ai_originals,
    override_config,
    probes,
    request_of,
    the_copy_finishes,
    workspace_temp_dir,
    write_job,
    write_sidecar,
)
from tests.temp_helpers import (
    nonai_library_overrides as library_overrides,
)
from util import (
    geometries,
    media_files,
    nonai_job,
    provenance,
    script_library,
    sidecar,
    video_kind,
)


class TestRunStartsAJob(unittest.TestCase):
    def _start_and_copy(self, overrides, mocks):
        video = make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")
        nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))
        copy = the_copy_finishes(overrides, mocks, video)
        return video, copy

    def test_a_start_only_copies_the_top_candidate_to_this_computer_and_returns_without_waiting(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            video = make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")

            stack, mocks = probes()
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert result.started == f"{ORIGINAL}lagoon/a.mp4"
            assert mocks["popen"].return_value.method_calls == []
            [launch] = mocks["popen"].call_args_list
            assert launch.args[0] == [
                str(Path(sys.executable).with_name("pythonw.exe")), local_copy.__file__, str(video),
                str(local_copy_of(overrides, f"{ORIGINAL}lagoon/a.mp4"))]

    def test_a_copy_still_being_made_is_not_encoded_yet(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            stack, mocks = probes()
            with override_config(**overrides), stack:
                self._start_and_copy(overrides, mocks)
                mocks["is_running"].return_value = True
                nonai_upscale.throttle_to_presence()
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert result.in_flight == f"{ORIGINAL}lagoon/a.mp4"
            assert mocks["popen"].call_count == 1

    def test_the_presence_poll_starts_the_encode_as_soon_as_the_copy_is_whole(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            stack, mocks = probes()
            with override_config(**overrides), stack:
                _video, copy = self._start_and_copy(overrides, mocks)
                nonai_upscale.throttle_to_presence()

            assert str(copy) in mocks["popen"].call_args.args[0]

    def test_a_finished_copy_waits_for_whatever_keeps_an_encode_from_starting(self):
        for busy, reading, free_again in (
                ("another Topaz encode", {"topaz_pids": (31337,)}, None),
                ("low memory", {"available_ram": 2.5}, ("available_ram", 64.0)),
                ("the user back at the computer", {"idle_seconds": 5.0}, ("idle_seconds", IDLE_SECONDS_AWAY))):
            with self.subTest(busy), workspace_temp_dir() as root:
                overrides = library_overrides(root)
                source, _tmp, _out = write_job(root, overrides, copying=True, tmp_bytes=None)
                stack, mocks = probes(**reading)
                with override_config(**overrides), stack:
                    the_copy_finishes(overrides, mocks, source)
                    nonai_upscale.throttle_to_presence()
                    result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

                    assert result.in_flight == f"{ORIGINAL}lagoon/busy.mp4"
                    mocks["popen"].assert_not_called()

                    if free_again is None:
                        mocks["running"].side_effect = list
                    else:
                        mocks[free_again[0]].return_value = free_again[1]
                    nonai_upscale.throttle_to_presence()

                    mocks["popen"].assert_called_once()

    def test_a_finished_copy_is_encoded_from_this_computer_and_never_from_the_library(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            stack, mocks = probes()
            with override_config(**overrides), stack:
                video, copy = self._start_and_copy(overrides, mocks)
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert result.in_flight == f"{ORIGINAL}lagoon/a.mp4"
            assert mocks["popen"].return_value.method_calls == []
            cmd = mocks["popen"].call_args.args[0]
            assert str(copy) in cmd
            assert str(video) not in cmd
            assert "-an" not in cmd
            assert "aac" in cmd
            filter_arg = cmd[cmd.index("-filter_complex") + 1]
            assert "w=3840:h=2160" in filter_arg
            assert "iris-2" in filter_arg

            job = json.loads(overrides["NONAI_JOB_STATE_FILE"].read_text(encoding="utf-8"))
            assert job["pid"] == 4242
            assert job["source"] == str(video)
            assert job["expected_duration"] == 100.0

    def test_the_encodes_log_gets_its_warnings_and_progress_and_no_readout_of_the_video(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            stack, mocks = probes()
            with override_config(**overrides), stack:
                self._start_and_copy(overrides, mocks)
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            cmd = mocks["popen"].call_args.args[0]
            assert cmd[cmd.index("-loglevel") + 1] == "warning"
            assert cmd.index("-stats") < cmd.index("-i")

    def test_an_unfinished_encode_is_written_outside_the_library_so_pcloud_never_syncs_it_half_made(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            stack, mocks = probes()
            with override_config(**overrides), stack:
                self._start_and_copy(overrides, mocks)
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            written_to = Path(mocks["popen"].call_args.args[0][-1])
            assert written_to.parent == overrides["NONAI_UNFINISHED_ENCODES_DIR"]
            assert written_to.parent.is_dir()

    def test_the_file_an_encode_writes_until_promotion_carries_no_video_extension(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            stack, mocks = probes()
            with override_config(**overrides), stack:
                self._start_and_copy(overrides, mocks)
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            job = json.loads(overrides["NONAI_JOB_STATE_FILE"].read_text(encoding="utf-8"))
            assert mocks["popen"].call_args.args[0][-1] == job["tmp"]
            assert not job["tmp"].lower().endswith(tuple(config.VIDEO_EXTENSIONS))

    def test_an_already_tagged_candidate_is_skipped_and_the_next_one_starts(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)
            make_video(non_ai / "lagoon" / "a tagged.mp4")
            fresh = make_video(non_ai / "lagoon" / "b fresh.mp4")

            stack, mocks = probes()
            mocks["videoai"].side_effect = ["Enhanced using iris-2", ""]
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert result.started == f"{ORIGINAL}lagoon/b fresh.mp4"
            assert str(fresh) in mocks["popen"].call_args.args[0]
            skip_list = overrides["NONAI_SKIP_LIST"].read_text(encoding="utf-8")
            assert f"{ORIGINAL}lagoon/a tagged.mp4\t" in skip_list

    def test_allow_start_false_starts_nothing(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")

            stack, mocks = probes()
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert result.started == ""
            assert result.pending == 1
            mocks["popen"].assert_not_called()

    def test_low_disk_defers_the_start(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")

            stack, mocks = probes(free_bytes=1)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert result.deferred_low_disk
            assert result.started == ""
            mocks["popen"].assert_not_called()

    def test_a_drive_with_30_gb_free_still_defers_the_start_leaving_room_for_sends(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")

            stack, mocks = probes(free_bytes=30 * 1024 ** 3)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert result.deferred_low_disk
            mocks["popen"].assert_not_called()


class TestStartGuards(unittest.TestCase):
    def _one_candidate(self, overrides):
        return make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")

    def test_a_running_topaz_process_defers_the_start(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            self._one_candidate(overrides)

            stack, mocks = probes(topaz_pids=(31337,))
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert result.started == ""
            assert result.start_deferred == "topaz_busy"
            mocks["popen"].assert_not_called()

    def test_low_available_ram_defers_the_start(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            self._one_candidate(overrides)

            stack, mocks = probes(available_ram=2.5)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert result.started == ""
            assert result.start_deferred == "low_ram"
            mocks["popen"].assert_not_called()

    def test_a_present_user_defers_the_start(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            self._one_candidate(overrides)

            stack, mocks = probes(idle_seconds=5.0)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert result.started == ""
            assert result.start_deferred == "user_present"
            mocks["popen"].assert_not_called()

    def test_an_expired_topaz_sign_in_defers_the_start(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            self._one_candidate(overrides)

            stack, mocks = probes()
            mocks["sign_in_expired"].return_value = True
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert result.started == ""
            assert result.start_deferred == "topaz_sign_in_expired"
            mocks["popen"].assert_not_called()

    def test_the_sign_in_is_only_checked_when_nothing_else_holds_the_start(self):
        for held in ({"topaz_pids": (31337,)}, {"idle_seconds": 5.0}):
            with self.subTest(held=sorted(held)), workspace_temp_dir() as root:
                overrides = library_overrides(root)
                self._one_candidate(overrides)

                stack, mocks = probes(**held)
                with override_config(**overrides), stack:
                    nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

                mocks["sign_in_expired"].assert_not_called()

    def test_an_idled_out_user_allows_the_start(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            self._one_candidate(overrides)

            stack, _mocks = probes(
                idle_seconds=nonai_encode.EncodeSettings().reading_pause_seconds + 60)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert result.started == f"{ORIGINAL}lagoon/a.mp4"
            assert result.start_deferred == ""

    def test_a_recent_encode_imposes_a_cooldown(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            self._one_candidate(overrides)
            overrides["NONAI_COOLDOWN_FILE"].write_text(
                json.dumps({"ended_at": time.time() - 60}), encoding="utf-8"
            )

            stack, mocks = probes()
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert result.started == ""
            assert result.start_deferred == "cooldown"
            mocks["popen"].assert_not_called()

    def test_an_old_cooldown_stamp_does_not_block(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            self._one_candidate(overrides)
            overrides["NONAI_COOLDOWN_FILE"].write_text(
                json.dumps({"ended_at": time.time() - nonai_encode.EncodeSettings().cooldown_minutes * 60 - 60}),
                encoding="utf-8",
            )

            stack, _mocks = probes()
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert result.started == f"{ORIGINAL}lagoon/a.mp4"
            assert result.start_deferred == ""


def no_answer_to_whoever_listens_for_one(answered):
    def probe(file, prober=video_probe.BEHIND_HIM):
        if prober.says_no_answer:
            raise video_probe.NoAnswer(str(file))
        return answered
    return unittest.mock.Mock(side_effect=probe)


def asked_listening_for_no_answer(probe) -> int:
    return sum(1 for call in probe.call_args_list if call.args[1:] and call.args[1].says_no_answer)


class TestAStartPCloudNeverAnswersAbout(unittest.TestCase):
    def test_lists_no_video_as_never_enhanced_and_tries_no_other_this_run(self):
        for unanswered in ("duration", "geometry", "videoai"):
            with self.subTest(unanswered=unanswered), workspace_temp_dir() as root:
                overrides = library_overrides(root)
                make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")
                make_video(non_ai_originals(overrides) / "lagoon" / "b.mp4")

                stack, mocks = probes()
                mocks[unanswered].side_effect = no_answer_to_whoever_listens_for_one(
                    mocks[unanswered].return_value).side_effect
                with override_config(**overrides), stack:
                    result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

                assert (result.started, result.start_deferred) == ("", "no_answer")
                mocks["popen"].assert_not_called()
                assert asked_listening_for_no_answer(mocks[unanswered]) == 1
                assert not overrides["NONAI_SKIP_LIST"].exists()
                assert not overrides["NONAI_ATTEMPTS_FILE"].exists()

    def test_the_video_you_asked_for_stays_asked_for(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            make_video(non_ai_originals(overrides) / "lagoon" / "b.mp4")
            ask_for(overrides, f"{ORIGINAL}lagoon/b.mp4")

            stack, mocks = probes(idle_seconds=5.0)
            mocks["duration"].side_effect = no_answer_to_whoever_listens_for_one(100.0).side_effect
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False, take_requests=True))

            assert (result.started, result.start_deferred) == ("", "no_answer")
            assert request_of(overrides) == nonai_job.Request(f"{ORIGINAL}lagoon/b.mp4", held_back="no_answer")
            assert not overrides["NONAI_SKIP_LIST"].exists()


class TestRunStartsWhatYouAskedFor(unittest.TestCase):
    def test_the_video_you_asked_for_starts_while_you_are_at_the_computer(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")
            make_video(non_ai_originals(overrides) / "lagoon" / "b.mp4")
            ask_for(overrides, f"{ORIGINAL}lagoon/b.mp4")

            stack, mocks = probes(idle_seconds=5.0)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False, take_requests=True))

            assert result.started == f"{ORIGINAL}lagoon/b.mp4"
            assert result.on_request
            mocks["popen"].assert_called_once()
            assert request_of(overrides) is None

    def test_a_run_too_stops_another_videos_encode_adopted_or_started_after_the_ask(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            _busy, tmp, _out = write_job(root, overrides)
            make_video(non_ai_originals(overrides) / "lagoon" / "b.mp4")
            ask_for(overrides, f"{ORIGINAL}lagoon/b.mp4")

            stack, mocks = probes(is_running=True, image=topaz.ffmpeg())
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False, take_requests=True))

            mocks["terminate"].assert_called_once_with(4242)
            assert not tmp.exists()
            assert result.stopped == f"{ORIGINAL}lagoon/busy.mp4"
            assert result.started == f"{ORIGINAL}lagoon/b.mp4"
            assert result.on_request

    def test_a_computer_short_of_memory_holds_it_back_and_says_so(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            make_video(non_ai_originals(overrides) / "lagoon" / "b.mp4")
            ask_for(overrides, f"{ORIGINAL}lagoon/b.mp4")

            stack, mocks = probes(available_ram=2.5)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False, take_requests=True))

            assert (result.started, result.start_deferred) == ("", "low_ram")
            mocks["popen"].assert_not_called()
            assert request_of(overrides) == nonai_job.Request(f"{ORIGINAL}lagoon/b.mp4", held_back="low_ram")

    def test_the_breather_after_the_last_encode_does_not_hold_it_back(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            make_video(non_ai_originals(overrides) / "lagoon" / "b.mp4")
            ask_for(overrides, f"{ORIGINAL}lagoon/b.mp4")
            nonai_job.stamp_encode_ended(overrides["NONAI_COOLDOWN_FILE"])

            stack, _mocks = probes()
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False, take_requests=True))

            assert result.started == f"{ORIGINAL}lagoon/b.mp4"

    def test_a_nearly_full_drive_holds_it_back_and_says_so(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            make_video(non_ai_originals(overrides) / "lagoon" / "b.mp4")
            ask_for(overrides, f"{ORIGINAL}lagoon/b.mp4")

            stack, mocks = probes(free_bytes=10)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False, take_requests=True))

            assert result.started == ""
            assert result.deferred_low_disk
            mocks["popen"].assert_not_called()
            assert request_of(overrides).held_back == "low_disk"

    def test_a_video_that_has_left_the_queue_stops_being_waited_for(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")
            ask_for(overrides, f"{ORIGINAL}lagoon/gone.mp4")

            stack, mocks = probes()
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False, take_requests=True))

            assert result.started == ""
            mocks["popen"].assert_not_called()
            assert request_of(overrides) is None


class TestAnEncodeYouAskedForRunsOn(unittest.TestCase):
    def test_a_present_user_does_not_park_it(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides, on_request=True)

            stack, mocks = probes(is_running=True, idle_seconds=5.0)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False, presence_managed=True))

            assert result.in_flight == f"{ORIGINAL}lagoon/busy.mp4"
            assert not result.suspended
            assert result.on_request
            mocks["suspend"].assert_not_called()

    def test_the_fast_presence_poll_leaves_it_alone_too(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides, on_request=True)

            stack, mocks = probes(is_running=True, idle_seconds=5.0)
            with override_config(**overrides), stack:
                changed = nonai_upscale.throttle_to_presence()

            assert changed == ""
            mocks["suspend"].assert_not_called()

    def test_the_idle_time_toggle_being_off_does_not_kill_it(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            _source, tmp, _out = write_job(root, overrides, on_request=True)

            stack, mocks = probes(is_running=True, image=topaz.ffmpeg())
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False, stop=True))

            assert result.in_flight == f"{ORIGINAL}lagoon/busy.mp4"
            assert result.stopped == ""
            mocks["terminate"].assert_not_called()
            assert tmp.exists()


class TestRunStopsAJob(unittest.TestCase):
    def test_stop_kills_the_running_encode_without_penalizing_the_video(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            _source, tmp, out = write_job(root, overrides)
            overrides["NONAI_ATTEMPTS_FILE"].write_text(
                json.dumps({f"{ORIGINAL}lagoon/busy.mp4": 1}), encoding="utf-8"
            )
            make_video(non_ai_originals(overrides) / "lagoon" / "next.mp4")

            stack, mocks = probes(is_running=True, image=topaz.ffmpeg())
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True, stop=True))

            mocks["terminate"].assert_called_once_with(4242)
            mocks["popen"].assert_not_called()
            assert result.stopped == f"{ORIGINAL}lagoon/busy.mp4"
            assert result.failed == ""
            assert result.started == ""
            assert not tmp.exists()
            assert not out.exists()
            assert not overrides["NONAI_JOB_STATE_FILE"].exists()
            attempts = json.loads(overrides["NONAI_ATTEMPTS_FILE"].read_text(encoding="utf-8"))
            assert f"{ORIGINAL}lagoon/busy.mp4" not in attempts
            assert not overrides["NONAI_SKIP_LIST"].exists()

    def test_stop_still_promotes_an_encode_that_already_finished(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            _source, _tmp, out = write_job(root, overrides, expected=100.0)

            stack, mocks = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False, stop=True))

            mocks["terminate"].assert_not_called()
            assert result.promoted == f"{ORIGINAL}lagoon/busy.mp4"
            assert out.exists()


JOB_KEYS_AT_START = {"pid", "source", "tmp", "out", "expected_duration", "started_at",
                     "provenance", "process_started"}
FREEZE_KEYS = {"suspended", "suspended_at", "suspended_seconds"}
JOB_KEYS_ON_ADOPTION = JOB_KEYS_AT_START | FREEZE_KEYS


class TestAJobFileARunningEncodeWroteIsReadBackByTheseKeys(unittest.TestCase):
    def test_a_started_encode_writes_exactly_these_keys(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            video = make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")

            stack, mocks = probes()
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))
                copying = json.loads(
                    overrides["NONAI_JOB_STATE_FILE"].read_text(encoding="utf-8"))
                the_copy_finishes(overrides, mocks, video)
                nonai_upscale.throttle_to_presence()

            assert set(copying) == JOB_KEYS_AT_START | {"copying"}
            written = json.loads(
                overrides["NONAI_JOB_STATE_FILE"].read_text(encoding="utf-8"))
            assert set(written) == JOB_KEYS_AT_START

    def test_an_encode_started_on_request_adds_only_the_mark_that_says_so(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            video = make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")
            ask_for(overrides, f"{ORIGINAL}lagoon/a.mp4")

            stack, mocks = probes()
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False, take_requests=True))
                the_copy_finishes(overrides, mocks, video)
                nonai_upscale.throttle_to_presence()

            written = json.loads(
                overrides["NONAI_JOB_STATE_FILE"].read_text(encoding="utf-8"))
            assert set(written) == JOB_KEYS_AT_START | {"on_request"}
            assert written["on_request"] is True

    def test_an_adopted_encode_writes_exactly_these(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)
            source = make_video(non_ai / "lagoon" / "busy.mp4")
            tmp = (overrides["NONAI_UNFINISHED_ENCODES_DIR"] / "busy.partial.deadbeefcafe")
            make_video(tmp)
            arguments = topaz.command(
                source, tmp, topaz.framed(topaz.NON_AI_UPSCALE, geometries.LANDSCAPE))

            stack, _ = probes(topaz_pids=(31337,), arguments=arguments, duration=581.0)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            written = json.loads(
                overrides["NONAI_JOB_STATE_FILE"].read_text(encoding="utf-8"))
            assert set(written) == JOB_KEYS_ON_ADOPTION

    def test_an_encode_adopted_while_it_reads_a_copy_is_the_originals(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            source = make_video(non_ai_originals(overrides) / "lagoon" / "busy.mp4")
            copy = local_copy_of(overrides, f"{ORIGINAL}lagoon/busy.mp4")
            tmp = make_video(overrides["NONAI_UNFINISHED_ENCODES_DIR"] / "busy.partial.deadbeefcafe")
            arguments = topaz.command(
                copy, tmp, topaz.framed(topaz.NON_AI_UPSCALE, geometries.LANDSCAPE))

            stack, _ = probes(topaz_pids=(31337,), arguments=arguments)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            written = json.loads(
                overrides["NONAI_JOB_STATE_FILE"].read_text(encoding="utf-8"))
            assert written["source"] == str(source)

    def test_suspending_and_resuming_add_no_keys_of_their_own(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides)

            stack, _ = probes(is_running=True, idle_seconds=5.0)
            with override_config(**overrides), stack:
                nonai_upscale.throttle_to_presence()

            written = json.loads(
                overrides["NONAI_JOB_STATE_FILE"].read_text(encoding="utf-8"))
            assert set(written) == JOB_KEYS_ON_ADOPTION


    def test_an_encode_waiting_for_its_upload_adds_only_the_mark_that_says_it_was_written(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides)

            stack, _ = probes(is_running=False, duration=100.0, upload=Upload.UNFINISHED)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            written = json.loads(
                overrides["NONAI_JOB_STATE_FILE"].read_text(encoding="utf-8"))
            assert set(written) == JOB_KEYS_ON_ADOPTION | {"written"}
            assert written["written"] is True


class TestWhatMadeTheUpscale(unittest.TestCase):
    def test_a_started_encode_keeps_the_stamp_of_the_settings_and_code_that_started_it(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")

            stack, _ = probes()
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            stamp = json.loads(
                overrides["NONAI_JOB_STATE_FILE"].read_text(encoding="utf-8"))["provenance"]
            assert (stamp["app"], stamp[provenance.METHOD], stamp[provenance.METHOD_VERSION]) == ("evolver", "non_ai_upscale", topaz.NON_AI_UPSCALE.version)

    def test_a_promoted_upscale_files_the_stamp_its_encode_started_under(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            _source, _tmp, out = write_job(root, overrides, expected=100.0)

            stack, _ = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

                stamps = sidecar.read(sidecar.sidecar_path(out)).get(provenance.BLOCK)
            assert stamps == {provenance.UPSCALE_NON_AI: STARTED_UNDER}

    def test_a_promoted_upscale_keeps_the_date_of_the_video_it_redid(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            source, _tmp, out = write_job(root, overrides, expected=100.0)
            made = 1_600_000_000
            os.utime(source, (made, made))

            stack, _ = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert out.stat().st_mtime == made

    def test_a_promoted_upscale_takes_its_video_off_the_pin_list(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides, expected=100.0)
            make_video(non_ai_originals(overrides) / "lagoon" / "next.mp4")
            overrides["NONAI_PIN_LIST"].write_text(
                f"{ORIGINAL}lagoon/busy.mp4\n{ORIGINAL}lagoon/next.mp4\n", encoding="utf-8")

            stack, _ = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert overrides["NONAI_PIN_LIST"].read_text(encoding="utf-8").splitlines() == [f"{ORIGINAL}lagoon/next.mp4"]

    def test_an_encode_started_before_stamps_were_kept_files_one_that_says_so(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            _source, _tmp, out = write_job(root, overrides, expected=100.0, stamp=None)

            stack, _ = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

                stamps = sidecar.read(sidecar.sidecar_path(out)).get(provenance.BLOCK)
            assert stamps == {provenance.UPSCALE_NON_AI: provenance.reconstructed("evolver", method="non_ai_upscale")}


class TestOrphanAdoption(unittest.TestCase):

    def test_a_lone_topaz_process_is_adopted_back_into_a_job(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)
            source = make_video(non_ai / "lagoon" / "busy.mp4")
            processed = non_ai_enhanced(overrides) / "lagoon"
            tmp = overrides["NONAI_UNFINISHED_ENCODES_DIR"] / "busy.partial.deadbeefcafe"
            make_video(tmp)
            arguments = topaz.command(
                source, tmp, topaz.framed(topaz.NON_AI_UPSCALE, geometries.LANDSCAPE))

            stack, mocks = probes(topaz_pids=(31337,), arguments=arguments, duration=581.0)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert result.in_flight == f"{ORIGINAL}lagoon/busy.mp4"
            mocks["popen"].assert_not_called()
            job = json.loads(overrides["NONAI_JOB_STATE_FILE"].read_text(encoding="utf-8"))
            assert job["pid"] == 31337
            assert job["source"] == str(source)
            assert job["tmp"] == str(tmp)
            assert job["out"] == str(processed / "busy_apo8_iris2.mp4")

    def test_an_adopted_encode_left_frozen_by_a_crash_is_thawed(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            stack, mocks = self._adopting(overrides)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            mocks["resume"].assert_called_once_with(31337)

    def test_an_adopted_encodes_runtime_is_counted_from_its_adoption(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            stack, _ = self._adopting(overrides)
            before = time.time()
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            job = json.loads(overrides["NONAI_JOB_STATE_FILE"].read_text(encoding="utf-8"))
            assert before <= job["started_at"] <= time.time()

    @staticmethod
    def _adopting(overrides):
        non_ai = non_ai_originals(overrides)
        source = make_video(non_ai / "lagoon" / "busy.mp4")
        tmp = make_video(overrides["NONAI_UNFINISHED_ENCODES_DIR"] / "busy.partial.deadbeefcafe")
        arguments = topaz.command(
            source, tmp, topaz.framed(topaz.NON_AI_UPSCALE, geometries.LANDSCAPE))
        return probes(topaz_pids=(31337,), arguments=arguments, duration=581.0)

    def test_multiple_topaz_processes_are_not_adopted(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")

            stack, mocks = probes(topaz_pids=(111, 222))
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert not overrides["NONAI_JOB_STATE_FILE"].exists()
            assert result.start_deferred == "topaz_busy"
            mocks["popen"].assert_not_called()

    def test_a_foreign_topaz_process_blocks_starts_but_is_not_adopted(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")

            stack, mocks = probes(
                topaz_pids=(31337,),
                arguments=(r"C:\Program Files\Topaz Labs LLC\Topaz Video\ffmpeg.exe", "-i",
                           r"D:\gui\in.mp4", r"D:\gui\out.mp4"),
            )
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert not overrides["NONAI_JOB_STATE_FILE"].exists()
            assert result.start_deferred == "topaz_busy"
            mocks["popen"].assert_not_called()


class TestPresenceThrottle(unittest.TestCase):
    def test_a_present_user_freezes_the_in_flight_encode_rather_than_ending_it(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            _source, tmp, _ = write_job(root, overrides)

            stack, mocks = probes(is_running=True, idle_seconds=5.0)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True, presence_managed=True))

            mocks["suspend"].assert_called_once_with(4242)
            mocks["terminate"].assert_not_called()
            assert result.in_flight == f"{ORIGINAL}lagoon/busy.mp4"
            assert result.suspended
            assert tmp.exists()
            job = json.loads(overrides["NONAI_JOB_STATE_FILE"].read_text(encoding="utf-8"))
            assert job["suspended"]

    def test_an_already_suspended_encode_is_not_suspended_again(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides, suspended=True, suspended_at=time.time() - 30)

            stack, mocks = probes(is_running=True, idle_seconds=5.0)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True, presence_managed=True))

            mocks["suspend"].assert_not_called()
            assert result.suspended

    def test_an_idle_user_resumes_a_suspended_encode(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides, suspended=True, suspended_at=time.time() - 120,
                      suspended_seconds=60.0)

            stack, mocks = probes(is_running=True, idle_seconds=10_000.0, duration=None)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True, presence_managed=True))

            mocks["resume"].assert_called_once_with(4242)
            assert not result.suspended
            job = json.loads(overrides["NONAI_JOB_STATE_FILE"].read_text(encoding="utf-8"))
            assert not job["suspended"]
            assert job["suspended_seconds"] > 170.0

    def test_suspended_time_is_not_charged_against_the_runtime_cap(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(
                root, overrides,
                started_seconds_ago=nonai_encode.EncodeSettings().max_runtime_hours * 3600 + 3600,
                suspended_seconds=2 * 3600,
            )

            stack, mocks = probes(is_running=True, idle_seconds=10_000.0, duration=None,
                                  image=topaz.ffmpeg())
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False, presence_managed=True))

            mocks["terminate"].assert_not_called()
            assert result.in_flight == f"{ORIGINAL}lagoon/busy.mp4"

    def test_headless_mode_leaves_a_present_users_encode_running(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides)

            stack, mocks = probes(is_running=True, idle_seconds=5.0)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False, presence_managed=False))

            mocks["suspend"].assert_not_called()
            assert result.in_flight == f"{ORIGINAL}lagoon/busy.mp4"
            assert not result.suspended


class TestThrottleToPresence(unittest.TestCase):
    def test_suspends_a_running_encode_when_the_user_returns(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides)

            stack, mocks = probes(is_running=True, idle_seconds=5.0)
            with override_config(**overrides), stack:
                changed = nonai_upscale.throttle_to_presence()

            assert changed == "suspended"
            mocks["suspend"].assert_called_once_with(4242)
            job = json.loads(overrides["NONAI_JOB_STATE_FILE"].read_text(encoding="utf-8"))
            assert job["suspended"]

    def test_resumes_a_suspended_encode_when_the_user_idles_out(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides, suspended=True, suspended_at=time.time() - 30)

            stack, mocks = probes(is_running=True, idle_seconds=10_000.0)
            with override_config(**overrides), stack:
                changed = nonai_upscale.throttle_to_presence()

            assert changed == "resumed"
            mocks["resume"].assert_called_once_with(4242)
            job = json.loads(overrides["NONAI_JOB_STATE_FILE"].read_text(encoding="utf-8"))
            assert not job["suspended"]

    def test_no_change_when_presence_already_matches_state(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides)

            stack, mocks = probes(is_running=True, idle_seconds=10_000.0)
            with override_config(**overrides), stack:
                changed = nonai_upscale.throttle_to_presence()

            assert changed == ""
            mocks["suspend"].assert_not_called()
            mocks["resume"].assert_not_called()

    def test_does_nothing_without_a_live_job(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)

            stack, mocks = probes(idle_seconds=5.0)
            with override_config(**overrides), stack:
                changed = nonai_upscale.throttle_to_presence()

            assert changed == ""
            mocks["suspend"].assert_not_called()

    def test_a_poll_never_starts_an_encode_though_a_video_waits_and_the_user_is_away(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")

            stack, mocks = probes(idle_seconds=10_000.0)
            with override_config(**overrides), stack:
                nonai_upscale.throttle_to_presence()

            mocks["popen"].assert_not_called()
            assert not overrides["NONAI_JOB_STATE_FILE"].exists()

    def test_ignores_a_job_whose_process_has_died(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides)

            stack, mocks = probes(is_running=False, idle_seconds=5.0)
            with override_config(**overrides), stack:
                changed = nonai_upscale.throttle_to_presence()

            assert changed == ""
            mocks["suspend"].assert_not_called()

    def test_a_poll_on_the_windows_thread_passes_at_once_while_a_run_has_the_encode_in_hand(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides)
            answered = []
            poll = threading.Thread(
                target=lambda: answered.append(nonai_upscale.throttle_to_presence()),
                daemon=True)

            stack, mocks = probes(is_running=True, idle_seconds=5.0)
            with override_config(**overrides), stack:
                nonai_files.run_poll_and_window_lock.acquire()
                try:
                    poll.start()
                    poll.join(timeout=2)
                    passed_while_held = not poll.is_alive()
                finally:
                    nonai_files.run_poll_and_window_lock.release()
                    poll.join(timeout=10)

            assert passed_while_held
            assert answered == [""]
            mocks["suspend"].assert_not_called()


class TestEachFileIsTheParameterGivenAndTheConfiguredOneIsLeftUntouched(unittest.TestCase):
    def test_a_start_writes_its_record_and_attempt_where_the_parameters_point(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            elsewhere = root / "elsewhere"
            make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")

            stack, _ = probes()
            with override_config(**overrides), stack:
                result = nonai_upscale.run(
                    nonai_upscale.RunMode(allow_start=True),
                    files=nonai_upscale.StageFiles.configured(
                        job=elsewhere / "job.json",
                        attempts=elsewhere / "attempts.json",
                        cooldown=elsewhere / "cooldown.json"))

            assert result.started == f"{ORIGINAL}lagoon/a.mp4"
            assert (elsewhere / "job.json").is_file()
            assert json.loads((elsewhere / "attempts.json").read_text(encoding="utf-8")) == {f"{ORIGINAL}lagoon/a.mp4": 1}
            assert not overrides["NONAI_JOB_STATE_FILE"].exists()
            assert not overrides["NONAI_ATTEMPTS_FILE"].exists()

    def test_a_conclusion_stamps_the_cooldown_file_the_parameter_names(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            elsewhere = root / "elsewhere"
            write_job(root, overrides, expected=100.0, job_file=elsewhere / "job.json")

            stack, _ = probes(is_running=False, duration=99.5)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(
                    nonai_upscale.RunMode(allow_start=False),
                    files=nonai_upscale.StageFiles.configured(
                        job=elsewhere / "job.json",
                        attempts=elsewhere / "attempts.json",
                        cooldown=elsewhere / "cooldown.json"))

            assert result.promoted == f"{ORIGINAL}lagoon/busy.mp4"
            assert "ended_at" in json.loads((elsewhere / "cooldown.json").read_text(encoding="utf-8"))
            assert not overrides["NONAI_COOLDOWN_FILE"].exists()

    def test_a_refused_start_is_recorded_in_the_skip_list_it_is_given(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            elsewhere = root / "elsewhere"
            elsewhere.mkdir()
            make_video(non_ai_originals(overrides) / "lagoon" / "a.mp4")

            stack, _ = probes(videoai="apo8")
            with override_config(**overrides), stack:
                result = nonai_upscale.run(
                    nonai_upscale.RunMode(allow_start=True),
                    files=nonai_upscale.StageFiles.configured(
                        job=elsewhere / "job.json",
                        attempts=elsewhere / "attempts.json",
                        cooldown=elsewhere / "cooldown.json",
                        skip_list=elsewhere / "skip.txt",
                        pin_list=elsewhere / "next.txt",
                        watch_stats=elsewhere / "watch.json"))

            assert result.started == ""
            assert (elsewhere / "skip.txt").read_text(encoding="utf-8").splitlines() == [f"{ORIGINAL}lagoon/a.mp4\talready carries a Topaz videoai tag"]
            assert not overrides["NONAI_SKIP_LIST"].exists()

    def test_the_pin_list_it_is_given_decides_which_clip_starts(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            elsewhere = root / "elsewhere"
            elsewhere.mkdir()
            non_ai = non_ai_originals(overrides)
            make_video(non_ai / "lagoon" / "first alphabetically.mp4")
            make_video(non_ai / "lagoon" / "last alphabetically.mp4")
            (elsewhere / "next.txt").write_text(
                f"{ORIGINAL}lagoon/last alphabetically.mp4\n", encoding="utf-8")

            stack, _ = probes()
            with override_config(**overrides), stack:
                result = nonai_upscale.run(
                    nonai_upscale.RunMode(allow_start=True),
                    files=nonai_upscale.StageFiles.configured(
                        job=elsewhere / "job.json",
                        attempts=elsewhere / "attempts.json",
                        cooldown=elsewhere / "cooldown.json",
                        skip_list=elsewhere / "skip.txt",
                        pin_list=elsewhere / "next.txt",
                        watch_stats=elsewhere / "watch.json"))

            assert result.started == f"{ORIGINAL}lagoon/last alphabetically.mp4"

    def test_the_watch_stats_file_it_is_given_decides_which_clip_starts(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            elsewhere = root / "elsewhere"
            elsewhere.mkdir()
            non_ai = non_ai_originals(overrides)
            make_video(non_ai / "lagoon" / "a.mp4")
            watched = make_video(non_ai / "lagoon" / "z.mp4")
            (elsewhere / "watch.json").write_text(json.dumps({
                str(watched).lower(): {"completions": 5, "skips": 0, "locks": 0},
            }), encoding="utf-8")

            stack, _ = probes()
            with override_config(**overrides), stack:
                result = nonai_upscale.run(
                    nonai_upscale.RunMode(allow_start=True),
                    files=nonai_upscale.StageFiles.configured(
                        job=elsewhere / "job.json",
                        attempts=elsewhere / "attempts.json",
                        cooldown=elsewhere / "cooldown.json",
                        skip_list=elsewhere / "skip.txt",
                        pin_list=elsewhere / "next.txt",
                        watch_stats=elsewhere / "watch.json"))

            assert result.started == f"{ORIGINAL}lagoon/z.mp4"

    def test_the_presence_throttle_parks_the_job_file_it_is_given(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            elsewhere = root / "elsewhere"
            write_job(root, overrides, job_file=elsewhere / "job.json")

            stack, mocks = probes(is_running=True, idle_seconds=5.0)
            with override_config(**overrides), stack:
                changed = nonai_upscale.throttle_to_presence(
                    job_file=elsewhere / "job.json")

            assert changed == "suspended"
            mocks["suspend"].assert_called_once_with(4242)
            job = json.loads((elsewhere / "job.json").read_text(encoding="utf-8"))
            assert job["suspended"]
            assert not overrides["NONAI_JOB_STATE_FILE"].exists()


class TestPortraitTargets(unittest.TestCase):
    def test_portrait_video_gets_swapped_target_edges(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            video = make_video(non_ai_originals(overrides) / "lagoon" / "tall.mp4")

            stack, mocks = probes(geometry="portrait")
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))
                the_copy_finishes(overrides, mocks, video)
                nonai_upscale.throttle_to_presence()

            cmd = mocks["popen"].call_args.args[0]
            filter_arg = cmd[cmd.index("-filter_complex") + 1]
            assert "w=2160:h=3840" in filter_arg


class TestRunSupervisesAJob(unittest.TestCase):
    def test_live_job_reports_in_flight_and_blocks_new_starts(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            _source, tmp, _ = write_job(root, overrides)
            make_video(non_ai_originals(overrides) / "lagoon" / "next.mp4")

            stack, mocks = probes(is_running=True)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert result.in_flight == f"{ORIGINAL}lagoon/busy.mp4"
            assert result.started == ""
            mocks["popen"].assert_not_called()
            assert tmp.exists()
            assert overrides["NONAI_JOB_STATE_FILE"].exists()

    def test_live_job_reports_percent_encoded_so_far(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides, expected=200.0)

            stack, _ = probes(is_running=True, duration=75.0)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert result.in_flight_percent == 38

    def test_live_job_percent_is_none_when_the_partial_is_unreadable(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides, expected=200.0)

            stack, _ = probes(is_running=True, duration=None)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert result.in_flight == f"{ORIGINAL}lagoon/busy.mp4"
            assert result.in_flight_percent is None

    def test_a_finished_job_files_its_original_in_the_archive(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=root / "archive")
            source, tmp, out = write_job(root, overrides, expected=100.0)

            stack, _mocks = probes(is_running=False, duration=99.5)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert result.promoted == f"{ORIGINAL}lagoon/busy.mp4"
            assert result.failed == ""
            assert out.exists()
            assert not tmp.exists()
            assert not source.exists()
            assert (root / "archive" / ORIGINAL / "lagoon" / "busy.mp4").exists()
            assert not overrides["NONAI_JOB_STATE_FILE"].exists()

    def test_promote_without_an_archive_leaves_the_original_in_place(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            source, _tmp, out = write_job(root, overrides, expected=100.0)

            stack, _ = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert result.promoted == f"{ORIGINAL}lagoon/busy.mp4"
            assert out.exists()
            assert source.exists()

    def test_a_finished_encode_gets_its_index_in_front_before_it_takes_its_place(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            _source, tmp, out = write_job(root, overrides, expected=100.0)

            stack, _ = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack, \
                    unittest.mock.patch("tasks.nonai_upscale.put_the_index_in_front",
                          side_effect=lambda video: video.write_bytes(b"index in front")) as rewrite:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            rewrite.assert_called_once_with(tmp)
            assert out.read_bytes() == b"index in front"

    def test_an_encode_that_died_partway_and_will_be_tried_again_is_no_failure_yet(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            source, tmp, out = write_job(root, overrides, expected=100.0)

            stack, _mocks = probes(is_running=False, duration=42.0)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert result.ok
            assert result.promoted == ""
            assert not out.exists()
            assert not tmp.exists()
            assert source.exists()
            assert not overrides["NONAI_SKIP_LIST"].exists()
            assert not overrides["NONAI_JOB_STATE_FILE"].exists()

    def test_a_long_video_missing_its_last_ten_seconds_died_partway(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            source, _tmp, out = write_job(root, overrides, expected=2000.0)

            stack, _mocks = probes(is_running=False, duration=1990.0)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert result.promoted == ""
            assert not out.exists()
            assert source.exists()

    def test_an_encode_that_died_partway_logs_the_last_words_its_ffmpeg_wrote(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides, expected=100.0)
            overrides["NONAI_FFMPEG_LOG"].write_text(
                "[tvai_fi @ 01] an early warning\n"
                + "".join(f"frame={n} time=00:00:{n:02d}\r" for n in range(30))
                + "\n[tvai_fi @ 01] the graphics card ran out of memory\n",
                encoding="utf-8")

            stack, _mocks = probes(is_running=False, duration=42.0)
            with override_config(**overrides), stack, \
                    self.assertLogs("tasks.nonai_encode", level="ERROR") as logged:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            said = "\n".join(logged.output)
            assert "frame=29 time=00:00:29" in said
            assert "the graphics card ran out of memory" in said
            assert "frame=3 " not in said

    def test_a_restart_an_encode_or_its_copy_cannot_outlive_starts_it_over_without_counting_as_failed(self):
        for restarted, copying in (("computer_started_at", False), ("computer_started_at", True),
                                   ("pcloud_started_at", True)):
            with self.subTest(restarted, copying=copying), workspace_temp_dir() as root:
                overrides = library_overrides(root)
                source, tmp, out = write_job(root, overrides, expected=100.0, copying=copying,
                                             started_seconds_ago=10.0**9)
                overrides["NONAI_ATTEMPTS_FILE"].write_text(
                    json.dumps({f"{ORIGINAL}lagoon/busy.mp4": 1}), encoding="utf-8")

                stack, _mocks = probes(is_running=False, duration=80.0, **{restarted: 10.0**9})
                with override_config(**overrides), stack, \
                        self.assertNoLogs("tasks", level="ERROR"):
                    result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

                assert result.failed == ""
                assert result.promoted == ""
                assert not tmp.exists()
                assert not out.exists()
                assert source.exists()
                assert not overrides["NONAI_JOB_STATE_FILE"].exists()
                assert json.loads(overrides["NONAI_ATTEMPTS_FILE"].read_text(encoding="utf-8")) == {}

    def test_pcloud_restarting_while_a_video_is_encoded_from_its_copy_costs_nothing(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            source, _tmp, out = write_job(root, overrides, started_seconds_ago=10.0**9)

            stack, _mocks = probes(is_running=False, pcloud_started_at=10.0**9)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert result.promoted == f"{ORIGINAL}lagoon/{source.name}"
            assert out.exists()

    def test_an_encode_that_dies_partway_is_a_failure_whatever_pcloud_did_meanwhile(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides, started_seconds_ago=10.0**9)
            overrides["NONAI_ATTEMPTS_FILE"].write_text(
                json.dumps({f"{ORIGINAL}lagoon/busy.mp4": nonai_encode.EncodeSettings().max_attempts}),
                encoding="utf-8")

            stack, _mocks = probes(is_running=False, duration=80.0, pcloud_started_at=10.0**9)
            with override_config(**overrides), stack, self.assertLogs("tasks", level="ERROR"):
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert result.failed == f"{ORIGINAL}lagoon/busy.mp4"

    def test_a_copy_that_ended_without_a_file_counts_as_a_failed_attempt(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides, copying=True, tmp_bytes=None)
            overrides["NONAI_ATTEMPTS_FILE"].write_text(
                json.dumps({f"{ORIGINAL}lagoon/busy.mp4": nonai_encode.EncodeSettings().max_attempts}),
                encoding="utf-8")

            stack, mocks = probes(is_running=False, duration=None)
            with override_config(**overrides), stack, self.assertLogs("tasks", level="ERROR"):
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert result.failed == f"{ORIGINAL}lagoon/busy.mp4"
            assert not overrides["NONAI_JOB_STATE_FILE"].exists()
            mocks["popen"].assert_not_called()

    def test_turning_enhancing_off_ends_a_copy_still_being_made(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides, copying=True, tmp_bytes=None)

            stack, mocks = probes(is_running=True, image="python.exe")
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False, stop=True))

            assert result.stopped == f"{ORIGINAL}lagoon/busy.mp4"
            mocks["terminate"].assert_called_once_with(4242)

    def test_turning_enhancing_off_drops_a_finished_copy_unencoded(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            source, _tmp, _out = write_job(root, overrides, copying=True, tmp_bytes=None)

            stack, mocks = probes()
            with override_config(**overrides), stack:
                the_copy_finishes(overrides, mocks, source)
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False, stop=True))

            assert result.stopped == f"{ORIGINAL}lagoon/busy.mp4"
            mocks["popen"].assert_not_called()
            mocks["terminate"].assert_not_called()

    def test_the_copy_being_encoded_stays_and_every_spent_one_is_deleted(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            source, _tmp, _out = write_job(root, overrides)
            spent = make_video(local_copy_of(overrides, f"{ORIGINAL}lagoon/spent.mp4"))

            stack, mocks = probes()
            with override_config(**overrides), stack:
                in_use = the_copy_finishes(overrides, mocks, source)
                mocks["is_running"].return_value = True
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert in_use.exists()
            assert not spent.exists()

    def test_a_half_made_copy_is_left_to_the_program_making_it(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides, copying=True, tmp_bytes=None)
            half_made = make_video(local_copy_of(overrides, f"{ORIGINAL}lagoon/busy.mp4.part"))

            stack, _mocks = probes(is_running=True)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert half_made.exists()

    def test_only_the_third_failure_of_one_video_gives_it_up(self):
        given_up = []
        for failures in (1, 2, 3):
            with workspace_temp_dir() as root:
                overrides = library_overrides(root)
                write_job(root, overrides, expected=100.0)
                overrides["NONAI_ATTEMPTS_FILE"].write_text(
                    json.dumps({f"{ORIGINAL}lagoon/busy.mp4": failures}), encoding="utf-8")

                stack, _mocks = probes(is_running=False, duration=None)
                with override_config(**overrides), stack:
                    result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

                given_up.append(result.failed)

        assert given_up == ["", "", f"{ORIGINAL}lagoon/busy.mp4"]

    def test_a_final_failed_attempt_lands_in_the_skip_list(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            _source, _tmp, _out = write_job(root, overrides, expected=100.0)
            overrides["NONAI_ATTEMPTS_FILE"].write_text(
                json.dumps({f"{ORIGINAL}lagoon/busy.mp4": nonai_encode.EncodeSettings().max_attempts}),
                encoding="utf-8",
            )

            stack, _mocks = probes(is_running=False, duration=None)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert result.failed == f"{ORIGINAL}lagoon/busy.mp4"
            skip_list = overrides["NONAI_SKIP_LIST"].read_text(encoding="utf-8")
            assert f"{ORIGINAL}lagoon/busy.mp4\t" in skip_list
            attempts = json.loads(overrides["NONAI_ATTEMPTS_FILE"].read_text(encoding="utf-8"))
            assert f"{ORIGINAL}lagoon/busy.mp4" not in attempts

    def test_overrunning_ffmpeg_is_terminated_and_concluded(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            _source, _tmp, _out = write_job(
                root, overrides,
                started_seconds_ago=nonai_encode.EncodeSettings().max_runtime_hours * 3600 + 60,
            )

            stack, mocks = probes(is_running=True, duration=1.0,
                                  image=topaz.ffmpeg())
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            mocks["terminate"].assert_called_once_with(4242)
            assert result.promoted == ""
            assert result.in_flight == ""
            assert not overrides["NONAI_JOB_STATE_FILE"].exists()

    def test_a_concluded_encode_stamps_the_cooldown_but_a_user_stop_does_not(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides, expected=100.0)

            stack, _ = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))
            assert overrides["NONAI_COOLDOWN_FILE"].exists()

            overrides["NONAI_COOLDOWN_FILE"].unlink()
            write_job(root, overrides)
            stack, _ = probes(is_running=True, image=topaz.ffmpeg())
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False, stop=True))
            assert not overrides["NONAI_COOLDOWN_FILE"].exists()

    def test_low_disk_mid_flight_stops_the_encode_without_penalty(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            _source, tmp, _out = write_job(root, overrides)

            stack, mocks = probes(is_running=True, image=topaz.ffmpeg(), free_bytes=1)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            mocks["terminate"].assert_called_once_with(4242)
            assert result.deferred_low_disk
            assert result.stopped == f"{ORIGINAL}lagoon/busy.mp4"
            assert result.failed == ""
            assert not tmp.exists()
            assert not overrides["NONAI_SKIP_LIST"].exists()
            assert not overrides["NONAI_JOB_STATE_FILE"].exists()

    def test_orphaned_partials_are_swept_but_the_live_jobs_tmp_survives(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            _source, tmp, _out = write_job(root, overrides)
            orphan = partial_path(tmp.parent, "old")
            orphan.write_bytes(b"partial")

            stack, _ = probes(is_running=True)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert not orphan.exists()
            assert tmp.exists()

    def test_recycled_pid_is_never_terminated(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(
                root, overrides,
                started_seconds_ago=nonai_encode.EncodeSettings().max_runtime_hours * 3600 + 60,
            )

            stack, mocks = probes(is_running=True, duration=1.0,
                                  image=r"C:\Windows\notepad.exe")
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            mocks["terminate"].assert_not_called()


class TestAnArchiveThatCannotBeReached(unittest.TestCase):
    def test_a_finished_encode_waits_with_its_original_and_its_output_where_they_are(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=a_drive_that_is_not_there() / "archive")
            source, tmp, out = write_job(root, overrides, expected=100.0)

            stack, _ = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert (result.promoted, result.failed) == ("", "")
            assert (source.exists(), tmp.exists(), out.exists()) == (True, False, True)
            assert overrides["NONAI_JOB_STATE_FILE"].exists()

    def test_nothing_new_starts_in_its_place(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=a_drive_that_is_not_there() / "archive")
            source, _tmp, _out = write_job(root, overrides, expected=100.0)
            make_video(non_ai_originals(overrides) / "lagoon" / "next.mp4")

            stack, mocks = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert result.started == ""
            mocks["popen"].assert_not_called()
            assert nonai_job.load_job(overrides["NONAI_JOB_STATE_FILE"]).source == source

    def test_the_first_run_that_can_reach_the_archive_promotes_it(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=a_drive_that_is_not_there() / "archive")
            source, _tmp, out = write_job(root, overrides, expected=100.0)

            stack, _ = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))
                with override_config(NONAI_RETIRED_ROOT=root / "archive"):
                    result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert result.promoted == f"{ORIGINAL}lagoon/busy.mp4"
            assert out.exists()
            assert (root / "archive" / ORIGINAL / "lagoon" / "busy.mp4").exists()
            assert not source.exists()

    def test_says_which_archive_it_waits_for(self):
        with workspace_temp_dir() as root:
            archive = a_drive_that_is_not_there() / "archive"
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=archive)
            write_job(root, overrides, expected=100.0)

            stack, _ = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert (result.in_flight, result.unreachable_archive) == (f"{ORIGINAL}lagoon/busy.mp4", str(archive))

    def test_the_log_says_which_archive_it_waits_for(self):
        with workspace_temp_dir() as root:
            archive = a_drive_that_is_not_there() / "archive"
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=archive)
            source, _tmp, _out = write_job(root, overrides, expected=100.0)

            stack, _ = probes(is_running=False, duration=100.0)
            with (
                override_config(**overrides),
                stack,
                self.assertLogs("tasks.nonai_upscale", level="WARNING") as logged,
            ):
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert f"WARNING:tasks.nonai_upscale:The enhancement of {source} is finished and waits until {archive} can be reached to take the original." in logged.output


class TestAnEnhancementEncodedOnAnotherDriveThanTheLibrary(unittest.TestCase):
    def test_is_promoted_onto_the_librarys_drive(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=root / "archive")
            _source, tmp, out = write_job(root, overrides, expected=100.0)

            stack, _ = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack, each_folder_on_a_drive_of_its_own():
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert (result.promoted, tmp.exists(), out.exists()) == (f"{ORIGINAL}lagoon/busy.mp4", False, True)


def _listed_long_ago(job_file: Path) -> None:
    job = json.loads(job_file.read_text(encoding="utf-8"))
    job_file.write_text(json.dumps({**job, "in_the_cloud_since": 1.0}), encoding="utf-8")


class TestAnEnhancedVideoPCloudHasNotUploadedYet(unittest.TestCase):
    def test_leaves_the_original_where_it_is(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=root / "archive")
            source, tmp, out = write_job(root, overrides, expected=100.0)

            stack, _ = probes(is_running=False, duration=100.0, upload=Upload.UNFINISHED)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert (result.promoted, result.failed) == ("", "")
            assert (result.in_flight, result.waiting_for_upload) == (f"{ORIGINAL}lagoon/busy.mp4", True)
            assert (source.exists(), tmp.exists(), out.exists()) == (True, False, True)
            assert not (root / "archive" / ORIGINAL / "lagoon" / "busy.mp4").exists()
            assert overrides["NONAI_JOB_STATE_FILE"].exists()


    def test_the_original_stays_while_pcloud_has_only_just_listed_it(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=root / "archive")
            source, _tmp, out = write_job(root, overrides, expected=100.0)

            stack, _ = probes(is_running=False, duration=100.0, upload=Upload.LISTED)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert (result.promoted, result.waiting_for_upload) == ("", True)
            assert (source.exists(), out.exists()) == (True, True)

    def test_one_pcloud_listed_and_then_lost_leaves_the_original_to_be_enhanced_again(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=root / "archive")
            source, _tmp, out = write_job(root, overrides, expected=100.0)

            stack, _ = probes(is_running=False, duration=100.0, upload=Upload.LISTED)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))
                out.unlink()
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert (result.promoted, result.failed, result.in_flight) == ("", "", "")
            assert source.exists()
            assert not overrides["NONAI_JOB_STATE_FILE"].exists()

    def test_one_that_drops_out_of_pclouds_list_is_waited_for_from_the_start_again(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=root / "archive")
            source, _tmp, _out = write_job(root, overrides, expected=100.0)

            stack, mocks = probes(is_running=False, duration=100.0, upload=Upload.LISTED)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))
                _listed_long_ago(overrides["NONAI_JOB_STATE_FILE"])
                mocks["upload"].return_value = Upload.UNFINISHED
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))
                mocks["upload"].return_value = Upload.LISTED
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert (result.promoted, result.waiting_for_upload) == ("", True)
            assert source.exists()

    def test_the_original_is_filed_away_once_it_has_stood_in_pclouds_list(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=root / "archive")
            source, _tmp, out = write_job(root, overrides, expected=100.0)
            script = {"actions": [{"at": 0, "pos": 20}, {"at": 400, "pos": 80}]}

            stack, mocks = probes(is_running=False, duration=100.0, upload=Upload.UNFINISHED)
            with override_config(**overrides), stack:
                funscript.write(script_library.script_path_for_video(source), script)
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))
                mocks["upload"].return_value = Upload.LISTED
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))
                _listed_long_ago(overrides["NONAI_JOB_STATE_FILE"])
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

                assert funscript.read(script_library.script_path_for_video(out)) == script

            assert result.promoted == f"{ORIGINAL}lagoon/busy.mp4"
            assert (source.exists(), out.exists()) == (False, True)
            assert (root / "archive" / ORIGINAL / "lagoon" / "busy.mp4").exists()
            assert not overrides["NONAI_JOB_STATE_FILE"].exists()

    def test_one_pcloud_lost_leaves_the_original_to_be_enhanced_again_at_no_cost_of_a_try(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=root / "archive")
            source, _tmp, out = write_job(root, overrides, expected=100.0)
            overrides["NONAI_ATTEMPTS_FILE"].write_text(
                json.dumps({f"{ORIGINAL}lagoon/busy.mp4": 1}), encoding="utf-8")

            stack, _ = probes(is_running=False, duration=100.0, upload=Upload.UNFINISHED)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))
                out.unlink()
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert (result.promoted, result.failed, result.in_flight) == ("", "", "")
            assert source.exists()
            assert not overrides["NONAI_JOB_STATE_FILE"].exists()
            assert nonai_job.attempts_of(overrides["NONAI_ATTEMPTS_FILE"], f"{ORIGINAL}lagoon/busy.mp4") == 0

    def test_a_folder_pcloud_cannot_show_while_it_is_down_keeps_it_waiting(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=root / "archive")
            source, _tmp, out = write_job(root, overrides, expected=100.0)

            stack, _ = probes(is_running=False, duration=100.0, upload=Upload.UNFINISHED)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))
                out.unlink()
                out.parent.rmdir()
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert (result.in_flight, result.waiting_for_upload) == (f"{ORIGINAL}lagoon/busy.mp4", True)
            assert source.exists()
            assert overrides["NONAI_JOB_STATE_FILE"].exists()


def an_original_left_beside_its_enhanced_video(overrides):
    if overrides["NONAI_RETIRED_ROOT"] is None:
        overrides["NONAI_RETIRED_ROOT"] = overrides["LIBRARY_ROOT"].parent / "archive"
    source = make_video(non_ai_originals(overrides) / "lagoon" / "busy.mp4")
    out = make_video(non_ai_enhanced(overrides) / "lagoon" / "busy_apo8_iris2.mp4")
    return source, out, overrides["NONAI_RETIRED_ROOT"] / ORIGINAL / "lagoon" / source.name


class TestAnOriginalLeftBesideItsEnhancedVideoWithNoEncodeToFileItAway(unittest.TestCase):
    def test_goes_to_the_archive_as_a_finished_encodes_original_does(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            source, out, retired = an_original_left_beside_its_enhanced_video(overrides)

            stack, _ = probes(is_running=False)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert (source.exists(), retired.exists(), out.exists()) == (False, True, True)

    def test_hands_its_record_and_funscript_to_the_enhanced_video_first(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            source, out, _retired = an_original_left_beside_its_enhanced_video(overrides)
            script = {"actions": [{"at": 0, "pos": 20}, {"at": 400, "pos": 80}]}

            stack, _ = probes(is_running=False)
            with override_config(**overrides), stack:
                write_sidecar(sidecar.sidecar_path(source), {"title": "Made-up Title"})
                funscript.write(script_library.script_path_for_video(source), script)
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

                assert sidecar.read(sidecar.sidecar_path(out))["title"] == "Made-up Title"
                assert funscript.read(script_library.script_path_for_video(out)) == script

    def test_leaves_the_record_its_encode_already_handed_to_the_enhanced_video_as_it_has_become(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            source, out, _retired = an_original_left_beside_its_enhanced_video(overrides)
            handed_over_since_changed = provenance.recorded(
                {"title": "Newer Title"}, provenance.UPSCALE_NON_AI, provenance.reconstructed("evolver"))

            stack, _ = probes(is_running=False)
            with override_config(**overrides), stack:
                write_sidecar(sidecar.sidecar_path(source), {"title": "Older Title", "favorite": True})
                write_sidecar(sidecar.sidecar_path(out), handed_over_since_changed)
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

                assert sidecar.read(sidecar.sidecar_path(out)) == handed_over_since_changed

    def test_hands_the_enhanced_video_only_what_its_own_record_lacks(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            source, out, _retired = an_original_left_beside_its_enhanced_video(overrides)

            stack, _ = probes(is_running=False)
            with override_config(**overrides), stack:
                write_sidecar(sidecar.sidecar_path(source), {"title": "Older Title", "web_url": "https://example.test/a"})
                write_sidecar(sidecar.sidecar_path(out), {"title": "Newer Title"})
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

                assert {key: sidecar.read(sidecar.sidecar_path(out)).get(key) for key in ("title", "web_url")} == {
                    "title": "Newer Title", "web_url": "https://example.test/a"}

    def test_waits_while_pcloud_has_not_uploaded_the_enhanced_video(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            source, _out, retired = an_original_left_beside_its_enhanced_video(overrides)

            stack, _ = probes(is_running=False, upload=Upload.UNFINISHED)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert (source.exists(), retired.exists()) == (True, False)

    def test_one_you_asked_to_have_enhanced_again_stays_to_be_enhanced(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            source, _out, retired = an_original_left_beside_its_enhanced_video(overrides)
            overrides["NONAI_PIN_LIST"].write_text(f"{ORIGINAL}lagoon/busy.mp4\n", encoding="utf-8")

            stack, _ = probes(is_running=False)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert (source.exists(), retired.exists()) == (True, False)

    def test_one_an_encode_is_still_running_for_stays_with_that_encode(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            source, out, retired = an_original_left_beside_its_enhanced_video(overrides)
            write_job(root, overrides, source=source)

            stack, _ = probes(is_running=True)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert result.in_flight == f"{ORIGINAL}lagoon/busy.mp4"
            assert (source.exists(), retired.exists(), out.exists()) == (True, False, True)

    def test_waits_while_the_archive_cannot_be_reached(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=a_drive_that_is_not_there())
            source, _out, _retired = an_original_left_beside_its_enhanced_video(overrides)

            stack, _ = probes(is_running=False)
            with override_config(**overrides), stack:
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert source.exists()


class TestALengthCheckPCloudNeverAnswered(unittest.TestCase):
    def test_keeps_the_encode_and_spends_no_try(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            source, tmp, out = write_job(root, overrides, expected=100.0)
            overrides["NONAI_ATTEMPTS_FILE"].write_text(
                json.dumps({f"{ORIGINAL}lagoon/busy.mp4": nonai_encode.EncodeSettings().max_attempts}),
                encoding="utf-8")

            stack, mocks = probes(is_running=False)
            mocks["duration"].side_effect = no_answer_to_whoever_listens_for_one(None).side_effect
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert (result.failed, result.promoted) == ("", "")
            assert (result.in_flight, result.no_answer) == (f"{ORIGINAL}lagoon/busy.mp4", True)
            assert (source.exists(), tmp.exists(), out.exists()) == (True, True, False)
            assert overrides["NONAI_JOB_STATE_FILE"].exists()
            assert not overrides["NONAI_SKIP_LIST"].exists()

    def test_an_encode_adopted_while_pcloud_gave_no_answer_about_its_original_is_measured_at_the_end(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides, expected=0.0)

            stack, _ = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert (result.promoted, result.failed) == (f"{ORIGINAL}lagoon/busy.mp4", "")

    def test_the_next_run_that_hears_its_length_promotes_it(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            write_job(root, overrides, expected=100.0)

            stack, mocks = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack:
                mocks["duration"].side_effect = no_answer_to_whoever_listens_for_one(100.0).side_effect
                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))
                mocks["duration"].side_effect = None
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert result.promoted == f"{ORIGINAL}lagoon/busy.mp4"


class TestPromotionCarriesTheRecord(unittest.TestCase):
    def test_the_upscale_keeps_the_clip_record_the_original_takes_away(self):
        with workspace_temp_dir() as root:
            archive = root / "archive"
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=archive)
            source, _tmp, out = write_job(
                root, overrides, expected=100.0,
                source=make_video(
                    non_ai_originals(overrides) / "lagoon" / "Lee-Poe.mp4"
                ),
            )

            stack, _mocks = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack:
                write_sidecar(sidecar.sidecar_path(source), {
                    "video": {"action": "alpha"},
                    "clip": {"compilation": "Volume One", "index": 1, "count": 4},
                })

                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

                carried = sidecar.read(sidecar.sidecar_path(out))
            assert carried["clip"] == {"compilation": "Volume One", "index": 1, "count": 4}
            assert carried["video"] == {"action": "alpha"}

    def test_the_upscale_keeps_the_funscript_the_original_takes_to_the_archive(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=root / "archive")
            source, _tmp, out = write_job(root, overrides, expected=100.0)
            script = {"actions": [{"at": 0, "pos": 20}, {"at": 400, "pos": 80}]}

            stack, _mocks = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack:
                funscript.write(script_library.script_path_for_video(source), script)

                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

                assert funscript.read(script_library.script_path_for_video(out)) == script

    def test_a_funscript_no_person_wrote_is_still_marked_so_on_the_upscale(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=root / "archive")
            source, _tmp, out = write_job(root, overrides, expected=100.0)

            stack, _mocks = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack:
                original = script_library.script_path_for_video(source)
                funscript.write(original, {"actions": [{"at": 0, "pos": 20}, {"at": 400, "pos": 80}]})
                script_library.mark_generated(original)

                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

                assert script_library.is_marked_generated(script_library.script_path_for_video(out))

    def test_a_redone_upscale_keeps_the_funscript_written_for_it(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root, NONAI_RETIRED_ROOT=root / "archive")
            source, _tmp, out = write_job(root, overrides, expected=100.0)
            written_for_the_upscale = {"actions": [{"at": 0, "pos": 90}, {"at": 300, "pos": 10}]}

            stack, _mocks = probes(is_running=False, duration=100.0)
            with override_config(**overrides), stack:
                funscript.write(script_library.script_path_for_video(source),
                                {"actions": [{"at": 0, "pos": 20}, {"at": 400, "pos": 80}]})
                funscript.write(script_library.script_path_for_video(out), written_for_the_upscale)

                nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

                assert funscript.read(script_library.script_path_for_video(out)) == written_for_the_upscale


class TestReportingHowFarAlongItIs(unittest.TestCase):
    def _lasting(self, video, seconds):
        path = sidecar.sidecar_path(video)
        write_sidecar(path, video_kind.timed(sidecar.read(path), seconds))
        return video

    def test_reports_the_percentage_and_the_hours_left_beside_the_count(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)

            stack, _ = probes()
            with override_config(**overrides), stack:
                self._lasting(
                    make_video(non_ai / "lagoon" / "queued.mp4"), 900.0)
                self._lasting(
                    make_video(non_ai_enhanced(overrides) / "lagoon"
                               / "older_apo8_iris2.mp4"), 300.0)

                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert result.pending == 1
            assert result.remaining_seconds == 900.0
            assert result.percent_complete == 25
            assert result.unmeasured_videos == 0

    def test_a_clip_retired_to_the_skip_list_leaves_both_the_count_and_the_hours(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)

            stack, mocks = probes()
            mocks["videoai"].side_effect = ["Enhanced using iris-2", ""]
            with override_config(**overrides), stack:
                self._lasting(
                    make_video(non_ai / "lagoon" / "a tagged.mp4"), 3600.0)
                self._lasting(
                    make_video(non_ai / "lagoon" / "b fresh.mp4"), 900.0)

                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert result.started == f"{ORIGINAL}lagoon/b fresh.mp4"
            assert result.pending == 1
            assert result.remaining_seconds == 900.0

    def test_a_library_nothing_has_measured_yet_has_no_percentage(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)
            make_video(non_ai / "lagoon" / "unmeasured.mp4")

            stack, _ = probes()
            with override_config(**overrides), stack:
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=False))

            assert result.pending == 1
            assert result.percent_complete is None
            assert result.unmeasured_videos == 1


if __name__ == "__main__":
    unittest.main()


class TestOneWalkPerRun(unittest.TestCase):
    def test_a_run_that_starts_one_of_many_walks_each_stage_of_the_library_once(self):
        with workspace_temp_dir() as root:
            overrides = library_overrides(root)
            non_ai = non_ai_originals(overrides)
            for number in range(4):
                make_video(non_ai / "lagoon" / f"scene {number}.mp4")
            make_video(non_ai_enhanced(overrides) / "lagoon" / "done_apo8_iris2.mp4")
            walks = []
            real_walked = media_files._walked

            stack, _mocks = probes()
            with override_config(**overrides), stack, unittest.mock.patch.object(
                    media_files, "_walked", lambda folder: walks.append(folder) or real_walked(folder)):
                result = nonai_upscale.run(nonai_upscale.RunMode(allow_start=True))

            assert result.started == f"{ORIGINAL}lagoon/scene 0.mp4"
            assert result.pending == 4
            items = overrides["VIDEO_LIBRARY_DIR"]
            assert sorted(walks) == sorted(items / stage / "videos" / "2D" for stage in ("enhanced", "originals", "trash"))
