"""Unit tests for bugsentinel.preprocessing."""

from __future__ import annotations

from pathlib import Path

from bugsentinel.data_loader import load_ground_truth_labels
from bugsentinel.log_parser import LogParser
from bugsentinel.preprocessing import (
    attach_ground_truth_labels,
    build_sessions,
    chronological_train_test_split,
    chronological_train_val_test_split,
)


def test_build_block_sessions_and_attach_labels(
    sample_hdfs_log_file: Path, sample_templates_file: Path, sample_labels_file: Path
):
    parser = LogParser.from_templates_file(sample_templates_file)
    events_df, _ = parser.parse_file(sample_hdfs_log_file)
    sessions_df = build_sessions(events_df, trim_tail_seconds=0)

    assert len(sessions_df) == 4
    assert (sessions_df["session_mode"] == "block").all()
    for col in (
        "dominant_template_ratio",
        "consecutive_repeat_count",
        "repeated_fault_count",
        "component_entropy",
        "peak_events_per_10s",
        "first_template_id",
        "last_template_id",
    ):
        assert col in sessions_df.columns

    labels_df = load_ground_truth_labels(sample_labels_file)
    labeled_df = attach_ground_truth_labels(sessions_df, labels_df)
    assert "ground_truth_label" in labeled_df.columns
    anom_row = labeled_df[labeled_df["entity_id"] == "blk_-2001"].iloc[0]
    assert anom_row["ground_truth_label"] == "Anomaly"
    assert anom_row["error_count"] == 1
    assert anom_row["warn_count"] == 2


def test_build_sessions_time_window_fallback():
    lines = [
        "2026-01-10 12:00:00 INFO app: Event A",
        "2026-01-10 12:00:10 INFO app: Event B",
        "2026-01-10 12:02:05 ERROR app: Event C timeout",
    ]
    parser = LogParser()
    events_df, _ = parser.parse_lines(lines)
    sessions_df = build_sessions(events_df, fallback_window_seconds=60)

    assert len(sessions_df) == 2
    assert (sessions_df["session_mode"] == "time_window").all()
    assert list(sessions_df["event_count"]) == [2, 1]


def test_tail_trimming_excludes_final_window(sample_hdfs_log_file: Path):
    parser = LogParser()
    events_df, _ = parser.parse_file(sample_hdfs_log_file)
    sessions_df = build_sessions(events_df, trim_tail_seconds=10)
    assert "blk_1003" not in set(sessions_df["entity_id"])
    assert len(sessions_df) == 3


def test_chronological_split_has_no_overlap_or_future_leakage(synthetic_sessions_df):
    train_df, test_df = chronological_train_test_split(synthetic_sessions_df, test_size=0.30)

    assert len(train_df) == 28
    assert len(test_df) == 12
    assert set(train_df["entity_id"]).isdisjoint(set(test_df["entity_id"]))
    assert train_df["first_timestamp"].max() <= test_df["first_timestamp"].min()


def test_chronological_three_way_split_strictly_ordered(synthetic_sessions_df):
    train_df, val_df, test_df = chronological_train_val_test_split(
        synthetic_sessions_df, val_size=0.20, test_size=0.20
    )

    assert len(train_df) + len(val_df) + len(test_df) == len(synthetic_sessions_df)
    assert set(train_df["entity_id"]).isdisjoint(set(val_df["entity_id"]))
    assert set(val_df["entity_id"]).isdisjoint(set(test_df["entity_id"]))
    assert set(train_df["entity_id"]).isdisjoint(set(test_df["entity_id"]))
    assert train_df["first_timestamp"].max() <= val_df["first_timestamp"].min()
    assert val_df["first_timestamp"].max() <= test_df["first_timestamp"].min()
