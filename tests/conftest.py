"""Shared fixtures for BugSentinel AI Phase 1 tests."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

SAMPLE_HDFS_LINES = [
    "081109 203518 143 INFO dfs.DataNode$DataXceiver: Receiving block blk_1001 src: /10.250.19.102:54106 dest: /10.250.19.102:50010",
    "081109 203519 144 INFO dfs.FSNamesystem: BLOCK* NameSystem.allocateBlock: /mnt/hadoop/mapred/system/job_1/job.jar. blk_1001",
    "081109 203520 145 INFO dfs.DataNode$PacketResponder: Received block blk_1001 of size 67108864 from /10.250.19.102",
    "081109 203521 146 INFO dfs.DataNode$PacketResponder: PacketResponder 0 for block blk_1001 terminating",
    "081109 203530 201 INFO dfs.DataNode$DataXceiver: Receiving block blk_1002 src: /10.250.19.103:54107 dest: /10.250.19.103:50010",
    "081109 203531 202 INFO dfs.DataNode$PacketResponder: Received block blk_1002 of size 67108864 from /10.250.19.103",
    "081109 203532 203 INFO dfs.DataNode$PacketResponder: PacketResponder 1 for block blk_1002 terminating",
    "081109 203540 301 INFO dfs.DataNode$DataXceiver: Receiving block blk_-2001 src: /10.250.19.104:54108 dest: /10.250.19.104:50010",
    "081109 203541 302 WARN dfs.DataNode$DataXceiver: 10.250.19.104:50010:Got exception while serving blk_-2001 to /10.250.19.109:",
    "081109 203542 303 ERROR dfs.DataNode$DataXceiver: writeBlock blk_-2001 received exception java.io.IOException: Connection reset",
    "081109 203543 304 WARN dfs.DataNode$PacketResponder: PacketResponder 0 for block blk_-2001 Interrupted.",
    "081109 203600 401 INFO dfs.DataNode$DataXceiver: Receiving block blk_1003 src: /10.250.19.105:54109 dest: /10.250.19.105:50010",
    "081109 203601 402 INFO dfs.DataNode$PacketResponder: Received block blk_1003 of size 67108864 from /10.250.19.105",
    "081109 203602 403 INFO dfs.DataNode$PacketResponder: PacketResponder 0 for block blk_1003 terminating",
    "this is a malformed line without timestamp or level",
    "",
]

SAMPLE_TEMPLATES_CSV = """EventId,EventTemplate
E4,[*]Got exception while serving[*]to[*]
E5,[*]Receiving block[*]src:[*]dest:[*]
E7,[*]writeBlock[*]received exception[*]
E8,[*]PacketResponder[*]for block[*]Interrupted[*]
E9,[*]Received block[*]of size[*]from[*]
E11,[*]PacketResponder [*] for block [*] terminating[*]
E22,[*]BLOCK* NameSystem[*]allocateBlock:[*]
"""


@pytest.fixture
def sample_hdfs_log_file(tmp_path: Path) -> Path:
    path = tmp_path / "sample.log"
    path.write_text("\n".join(SAMPLE_HDFS_LINES) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def sample_templates_file(tmp_path: Path) -> Path:
    path = tmp_path / "templates.csv"
    path.write_text(SAMPLE_TEMPLATES_CSV, encoding="utf-8")
    return path


@pytest.fixture
def sample_labels_file(tmp_path: Path) -> Path:
    path = tmp_path / "labels.csv"
    df = pd.DataFrame(
        [
            {"BlockId": "blk_1001", "Label": "Normal"},
            {"BlockId": "blk_1002", "Label": "Normal"},
            {"BlockId": "blk_-2001", "Label": "Anomaly"},
            {"BlockId": "blk_1003", "Label": "Normal"},
        ]
    )
    df.to_csv(path, index=False)
    return path


@pytest.fixture
def synthetic_sessions_df() -> pd.DataFrame:
    """Create a deterministic labeled session dataset with clear normal & anomalous profiles."""
    rows = []
    base_ts = pd.Timestamp("2008-11-09 20:00:00")
    for i in range(40):
        is_anomaly = i in {8, 19, 28, 35, 38}
        ts = base_ts + pd.Timedelta(seconds=i * 30)
        if is_anomaly:
            rows.append(
                {
                    "entity_id": f"blk_anom_{i}",
                    "session_mode": "block",
                    "first_timestamp": ts,
                    "last_timestamp": ts + pd.Timedelta(seconds=45),
                    "event_count": 22,
                    "unique_template_count": 9,
                    "unique_component_count": 4,
                    "unique_pid_count": 6,
                    "duration_seconds": 45.0,
                    "events_per_second": 22 / 46.0,
                    "mean_inter_event_seconds": 2.1,
                    "max_inter_event_seconds": 14.0,
                    "mean_message_length": 145.0,
                    "max_message_length": 240.0,
                    "std_message_length": 35.0,
                    "mean_token_count": 18.0,
                    "mean_numeric_token_count": 2.5,
                    "warn_count": 4,
                    "error_count": 3,
                    "warn_ratio": 4 / 22,
                    "error_ratio": 3 / 22,
                    "fault_keyword_count": 7,
                    "fault_keyword_ratio": 7 / 22,
                    "template_entropy": 2.9,
                    "template_id_sequence": "E5 E7 E4 E8 E14 E12 E7 E4",
                    "template_text_corpus": "writeBlock received exception Got exception PacketResponder Interrupted",
                    "sample_messages": "writeBlock received exception IOException",
                    "ground_truth_label": "Anomaly",
                }
            )
        else:
            rows.append(
                {
                    "entity_id": f"blk_norm_{i}",
                    "session_mode": "block",
                    "first_timestamp": ts,
                    "last_timestamp": ts + pd.Timedelta(seconds=4),
                    "event_count": 6 + (i % 2),
                    "unique_template_count": 4,
                    "unique_component_count": 2,
                    "unique_pid_count": 2,
                    "duration_seconds": 4.0,
                    "events_per_second": (6 + (i % 2)) / 5.0,
                    "mean_inter_event_seconds": 0.8,
                    "max_inter_event_seconds": 1.5,
                    "mean_message_length": 78.0 + (i % 3),
                    "max_message_length": 98.0,
                    "std_message_length": 12.0,
                    "mean_token_count": 9.0,
                    "mean_numeric_token_count": 1.0,
                    "warn_count": 0,
                    "error_count": 0,
                    "warn_ratio": 0.0,
                    "error_ratio": 0.0,
                    "fault_keyword_count": 0,
                    "fault_keyword_ratio": 0.0,
                    "template_entropy": 1.8,
                    "template_id_sequence": "E5 E22 E9 E11 E26 E2",
                    "template_text_corpus": "Receiving block Received block PacketResponder terminating Verification succeeded",
                    "sample_messages": "Receiving block blk_norm src dest",
                    "ground_truth_label": "Normal",
                }
            )
    return pd.DataFrame(rows)
