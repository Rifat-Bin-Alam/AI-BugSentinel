"""Unit tests for bugsentinel.log_parser."""

from __future__ import annotations

from pathlib import Path

import pytest

from bugsentinel.log_parser import LogParser, normalize_template


def test_parse_hdfs_log_with_templates(sample_hdfs_log_file: Path, sample_templates_file: Path):
    parser = LogParser.from_templates_file(sample_templates_file)
    events_df, stats = parser.parse_file(sample_hdfs_log_file)

    assert stats["parsed_hdfs_lines"] == 14
    assert stats["skipped_lines"] == 1
    assert stats["empty_lines"] == 1
    assert len(events_df) == 14

    assert set(events_df["block_id"].dropna().unique()) == {
        "blk_1001",
        "blk_1002",
        "blk_-2001",
        "blk_1003",
    }
    assert "E5" in set(events_df["template_id"])
    assert "E7" in set(events_df["template_id"])
    assert events_df["has_fault_keyword"].sum() >= 3


def test_parse_generic_log_fallback():
    lines = [
        "2026-01-10 12:00:01,500 INFO auth.service: User logged in successfully",
        "2026-01-10 12:00:05,123 ERROR db.pool: Connection refused after 5 retries",
        "[WARN] Memory usage exceeded 90 percent",
    ]
    parser = LogParser()
    events_df, stats = parser.parse_lines(lines)

    assert stats["parsed_generic_lines"] == 3
    assert len(events_df) == 3
    assert list(events_df["level"]) == ["INFO", "ERROR", "WARN"]
    assert int(events_df.iloc[1]["has_fault_keyword"]) == 1


def test_normalize_template_masks_variable_tokens():
    msg = "Received block blk_-1608999687919862906 from /10.251.42.84:50010 code 0x1a size 67108864"
    norm = normalize_template(msg)
    assert "blk_<*>" in norm
    assert "10.251.42.84" not in norm
    assert "0x1a" not in norm
    assert "67108864" not in norm


def test_parse_missing_file_raises(tmp_path: Path):
    parser = LogParser()
    with pytest.raises(FileNotFoundError):
        parser.parse_file(tmp_path / "does_not_exist.log")
