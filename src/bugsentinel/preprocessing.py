"""Session aggregation, label joining, and leak-free chronological splitting."""

from __future__ import annotations

import math
from collections import Counter

import numpy as np
import pandas as pd


def _shannon_entropy(values: list[str]) -> float:
    """Compute Shannon entropy (in bits) of event template occurrences."""
    total = len(values)
    if total == 0:
        return 0.0
    counts = Counter(values)
    entropy = 0.0
    for count in counts.values():
        prob = count / total
        entropy -= prob * math.log2(prob)
    return float(entropy)


def _assign_session_ids(
    events_df: pd.DataFrame, fallback_window_seconds: int = 60
) -> tuple[pd.DataFrame, str]:
    """Assign entity session IDs by HDFS BlockId when present, else by time window."""
    df = events_df.copy()
    has_blocks = "block_id" in df.columns and df["block_id"].notna().any()

    if has_blocks:
        df = df[df["block_id"].notna()].copy()
        df["entity_id"] = df["block_id"].astype(str)
        return df, "block"

    if fallback_window_seconds <= 0:
        raise ValueError(f"fallback_window_seconds must be positive, got {fallback_window_seconds}")

    if "timestamp" in df.columns and df["timestamp"].notna().any():
        ts = pd.to_datetime(df["timestamp"], errors="coerce")
        min_ts = ts.min()
        elapsed = (ts - min_ts).dt.total_seconds().fillna(0.0)
        window_idx = (elapsed // fallback_window_seconds).astype(int)
        df["entity_id"] = window_idx.map(lambda idx: f"win_{idx:05d}")
    else:
        # Fixed-size line windows when timestamps are absent.
        window_idx = ((df["line_id"] - 1) // 25).astype(int)
        df["entity_id"] = window_idx.map(lambda idx: f"win_{idx:05d}")

    return df, "time_window"


def build_sessions(
    events_df: pd.DataFrame,
    fallback_window_seconds: int = 60,
    trim_tail_seconds: int = 0,
) -> pd.DataFrame:
    """Aggregate structured log events into per-block (or time-window) sessions.

    Parameters
    ----------
    events_df:
        Structured events produced by ``LogParser``.
    fallback_window_seconds:
        Window width used when no HDFS BlockId is present in the parsed logs.
    trim_tail_seconds:
        Optional tail trim when preparing a *prefix subset* of a continuous log stream.
        Sessions whose first timestamp falls within the final ``trim_tail_seconds`` of
        the file are excluded so in-flight blocks are not artificially truncated.
        Always keep this at 0 during live inference on standalone logs.
    """
    if events_df.empty:
        return pd.DataFrame()

    df, session_mode = _assign_session_ids(
        events_df, fallback_window_seconds=fallback_window_seconds
    )
    if df.empty:
        return pd.DataFrame()

    df = df.sort_values(by=["line_id"], kind="stable")

    records: list[dict[str, object]] = []
    for entity_id, group in df.groupby("entity_id", sort=False):
        event_count = len(group)
        templates = group["template_id"].astype(str).tolist()
        template_texts = group["event_template"].astype(str).tolist()
        levels = group["level"].astype(str).str.upper()

        valid_ts = pd.to_datetime(group["timestamp"], errors="coerce").dropna().sort_values()
        if not valid_ts.empty:
            first_ts = valid_ts.iloc[0]
            last_ts = valid_ts.iloc[-1]
            duration_seconds = float(max((last_ts - first_ts).total_seconds(), 0.0))
            if len(valid_ts) > 1:
                deltas = valid_ts.diff().dt.total_seconds().dropna()
                mean_inter = float(deltas.mean())
                max_inter = float(deltas.max())
            else:
                mean_inter = 0.0
                max_inter = 0.0
        else:
            first_ts = pd.NaT
            last_ts = pd.NaT
            duration_seconds = 0.0
            mean_inter = 0.0
            max_inter = 0.0

        events_per_second = float(event_count / (duration_seconds + 1.0))

        msg_lengths = group["message_length"].astype(float)
        mean_msg_len = float(msg_lengths.mean())
        max_msg_len = float(msg_lengths.max())
        std_msg_len = float(msg_lengths.std(ddof=0)) if event_count > 1 else 0.0

        warn_count = int((levels.isin(["WARN", "WARNING"])).sum())
        error_count = int((levels.isin(["ERROR", "CRITICAL", "FATAL"])).sum())
        fault_keyword_count = int(group["has_fault_keyword"].astype(int).sum())

        unique_pid_count = int(group["pid"].dropna().nunique()) if "pid" in group else 0
        sample_msgs = group["content"].astype(str).head(3).tolist()

        records.append(
            {
                "entity_id": entity_id,
                "session_mode": session_mode,
                "first_timestamp": first_ts,
                "last_timestamp": last_ts,
                "event_count": int(event_count),
                "unique_template_count": int(len(set(templates))),
                "unique_component_count": int(group["component"].astype(str).nunique()),
                "unique_pid_count": unique_pid_count,
                "duration_seconds": duration_seconds,
                "events_per_second": events_per_second,
                "mean_inter_event_seconds": mean_inter,
                "max_inter_event_seconds": max_inter,
                "mean_message_length": mean_msg_len,
                "max_message_length": max_msg_len,
                "std_message_length": std_msg_len,
                "mean_token_count": float(group["token_count"].astype(float).mean()),
                "mean_numeric_token_count": float(
                    group["numeric_token_count"].astype(float).mean()
                ),
                "warn_count": warn_count,
                "error_count": error_count,
                "warn_ratio": float(warn_count / event_count),
                "error_ratio": float(error_count / event_count),
                "fault_keyword_count": fault_keyword_count,
                "fault_keyword_ratio": float(fault_keyword_count / event_count),
                "template_entropy": _shannon_entropy(templates),
                "template_id_sequence": " ".join(templates),
                "template_text_corpus": " ".join(template_texts),
                "sample_messages": " | ".join(sample_msgs),
            }
        )

    sessions_df = pd.DataFrame(records)

    if trim_tail_seconds > 0 and sessions_df["first_timestamp"].notna().any():
        max_event_ts = pd.to_datetime(df["timestamp"], errors="coerce").max()
        cutoff_ts = max_event_ts - pd.Timedelta(seconds=trim_tail_seconds)
        sessions_df = sessions_df[
            sessions_df["first_timestamp"].isna() | (sessions_df["first_timestamp"] <= cutoff_ts)
        ].copy()

    sort_cols = ["first_timestamp", "entity_id"]
    sessions_df = sessions_df.sort_values(by=sort_cols, na_position="last", kind="stable").reset_index(
        drop=True
    )
    return sessions_df


def attach_ground_truth_labels(
    sessions_df: pd.DataFrame, labels_df: pd.DataFrame
) -> pd.DataFrame:
    """Left-join original ground-truth labels without altering or fabricating values."""
    if sessions_df.empty:
        return sessions_df.copy()

    merged = sessions_df.drop(columns=["ground_truth_label"], errors="ignore").merge(
        labels_df[["entity_id", "ground_truth_label"]],
        on="entity_id",
        how="left",
    )
    merged["ground_truth_label"] = merged["ground_truth_label"].where(
        merged["ground_truth_label"].notna(), None
    )
    return merged


def chronological_train_test_split(
    sessions_df: pd.DataFrame, test_size: float = 0.30
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split sessions chronologically so no future events leak into training."""
    if not (0.0 < test_size < 1.0):
        raise ValueError(f"test_size must be between 0 and 1, got {test_size}")
    if len(sessions_df) < 2:
        raise ValueError(f"Need at least 2 sessions to split, got {len(sessions_df)}")

    ordered = sessions_df.sort_values(
        by=["first_timestamp", "entity_id"], na_position="last", kind="stable"
    ).reset_index(drop=True)

    split_idx = int(np.floor(len(ordered) * (1.0 - test_size)))
    split_idx = max(1, min(split_idx, len(ordered) - 1))

    train_df = ordered.iloc[:split_idx].copy().reset_index(drop=True)
    test_df = ordered.iloc[split_idx:].copy().reset_index(drop=True)
    return train_df, test_df
