"""Data loading utilities for raw logs, templates, labels, and session tables."""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

CompiledTemplate = tuple[str, str, re.Pattern[str]]

VALID_GROUND_TRUTH_LABELS = {"Normal", "Anomaly"}


def load_raw_log_lines(log_path: Path | str, max_lines: int | None = None) -> list[str]:
    """Read raw lines from a log file, validating existence and handling empty files."""
    path = Path(log_path)
    if not path.exists():
        raise FileNotFoundError(f"Log file not found: {path}")
    if not path.is_file():
        raise ValueError(f"Expected a file path, got directory: {path}")
    if max_lines is not None and max_lines <= 0:
        raise ValueError(f"max_lines must be a positive integer, got {max_lines}")

    lines: list[str] = []
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for idx, line in enumerate(handle):
            if max_lines is not None and idx >= max_lines:
                break
            lines.append(line.rstrip("\r\n"))
    return lines


def load_ground_truth_labels(labels_path: Path | str) -> pd.DataFrame:
    """Load official LogHub HDFS anomaly labels without altering original values.

    Accepts CSV files with columns (`BlockId`, `Label`) or (`entity_id`, `ground_truth_label`).
    Returns a DataFrame with standardized columns: `entity_id`, `ground_truth_label`.
    """
    path = Path(labels_path)
    if not path.exists():
        raise FileNotFoundError(f"Labels file not found: {path}")

    df = pd.read_csv(path)
    if {"BlockId", "Label"}.issubset(df.columns):
        result = df[["BlockId", "Label"]].rename(
            columns={"BlockId": "entity_id", "Label": "ground_truth_label"}
        )
    elif {"entity_id", "ground_truth_label"}.issubset(df.columns):
        result = df[["entity_id", "ground_truth_label"]].copy()
    else:
        raise ValueError(
            f"Unsupported labels CSV schema in {path}. "
            f"Expected ('BlockId', 'Label') or ('entity_id', 'ground_truth_label'), "
            f"found {list(df.columns)}"
        )

    result["entity_id"] = result["entity_id"].astype(str).str.strip()
    result["ground_truth_label"] = result["ground_truth_label"].astype(str).str.strip()

    invalid_labels = set(result["ground_truth_label"].unique()) - VALID_GROUND_TRUTH_LABELS
    if invalid_labels:
        raise ValueError(
            f"Unexpected ground-truth label values found: {sorted(invalid_labels)}. "
            f"Allowed values: {sorted(VALID_GROUND_TRUTH_LABELS)}"
        )

    result = result.drop_duplicates(subset=["entity_id"], keep="first").reset_index(drop=True)
    return result


def _compile_template_pattern(template: str) -> re.Pattern[str]:
    """Convert a LogHub template string containing [*] or <*> wildcards into a regex."""
    normalized = template.replace("<*>", "[*]")
    parts = normalized.split("[*]")
    escaped_parts = [re.escape(part) for part in parts]
    pattern_str = r"^\s*" + r".*?".join(escaped_parts) + r"\s*$"
    return re.compile(pattern_str)


def load_hdfs_templates(templates_path: Path | str) -> list[CompiledTemplate]:
    """Load and compile official LogHub HDFS event templates (`EventId`, `EventTemplate`)."""
    path = Path(templates_path)
    if not path.exists():
        raise FileNotFoundError(f"Templates file not found: {path}")

    df = pd.read_csv(path)
    required = {"EventId", "EventTemplate"}
    if not required.issubset(df.columns):
        raise ValueError(
            f"Unsupported templates CSV schema in {path}. "
            f"Expected {sorted(required)}, found {list(df.columns)}"
        )

    compiled: list[CompiledTemplate] = []
    for _, row in df.iterrows():
        event_id = str(row["EventId"]).strip()
        template_text = str(row["EventTemplate"])
        compiled.append((event_id, template_text, _compile_template_pattern(template_text)))

    # Match more specific templates first (longer literal text excluding wildcards).
    compiled.sort(
        key=lambda item: len(item[1].replace("[*]", "").replace("<*>", "").strip()),
        reverse=True,
    )
    return compiled


def load_sessions_csv(path: Path | str) -> pd.DataFrame:
    """Load a prepared session DataFrame from CSV and parse timestamp columns."""
    csv_path = Path(path)
    if not csv_path.exists():
        raise FileNotFoundError(f"Sessions CSV not found: {csv_path}")

    df = pd.read_csv(csv_path)
    for col in ("first_timestamp", "last_timestamp"):
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")
    for col in ("template_id_sequence", "template_text_corpus", "sample_messages"):
        if col in df.columns:
            df[col] = df[col].fillna("").astype(str)
    if "ground_truth_label" in df.columns:
        df["ground_truth_label"] = df["ground_truth_label"].where(
            df["ground_truth_label"].notna(), None
        )
    return df


def save_sessions_csv(df: pd.DataFrame, path: Path | str) -> Path:
    """Persist a session DataFrame to CSV, creating parent directories if needed."""
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_path, index=False)
    return output_path
