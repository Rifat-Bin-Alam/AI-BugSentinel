"""Additional deterministic synthetic log scenarios for the BugSentinel web Simulation Lab.

Kept separate from ``desktop/app/services/simulation_service.py`` so the desktop
suite's 9-scenario contract stays untouched while the web dashboard offers 11 scenarios
including explicit boundary and malformed-log resilience cases.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import Any

from desktop.app.services.simulation_service import (
    SimulationScenario,
    _block_id,
    _fmt_ts,
    _ip,
    _normal_block,
)

WEB_EXTRA_SCENARIOS: list[SimulationScenario] = [
    SimulationScenario(
        "boundary_cases",
        "Boundary & Edge-Case Sessions",
        "Mix of completed normal blocks, 13-event late-phase boundary blocks, and borderline partial-replication traces.",
        60,
        0.35,
    ),
    SimulationScenario(
        "malformed_logs",
        "Malformed & Generic Fallback Logs",
        "Valid HDFS blocks interleaved with corrupted lines, missing timestamps, non-HDFS app logs, and truncated fragments.",
        50,
        0.40,
    ),
]

WEB_EXTRA_SCENARIO_MAP: dict[str, SimulationScenario] = {s.key: s for s in WEB_EXTRA_SCENARIOS}


def _borderline_anomaly_block(rng: random.Random, bid: str, start: datetime) -> list[str]:
    """Short partial-replication block with a single WARN interruption."""
    t = start
    ip_src = _ip(rng)
    dst = _ip(rng)
    return [
        f"{_fmt_ts(t)} 26 INFO dfs.FSNamesystem: BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/job_2/part. {bid}",
        f"{_fmt_ts(t + timedelta(seconds=1))} 148 INFO dfs.DataNode$DataXceiver: Receiving block {bid} src: /{ip_src}:48211 dest: /{dst}:50010",
        f"{_fmt_ts(t + timedelta(seconds=2))} 148 WARN dfs.DataNode$DataXceiver: {dst}:50010:Got exception while serving {bid} to /{ip_src}",
        f"{_fmt_ts(t + timedelta(seconds=3))} 148 INFO dfs.DataNode$PacketResponder: PacketResponder 0 for block {bid} terminating",
    ]


def _malformed_noise_lines(rng: random.Random, idx: int) -> list[str]:
    """Return corrupted/unstructured lines that test parser resilience without crashing."""
    templates = [
        f"CORRUPTED_LINE_{idx} ### missing timestamp and level ###",
        "2026-12-24 10:12:33 ERROR api.gateway: Timeout waiting for upstream worker pool",
        "081109 203615 WARN app.service: Retrying request without HDFS block identifier",
        "   ",
        f"<<<TRUNCATED_FRAGMENT:{rng.randint(100, 999)}>>> {{{{bad json",
    ]
    return [rng.choice(templates)]


def generate_web_extra_scenario(
    scenario_key: str,
    num_blocks: int = 60,
    anomaly_ratio: float = 0.35,
    seed: int = 42,
) -> dict[str, Any]:
    """Generate deterministic synthetic log lines for web-only Simulation Lab scenarios."""
    if scenario_key not in WEB_EXTRA_SCENARIO_MAP:
        raise ValueError(f"Unknown web simulation scenario '{scenario_key}'.")

    scenario = WEB_EXTRA_SCENARIO_MAP[scenario_key]
    rng = random.Random(seed)
    n_blocks = max(10, min(int(num_blocks), 300))
    ratio = max(0.0, min(float(anomaly_ratio), 1.0))
    n_anom = int(round(n_blocks * ratio))
    anom_indices = set(rng.sample(range(n_blocks), k=min(n_anom, n_blocks)))

    lines: list[str] = []
    expected_labels: dict[str, str] = {}
    base_time = datetime(2008, 11, 10, 8, 15, 0)

    for i in range(n_blocks):
        bid = _block_id(rng, 5000 + i)
        start = base_time + timedelta(seconds=i * 18)
        is_anom = i in anom_indices
        expected_labels[bid] = "Anomaly" if is_anom else "Normal"

        if scenario_key == "boundary_cases":
            if is_anom:
                lines.extend(_borderline_anomaly_block(rng, bid, start))
            else:
                # Half completed 19-event normal, half late-phase 13-event normal (without delete).
                lines.extend(_normal_block(rng, bid, start, deleted=(i % 2 == 0)))
        else:
            # malformed_logs
            if is_anom:
                lines.extend(_borderline_anomaly_block(rng, bid, start))
            else:
                lines.extend(_normal_block(rng, bid, start, deleted=True))
            if i % 2 == 0:
                lines.extend(_malformed_noise_lines(rng, i))

    return {
        "scenario": scenario,
        "lines": lines,
        "expected_labels": expected_labels,
        "is_synthetic": True,
        "seed": seed,
    }
