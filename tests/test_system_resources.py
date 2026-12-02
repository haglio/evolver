from __future__ import annotations

import inspect
import unittest

from app_support.computer_load import ComputerSeconds, MemoryStatus

from util import system_resources


class TestCpuBusyPercentSurface:
    def test_the_sample_window_has_to_be_named_by_the_caller_so_configs_value_has_no_second_copy(self):
        assert (
            inspect.signature(
                system_resources.measure_cpu_busy_percent
            ).parameters["sample_seconds"].default
            is inspect.Parameter.empty
        )

    def test_the_name_says_it_takes_time(self):
        assert not hasattr(system_resources, "cpu_busy_percent")


class TestAvailableRamConversion:

    def test_free_physical_bytes_come_back_as_gb(self):
        free = MemoryStatus(physical_free=6 * 1024**3, commit_free=0, commit_limit=0)

        assert system_resources.available_ram_gb(read=lambda: free) == 6.0

    def test_the_conversion_is_exactly_binary_gb_for_the_encode_start_decision(self):
        free = MemoryStatus(physical_free=3 * 1024**3 + 512 * 1024**2, commit_free=0, commit_limit=0)

        assert system_resources.available_ram_gb(read=lambda: free) == 3.5


class TestAvailableRam(unittest.TestCase):
    def test_reports_a_plausible_available_amount(self):
        available = system_resources.available_ram_gb()
        assert available > 0.0
        assert available < 4096.0


class TestMeasuringTheCpu:
    def test_a_clock_that_did_not_move_reads_as_idle(self):
        assert system_resources.measure_cpu_busy_percent(
            0.0, read=lambda: ComputerSeconds(busy=20.0, all=30.0)) == 0.0
