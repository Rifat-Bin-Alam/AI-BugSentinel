"""Unit tests for hardware detection and ResourceMonitor."""

from __future__ import annotations

import time

from bugsentinel.hardware import ResourceMonitor, detect_hardware_profile


def test_detect_hardware_profile_schema():
    profile = detect_hardware_profile(probe_cuda=False)
    assert "os" in profile
    assert "cpu_logical_threads" in profile
    assert "libraries" in profile
    assert isinstance(profile["libraries"]["psutil"], bool)


def test_resource_monitor_records_wall_time_and_ram():
    with ResourceMonitor(monitor_gpu=False, sample_interval_sec=0.05) as mon:
        _ = [i * i for i in range(50_000)]
        time.sleep(0.06)

    stats = mon.to_dict()
    assert stats["wall_time_sec"] > 0.0
    assert stats["peak_ram_mb"] is None or stats["peak_ram_mb"] > 0.0
