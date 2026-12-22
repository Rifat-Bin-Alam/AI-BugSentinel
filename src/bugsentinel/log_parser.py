"""Structured log parser supporting LogHub HDFS and generic application logs."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from bugsentinel.data_loader import CompiledTemplate, load_hdfs_templates, load_raw_log_lines

# LogHub HDFS raw format:
# 081109 203518 143 INFO dfs.DataNode$DataXceiver: Receiving block blk_-1608999687919862906 ...
HDFS_LOG_PATTERN = re.compile(
    r"^(?P<date>\d{6})\s+(?P<time>\d{6})\s+(?P<pid>\d+)\s+(?P<level>[A-Z]+)\s+(?P<component>[^:]+):\s*(?P<content>.*)$"
)

# Generic structured application log fallback:
# 2026-01-15 10:20:30,123 ERROR auth.service: Failed login attempt
GENERIC_LOG_PATTERN = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?)\s+"
    r"(?:\[?(?P<level>DEBUG|INFO|WARN|WARNING|ERROR|CRITICAL|FATAL)\]?)\s+"
    r"(?:(?P<component>[^:]+):\s*)?(?P<content>.*)$",
    re.IGNORECASE,
)

# Minimal bracketed fallback:
# [ERROR] Connection refused to database
SIMPLE_LEVEL_PATTERN = re.compile(
    r"^\[(?P<level>DEBUG|INFO|WARN|WARNING|ERROR|CRITICAL|FATAL)\]\s*(?P<content>.*)$",
    re.IGNORECASE,
)

BLOCK_ID_PATTERN = re.compile(r"(blk_-?\d+)")
IP_PORT_PATTERN = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b")
HEX_PATTERN = re.compile(r"\b0x[0-9a-fA-F]+\b")
UNIX_PATH_PATTERN = re.compile(r"/(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+")
STANDALONE_NUM_PATTERN = re.compile(r"\b-?\d+\b")
TOKEN_PATTERN = re.compile(r"\S+")
NUMERIC_TOKEN_PATTERN = re.compile(r"^-?\d+(?:\.\d+)?$")

FAULT_KEYWORD_PATTERN = re.compile(
    r"\b(exception|error|failed|failure|timeout|timed out|interrupted|"
    r"unexpected|redundant|does not belong|empty packet|corrupt|refused)\b",
    re.IGNORECASE,
)


def normalize_template(content: str) -> str:
    """Replace variable tokens in a raw log message with placeholders."""
    text = BLOCK_ID_PATTERN.sub("blk_<*>", content)
    text = IP_PORT_PATTERN.sub("<IP>", text)
    text = HEX_PATTERN.sub("<HEX>", text)
    text = UNIX_PATH_PATTERN.sub("<PATH>", text)
    text = STANDALONE_NUM_PATTERN.sub("<NUM>", text)
    return " ".join(text.split())


def deterministic_template_id(template_text: str) -> str:
    """Generate a stable fallback template ID when no official LogHub template matches."""
    digest = hashlib.sha1(template_text.encode("utf-8")).hexdigest()[:8]
    return f"T_{digest}"


def _parse_hdfs_timestamp(date_str: str, time_str: str) -> datetime | None:
    try:
        return datetime.strptime(f"{date_str} {time_str}", "%y%m%d %H%M%S")
    except ValueError:
        return None


def _parse_generic_timestamp(ts_str: str) -> datetime | None:
    cleaned = ts_str.replace("T", " ").replace(",", ".")
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
    return None


class LogParser:
    """Parse raw HDFS or generic software log lines into structured events."""

    def __init__(self, templates: list[CompiledTemplate] | None = None) -> None:
        self.templates: list[CompiledTemplate] = templates or []
        self._template_cache: dict[str, tuple[str, str]] = {}

    @classmethod
    def from_templates_file(cls, templates_path: Path | str | None) -> LogParser:
        """Create a LogParser optionally configured with an official templates CSV."""
        if templates_path is None:
            return cls(templates=[])
        return cls(templates=load_hdfs_templates(templates_path))

    def _match_template(self, content: str) -> tuple[str, str]:
        """Match raw content against LogHub templates, falling back to regex normalization."""
        normalized = normalize_template(content)
        if normalized in self._template_cache:
            return self._template_cache[normalized]

        for event_id, template_text, pattern in self.templates:
            if pattern.match(content):
                clean_text = template_text.replace("[*]", "<*>").strip()
                result = (event_id, clean_text)
                self._template_cache[normalized] = result
                return result

        fallback_id = deterministic_template_id(normalized)
        result = (fallback_id, normalized)
        self._template_cache[normalized] = result
        return result

    def parse_line(self, line: str, line_id: int) -> tuple[dict[str, Any] | None, str]:
        """Parse a single raw log line. Returns (event_dict_or_None, source_format)."""
        stripped = line.strip()
        if not stripped:
            return None, "empty"

        timestamp: datetime | None = None
        pid: int | None = None
        level = "UNKNOWN"
        component = "unknown"
        content = ""
        source_format = "skipped"

        hdfs_match = HDFS_LOG_PATTERN.match(stripped)
        if hdfs_match:
            timestamp = _parse_hdfs_timestamp(hdfs_match.group("date"), hdfs_match.group("time"))
            pid = int(hdfs_match.group("pid"))
            level = hdfs_match.group("level").upper()
            component = hdfs_match.group("component").strip()
            content = hdfs_match.group("content").strip()
            source_format = "hdfs"
        else:
            gen_match = GENERIC_LOG_PATTERN.match(stripped)
            if gen_match:
                timestamp = _parse_generic_timestamp(gen_match.group("ts"))
                level = gen_match.group("level").upper()
                if level == "WARNING":
                    level = "WARN"
                component = (gen_match.group("component") or "application").strip()
                content = gen_match.group("content").strip()
                source_format = "generic"
            else:
                simple_match = SIMPLE_LEVEL_PATTERN.match(stripped)
                if simple_match:
                    level = simple_match.group("level").upper()
                    if level == "WARNING":
                        level = "WARN"
                    component = "application"
                    content = simple_match.group("content").strip()
                    source_format = "generic"
                else:
                    return None, "skipped"

        block_match = BLOCK_ID_PATTERN.search(content)
        block_id = block_match.group(1) if block_match else None

        template_id, event_template = self._match_template(content)
        tokens = TOKEN_PATTERN.findall(content)
        numeric_token_count = sum(1 for tok in tokens if NUMERIC_TOKEN_PATTERN.match(tok.strip(",:;")))
        has_fault_keyword = int(bool(FAULT_KEYWORD_PATTERN.search(content)))

        event = {
            "line_id": line_id,
            "timestamp": timestamp,
            "pid": pid,
            "level": level,
            "component": component,
            "content": content,
            "block_id": block_id,
            "template_id": template_id,
            "event_template": event_template,
            "message_length": len(content),
            "token_count": len(tokens),
            "numeric_token_count": numeric_token_count,
            "has_fault_keyword": has_fault_keyword,
        }
        return event, source_format

    def parse_lines(self, lines: list[str]) -> tuple[pd.DataFrame, dict[str, int]]:
        """Parse a sequence of raw log lines into a structured DataFrame and statistics."""
        events: list[dict[str, Any]] = []
        stats = {
            "total_lines": len(lines),
            "parsed_hdfs_lines": 0,
            "parsed_generic_lines": 0,
            "empty_lines": 0,
            "skipped_lines": 0,
        }

        for idx, line in enumerate(lines, start=1):
            event, fmt = self.parse_line(line, line_id=idx)
            if fmt == "hdfs":
                stats["parsed_hdfs_lines"] += 1
            elif fmt == "generic":
                stats["parsed_generic_lines"] += 1
            elif fmt == "empty":
                stats["empty_lines"] += 1
            else:
                stats["skipped_lines"] += 1

            if event is not None:
                events.append(event)

        if not events:
            empty_df = pd.DataFrame(
                columns=[
                    "line_id",
                    "timestamp",
                    "pid",
                    "level",
                    "component",
                    "content",
                    "block_id",
                    "template_id",
                    "event_template",
                    "message_length",
                    "token_count",
                    "numeric_token_count",
                    "has_fault_keyword",
                ]
            )
            return empty_df, stats

        df = pd.DataFrame(events)
        df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
        return df, stats

    def parse_file(
        self, log_path: Path | str, max_lines: int | None = None
    ) -> tuple[pd.DataFrame, dict[str, int]]:
        """Read and parse a raw log file."""
        lines = load_raw_log_lines(log_path, max_lines=max_lines)
        return self.parse_lines(lines)
