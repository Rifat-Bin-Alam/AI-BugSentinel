"""Session aggregation, label joining, and leak-free chronological splitting."""

from __future__ import annotations

import math
from collections import Counter

import numpy as np
import pandas as pd


def _shannon_entropy(values: list[str]) -> float:
    """Compute Shannon entropy (in bits) of a sequence of categorical values."""
    total = len(values)
    if total == 0:
        return 0.0
    counts = Counter(values)
    entropy = 0.0
    for count in counts.values():
        prob = count / total
        entropy -= prob * math.log2(prob)
    return float(entropy)


def _dominant_ratio(values: list[str]) -> float:
    """Return fraction of occurrences belonging to the most frequent item."""
    if not values:
        return 0.0
    most_common_count = Counter(values).most_common(1)[0][1]
    return float(most_common_count / len(values))


def _consecutive_repeats(values: list[str]) -> int:
    """Count adjacent identical items in an ordered sequence."""
    if len(values) < 2:
        return 0
    return sum(1 for i in range(1, len(values)) if values[i] == values[i - 1])


def _consecutive_faults(flags: list[int]) -> int:
    """Count adjacent fault-keyword events in an ordered sequence."""
    if len(flags) < 2:
        return 0
    return sum(1 for i in range(1, len(flags)) if flags[i] == 1 and flags[i - 1] == 1)


def _peak_events_per_bucket(valid_ts: pd.Series, bucket_seconds: int = 10) -> int:
    """Compute max event count falling inside any fixed-width elapsed-time bucket."""
    if valid_ts.empty:
        return 0
    if len(valid_ts) == 1:
        return 1
    min_ts = valid_ts.iloc[0]
    buckets = ((valid_ts - min_ts).dt.total_seconds() // bucket_seconds).astype(int)
    return int(buckets.value_counts().max())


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
    """Aggregate structured log events into per-block (or time-window) sessions."""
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
        components = group["component"].astype(str).tolist()
        levels = group["level"].astype(str).str.upper()
        fault_flags = group["has_fault_keyword"].astype(int).tolist()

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
            peak_events_10s = _peak_events_per_bucket(valid_ts, bucket_seconds=10)
        else:
            first_ts = pd.NaT
            last_ts = pd.NaT
            duration_seconds = 0.0
            mean_inter = 0.0
            max_inter = 0.0
            peak_events_10s = event_count

        events_per_second = float(event_count / (duration_seconds + 1.0))

        msg_lengths = group["message_length"].astype(float)
        mean_msg_len = float(msg_lengths.mean())
        min_msg_len = float(msg_lengths.min())
        max_msg_len = float(msg_lengths.max())
        std_msg_len = float(msg_lengths.std(ddof=0)) if event_count > 1 else 0.0
        msg_len_range = float(max_msg_len - min_msg_len)

        warn_count = int((levels.isin(["WARN", "WARNING"])).sum())
        error_count = int((levels.isin(["ERROR", "CRITICAL", "FATAL"])).sum())
        fault_keyword_count = int(sum(fault_flags))

        unique_template_count = int(len(set(templates)))
        consecutive_repeat_count = int(_consecutive_repeats(templates))
        repeated_fault_count = int(_consecutive_faults(fault_flags))

        unique_pid_count = int(group["pid"].dropna().nunique()) if "pid" in group else 0
        sample_msgs = group["content"].astype(str).head(3).tolist()

        records.append(
            {
                "entity_id": entity_id,
                "session_mode": session_mode,
                "first_timestamp": first_ts,
                "last_timestamp": last_ts,
                "event_count": int(event_count),
                "unique_template_count": unique_template_count,
                "unique_template_ratio": float(unique_template_count / event_count),
                "unique_component_count": int(len(set(components))),
                "unique_pid_count": unique_pid_count,
                "level_diversity": int(levels.nunique()),
                "duration_seconds": duration_seconds,
                "events_per_second": events_per_second,
                "peak_events_per_10s": int(peak_events_10s),
                "mean_inter_event_seconds": mean_inter,
                "max_inter_event_seconds": max_inter,
                "mean_message_length": mean_msg_len,
                "min_message_length": min_msg_len,
                "max_message_length": max_msg_len,
                "std_message_length": std_msg_len,
                "message_length_range": msg_len_range,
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
                "repeated_fault_count": repeated_fault_count,
                "consecutive_repeat_count": consecutive_repeat_count,
                "consecutive_repeat_ratio": float(consecutive_repeat_count / max(event_count - 1, 1)),
                "dominant_template_ratio": _dominant_ratio(templates),
                "component_entropy": _shannon_entropy(components),
                "dominant_component_ratio": _dominant_ratio(components),
                "template_entropy": _shannon_entropy(templates),
                "first_template_id": templates[0],
                "last_template_id": templates[-1],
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
    sessions_df = sessions_df.sort_values(
        by=sort_cols, na_position="last", kind="stable"
    ).reset_index(drop=True)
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


def chronological_train_val_test_split(
    sessions_df: pd.DataFrame,
    val_size: float = 0.20,
    test_size: float = 0.20,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Split sessions chronologically into Train / Validation / Test with zero overlap."""
    if not (0.0 < val_size < 1.0) or not (0.0 < test_size < 1.0) or (val_size + test_size) >= 1.0:
        raise ValueError(
            f"Invalid split sizes val_size={val_size}, test_size={test_size}. "
            "Each must be > 0 and their sum must be < 1."
        )
    if len(sessions_df) < 3:
        raise ValueError(f"Need at least 3 sessions for 3-way split, got {len(sessions_df)}")

    ordered = sessions_df.sort_values(
        by=["first_timestamp", "entity_id"], na_position="last", kind="stable"
    ).reset_index(drop=True)

    n = len(ordered)
    train_frac = 1.0 - val_size - test_size
    train_end = max(1, int(np.floor(n * train_frac)))
    val_end = max(train_end + 1, int(np.floor(n * (train_frac + val_size))))
    val_end = min(val_end, n - 1)

    train_df = ordered.iloc[:train_end].copy().reset_index(drop=True)
    val_df = ordered.iloc[train_end:val_end].copy().reset_index(drop=True)
    test_df = ordered.iloc[val_end:].copy().reset_index(drop=True)
    return train_df, val_df, test_df
