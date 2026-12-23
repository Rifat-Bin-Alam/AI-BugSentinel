"""Deterministic synthetic HDFS log generator & evaluator for the Simulation Lab.

All generated data is explicitly tagged ``is_synthetic=True``.
Runs inference through the real production ML engine without modifying weights or thresholds.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sklearn.metrics import confusion_matrix, f1_score, precision_score, recall_score

from desktop.app.services.detection_service import DetectionService


@dataclass(frozen=True)
class SimulationScenario:
    key: str
    title: str
    description: str
    default_blocks: int
    default_anomaly_ratio: float


SCENARIOS: list[SimulationScenario] = [
    SimulationScenario(
        "normal_hdfs",
        "Normal HDFS-like Activity",
        "Completed 19-event allocate → receive → store → delete block lifecycles.",
        60,
        0.0,
    ),
    SimulationScenario(
        "missing_lifecycle",
        "Missing Lifecycle Events",
        "Blocks terminating abnormally after allocation/receive with missing completion.",
        60,
        0.40,
    ),
    SimulationScenario(
        "unusual_sequence",
        "Unusual Event Sequences",
        "Blocks exhibiting unexpected template transitions and out-of-order replication events.",
        60,
        0.40,
    ),
    SimulationScenario(
        "repeated_failures",
        "Repeated Failure Events",
        "Bursts of writeBlock exceptions, serving errors, and mirror write failures.",
        60,
        0.40,
    ),
    SimulationScenario(
        "excessive_warnings",
        "Excessive Warnings",
        "WARN storms with PacketResponder interruptions and exception messages.",
        60,
        0.40,
    ),
    SimulationScenario(
        "abnormal_counts",
        "Abnormal Event Counts",
        "Oversized block traces (32–42 events) with heavy replication and retry loops.",
        60,
        0.40,
    ),
    SimulationScenario(
        "rare_anomalies",
        "Rare Anomaly Patterns",
        "VolumeMap deletion errors (E20), orphaned blocks (E24/E28), and timeouts (E29).",
        60,
        0.40,
    ),
    SimulationScenario(
        "mixed_workload",
        "Mixed Normal & Anomalous Activity",
        "Realistic mix combining completed normal blocks with diverse fault patterns.",
        80,
        0.30,
    ),
    SimulationScenario(
        "concept_drift_late",
        "Synthetic Concept Drift (Late Phase)",
        "Normal blocks without deletion events (13-event late phase) mixed with anomalies.",
        80,
        0.25,
    ),
]

SCENARIO_MAP: dict[str, SimulationScenario] = {s.key: s for s in SCENARIOS}


def _fmt_ts(dt: datetime) -> str:
    return dt.strftime("%y%m%d %H%M%S")


def _ip(rng: random.Random) -> str:
    return f"10.251.{rng.randint(10, 220)}.{rng.randint(5, 240)}"


def _block_id(rng: random.Random, idx: int) -> str:
    sign = "-" if rng.random() < 0.5 else ""
    return f"blk_{sign}{1000000000000000 + idx * 97 + rng.randint(1, 89)}"


def _normal_block(rng: random.Random, bid: str, start: datetime, deleted: bool = True) -> list[str]:
    lines: list[str] = []
    t = start
    ip_src = _ip(rng)
    ips = [_ip(rng) for _ in range(3)]
    size = 67108864

    lines.append(
        f"{_fmt_ts(t)} {rng.randint(10, 99)} INFO dfs.FSNamesystem: "
        f"BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/job_{rng.randint(1, 9)}/part. {bid}"
    )
    for dst in ips:
        t += timedelta(seconds=rng.randint(0, 2))
        lines.append(
            f"{_fmt_ts(t)} {rng.randint(100, 999)} INFO dfs.DataNode$DataXceiver: "
            f"Receiving block {bid} src: /{ip_src}:{rng.randint(30000, 60000)} dest: /{dst}:50010"
        )
    for dst in ips:
        t += timedelta(seconds=rng.randint(1, 3))
        lines.append(
            f"{_fmt_ts(t)} {rng.randint(100, 999)} INFO dfs.DataNode$PacketResponder: "
            f"PacketResponder {rng.randint(0, 2)} for block {bid} terminating"
        )
        t += timedelta(seconds=rng.randint(0, 1))
        lines.append(
            f"{_fmt_ts(t)} {rng.randint(100, 999)} INFO dfs.DataNode$PacketResponder: "
            f"Received block {bid} of size {size} from /{dst}"
        )
    for dst in ips:
        t += timedelta(seconds=rng.randint(0, 2))
        lines.append(
            f"{_fmt_ts(t)} {rng.randint(10, 99)} INFO dfs.FSNamesystem: "
            f"BLOCK* NameSystem.addStoredBlock: blockMap updated: {dst}:50010 is added to {bid} size {size}"
        )

    if deleted:
        for dst in ips:
            t += timedelta(seconds=rng.randint(120, 420))
            lines.append(
                f"{_fmt_ts(t)} {rng.randint(10, 99)} INFO dfs.FSNamesystem: "
                f"BLOCK* NameSystem.delete: {bid} is added to invalidSet of {dst}:50010"
            )
        for dst in ips:
            t += timedelta(seconds=rng.randint(1, 4))
            lines.append(
                f"{_fmt_ts(t)} {rng.randint(100, 999)} INFO dfs.DataNode: "
                f"Deleting block {bid} file /mnt/hadoop/dfs/data/current/{bid}"
            )
    return lines


def _anomaly_block(rng: random.Random, bid: str, start: datetime, mode: str) -> list[str]:
    t = start
    ip_a, ip_b = _ip(rng), _ip(rng)
    lines: list[str] = []

    if mode == "missing_lifecycle":
        lines.append(
            f"{_fmt_ts(t)} {rng.randint(10, 99)} INFO dfs.FSNamesystem: "
            f"BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/task. {bid}"
        )
        t += timedelta(seconds=1)
        lines.append(
            f"{_fmt_ts(t)} {rng.randint(100, 999)} INFO dfs.DataNode$DataXceiver: "
            f"Receiving block {bid} src: /{ip_a}:45122 dest: /{ip_b}:50010"
        )
        if rng.random() < 0.5:
            t += timedelta(seconds=2)
            lines.append(
                f"{_fmt_ts(t)} {rng.randint(100, 999)} WARN dfs.DataNode$DataXceiver: "
                f"writeBlock {bid} received exception java.io.IOException: Connection reset by peer"
            )
        return lines

    if mode == "repeated_failures":
        lines.append(
            f"{_fmt_ts(t)} {rng.randint(10, 99)} INFO dfs.FSNamesystem: "
            f"BLOCK* NameSystem.allocateBlock: /mnt/hadoop/tmp/part. {bid}"
        )
        for _ in range(rng.randint(3, 6)):
            t += timedelta(seconds=rng.randint(1, 3))
            lines.append(
                f"{_fmt_ts(t)} {rng.randint(100, 999)} WARN dfs.DataNode$DataXceiver: "
                f"writeBlock {bid} received exception java.net.SocketTimeoutException: 60000 millis timeout"
            )
            t += timedelta(seconds=1)
            lines.append(
                f"{_fmt_ts(t)} {rng.randint(100, 999)} ERROR dfs.DataNode$DataXceiver: "
                f"{ip_a}:50010:Exception writing block {bid} to mirror {ip_b}:50010"
            )
        return lines

    if mode == "excessive_warnings":
        lines.extend(_normal_block(rng, bid, start, deleted=False)[:4])
        t = start + timedelta(seconds=5)
        for _ in range(rng.randint(4, 7)):
            t += timedelta(seconds=1)
            lines.append(
                f"{_fmt_ts(t)} {rng.randint(100, 999)} WARN dfs.DataNode$PacketResponder: "
                f"PacketResponder {rng.randint(0, 2)} for block {bid} Interrupted."
            )
            t += timedelta(seconds=1)
            lines.append(
                f"{_fmt_ts(t)} {rng.randint(100, 999)} WARN dfs.DataNode$PacketResponder: "
                f"PacketResponder {bid} Exception java.io.EOFException"
            )
        return lines

    if mode == "unusual_sequence":
        lines.append(
            f"{_fmt_ts(t)} {rng.randint(10, 99)} INFO dfs.FSNamesystem: "
            f"BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/part. {bid}"
        )
        for _ in range(3):
            t += timedelta(seconds=2)
            lines.append(
                f"{_fmt_ts(t)} {rng.randint(100, 999)} INFO dfs.DataNode: "
                f"Verification succeeded for {bid}"
            )
        t += timedelta(seconds=2)
        lines.append(
            f"{_fmt_ts(t)} {rng.randint(100, 999)} WARN dfs.DataNode$DataXceiver: "
            f"{ip_a}:50010:Got exception while serving {bid} to /{ip_b}:"
        )
        t += timedelta(seconds=1)
        lines.append(
            f"{_fmt_ts(t)} {rng.randint(100, 999)} INFO dfs.DataNode$DataXceiver: "
            f"Receiving empty packet for block {bid}"
        )
        return lines

    if mode == "abnormal_counts":
        lines.extend(_normal_block(rng, bid, start, deleted=True))
        t = start + timedelta(seconds=40)
        for _ in range(rng.randint(14, 22)):
            t += timedelta(seconds=1)
            lines.append(
                f"{_fmt_ts(t)} {rng.randint(10, 99)} INFO dfs.FSNamesystem: "
                f"BLOCK* ask {ip_a}:50010 to replicate {bid} to datanode(s) {ip_b}:50010"
            )
            t += timedelta(seconds=1)
            lines.append(
                f"{_fmt_ts(t)} {rng.randint(100, 999)} WARN dfs.DataNode$DataXceiver: "
                f"{ip_a}:50010:Got exception while serving {bid} to /{ip_b}:"
            )
        return lines

    # rare_anomalies
    lines.extend(_normal_block(rng, bid, start, deleted=True)[:13])
    t = start + timedelta(seconds=180)
    lines.append(
        f"{_fmt_ts(t)} {rng.randint(100, 999)} WARN dfs.FSDataset: "
        f"Unexpected error trying to delete block {bid}. BlockInfo not found in volumeMap."
    )
    t += timedelta(seconds=5)
    lines.append(
        f"{_fmt_ts(t)} {rng.randint(10, 99)} INFO dfs.FSNamesystem: "
        f"BLOCK* Removing block {bid} from neededReplications as it does not belong to any file."
    )
    t += timedelta(seconds=5)
    lines.append(
        f"{_fmt_ts(t)} {rng.randint(10, 99)} WARN dfs.PendingReplicationMonitor: "
        f"PendingReplicationMonitor timed out block {bid}"
    )
    return lines


class SimulationService:
    """Generates reproducible synthetic scenarios and evaluates them with the real engine."""

    @staticmethod
    def list_scenarios() -> list[SimulationScenario]:
        return list(SCENARIOS)

    def generate_scenario(
        self,
        scenario_key: str,
        num_blocks: int = 60,
        anomaly_ratio: float = 0.35,
        seed: int = 42,
    ) -> dict[str, Any]:
        """Deterministically synthesize HDFS-formatted log lines and ground-truth labels."""
        if scenario_key not in SCENARIO_MAP:
            raise ValueError(f"Unknown simulation scenario: {scenario_key}")

        rng = random.Random(seed)
        scenario = SCENARIO_MAP[scenario_key]
        total = max(10, min(int(num_blocks), 300))
        ratio = 0.0 if scenario_key == "normal_hdfs" else max(0.0, min(float(anomaly_ratio), 1.0))

        n_anom = int(round(total * ratio))
        flags = [True] * n_anom + [False] * (total - n_anom)
        rng.shuffle(flags)

        fault_modes = [
            "missing_lifecycle",
            "repeated_failures",
            "excessive_warnings",
            "unusual_sequence",
            "abnormal_counts",
            "rare_anomalies",
        ]

        base_ts = datetime(2026, 6, 15, 10, 0, 0)
        all_lines: list[str] = []
        expected_labels: dict[str, str] = {}

        for idx, is_anom in enumerate(flags):
            bid = _block_id(rng, idx + 1)
            start = base_ts + timedelta(seconds=idx * 4)
            if is_anom:
                mode = (
                    rng.choice(fault_modes)
                    if scenario_key in ("mixed_workload", "concept_drift_late")
                    else scenario_key
                )
                all_lines.extend(_anomaly_block(rng, bid, start, mode))
                expected_labels[bid] = "Anomaly"
            else:
                deleted = scenario_key != "concept_drift_late"
                all_lines.extend(_normal_block(rng, bid, start, deleted=deleted))
                expected_labels[bid] = "Normal"

        return {
            "scenario": scenario,
            "is_synthetic": True,
            "seed": seed,
            "num_blocks": total,
            "anomaly_ratio": ratio,
            "lines": all_lines,
            "expected_labels": expected_labels,
        }

    def run_simulation(
        self,
        detection_service: DetectionService,
        scenario_key: str,
        num_blocks: int = 60,
        anomaly_ratio: float = 0.35,
        seed: int = 42,
        operating_point: str = "balanced_f1",
    ) -> dict[str, Any]:
        """Generate synthetic logs, run the real production engine, and compute evaluation metrics."""
        generated = self.generate_scenario(
            scenario_key=scenario_key,
            num_blocks=num_blocks,
            anomaly_ratio=anomaly_ratio,
            seed=seed,
        )
        expected = generated["expected_labels"]
        result = detection_service.predict_log_lines(
            lines=generated["lines"],
            operating_point=operating_point,
            explain_all=False,
        )

        y_true: list[int] = []
        y_pred: list[int] = []
        for pred in result.get("predictions", []):
            bid = pred["entity_id"]
            gt = expected.get(bid, "Normal")
            pred["expected_label"] = gt
            pred["ground_truth_label"] = gt
            pred["is_synthetic"] = True
            pred["source_file"] = f"SYNTHETIC:{scenario_key}"
            y_true.append(1 if gt == "Anomaly" else 0)
            y_pred.append(1 if pred["binary_prediction"] == "Anomaly" else 0)

        metrics: dict[str, Any] = {}
        if y_true:
            cm = confusion_matrix(y_true, y_pred, labels=[0, 1])
            tn, fp, fn, tp = (int(cm[0, 0]), int(cm[0, 1]), int(cm[1, 0]), int(cm[1, 1]))
            fpr = float(fp / (fp + tn)) if (fp + tn) > 0 else 0.0
            metrics = {
                "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
                "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
                "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
                "f1_score": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
                "fpr": round(fpr, 4),
                "has_both_classes": len(set(y_true)) == 2,
            }

        result["is_synthetic"] = True
        result["source_name"] = f"SYNTHETIC — {generated['scenario'].title} (seed={seed})"
        result["scenario_title"] = generated["scenario"].title
        result["scenario_key"] = scenario_key
        result["seed"] = seed
        result["generated_lines"] = generated["lines"]
        result["evaluation_metrics"] = metrics
        return result
