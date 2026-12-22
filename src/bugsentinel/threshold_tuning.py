"""Validation-only decision threshold tuning for anomaly detection scores."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def _metrics_at_threshold(y_true: np.ndarray, scores: np.ndarray, threshold: float) -> dict[str, Any]:
    y_pred = (scores >= threshold).astype(int)
    tp = int(((y_true == 1) & (y_pred == 1)).sum())
    fp = int(((y_true == 0) & (y_pred == 1)).sum())
    fn = int(((y_true == 1) & (y_pred == 0)).sum())
    tn = int(((y_true == 0) & (y_pred == 0)).sum())

    precision = float(tp / (tp + fp)) if (tp + fp) > 0 else 0.0
    recall = float(tp / (tp + fn)) if (tp + fn) > 0 else 0.0
    f1 = float((2 * precision * recall) / (precision + recall)) if (precision + recall) > 0 else 0.0
    fpr = float(fp / (fp + tn)) if (fp + tn) > 0 else 0.0
    fnr = float(fn / (fn + tp)) if (fn + tp) > 0 else 0.0
    return {
        "threshold": float(threshold),
        "precision": precision,
        "recall": recall,
        "f1_score": f1,
        "fpr": fpr,
        "fnr": fnr,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
    }


def sweep_thresholds(
    y_true_val: np.ndarray,
    val_scores: np.ndarray,
    max_candidates: int = 200,
) -> pd.DataFrame:
    """Evaluate candidate anomaly thresholds strictly on validation data."""
    y_true = np.asarray(y_true_val, dtype=int)
    scores = np.asarray(val_scores, dtype=float)
    if len(y_true) == 0 or len(y_true) != len(scores):
        raise ValueError("y_true_val and val_scores must be non-empty and equal length.")

    unique_scores = np.unique(scores)
    if len(unique_scores) <= max_candidates:
        candidates = unique_scores
    else:
        quantiles = np.linspace(0.01, 0.999, max_candidates)
        candidates = np.unique(np.quantile(scores, quantiles))
        # Also include high-resolution candidates around the upper tail for rare anomalies.
        tail_quantiles = np.linspace(0.90, 0.999, 60)
        candidates = np.unique(np.concatenate([candidates, np.quantile(scores, tail_quantiles)]))

    rows = [_metrics_at_threshold(y_true, scores, float(thr)) for thr in candidates]
    return pd.DataFrame(rows)


def select_operating_thresholds(
    y_true_val: np.ndarray,
    val_scores: np.ndarray,
    strategy: str = "max_f1",
    max_fpr: float = 0.01,
    beta: float = 1.5,
) -> dict[str, Any]:
    """Select anomaly & suspicious thresholds strictly from validation labels and scores.

    Strategies:
    - ``max_f1``: maximize F1 score on validation data.
    - ``high_recall_controlled_fp``: maximize recall subject to ``fpr <= max_fpr`` (tie-break F1).
    - ``f_beta``: maximize F-beta score (default ``beta=1.5`` emphasizing recall).
    """
    if strategy not in {"max_f1", "high_recall_controlled_fp", "f_beta"}:
        raise ValueError(
            f"Unknown threshold strategy '{strategy}'. "
            "Use 'max_f1', 'high_recall_controlled_fp', or 'f_beta'."
        )

    sweep_df = sweep_thresholds(y_true_val, val_scores)

    if strategy == "max_f1":
        best_idx = int(
            sweep_df.sort_values(by=["f1_score", "recall", "precision"], ascending=False).index[0]
        )
    elif strategy == "f_beta":
        b2 = beta * beta
        denom = (b2 * sweep_df["precision"] + sweep_df["recall"]).replace(0.0, np.nan)
        fbeta = ((1.0 + b2) * sweep_df["precision"] * sweep_df["recall"] / denom).fillna(0.0)
        sweep_df = sweep_df.assign(f_beta=fbeta)
        best_idx = int(
            sweep_df.sort_values(by=["f_beta", "recall", "precision"], ascending=False).index[0]
        )
    else:
        feasible = sweep_df[sweep_df["fpr"] <= max_fpr]
        if feasible.empty:
            best_idx = int(
                sweep_df.sort_values(by=["fpr", "f1_score"], ascending=[True, False]).index[0]
            )
        else:
            best_idx = int(
                feasible.sort_values(by=["recall", "f1_score", "precision"], ascending=False).index[0]
            )

    chosen = sweep_df.loc[best_idx].to_dict()
    anomaly_thr = float(chosen["threshold"])

    # Select a secondary (lower) suspicious threshold aiming for higher recall with bounded FPR.
    susp_max_fpr = max(max_fpr * 3.0, 0.03)
    lower_candidates = sweep_df[
        (sweep_df["threshold"] < anomaly_thr) & (sweep_df["fpr"] <= susp_max_fpr)
    ]
    if not lower_candidates.empty:
        susp_row = lower_candidates.sort_values(
            by=["recall", "f1_score", "threshold"], ascending=[False, False, False]
        ).iloc[0]
        suspicious_thr = float(susp_row["threshold"])
    else:
        suspicious_thr = float(anomaly_thr * 0.90) if anomaly_thr > 0 else float(anomaly_thr - 0.02)

    # Ensure strict ordering suspicious_thr < anomaly_thr.
    if suspicious_thr >= anomaly_thr:
        suspicious_thr = float(anomaly_thr - max(abs(anomaly_thr) * 0.05, 1e-4))

    # Extract representative operating points for transparent trade-off documentation.
    tradeoff_points: list[dict[str, Any]] = []
    for target_fpr in (0.001, 0.005, 0.01, 0.02, 0.05):
        sub = sweep_df[sweep_df["fpr"] <= target_fpr]
        if not sub.empty:
            row = sub.sort_values(by=["recall", "f1_score"], ascending=False).iloc[0]
            tradeoff_points.append(
                {
                    "max_fpr_cap": target_fpr,
                    "threshold": round(float(row["threshold"]), 6),
                    "precision": round(float(row["precision"]), 4),
                    "recall": round(float(row["recall"]), 4),
                    "f1_score": round(float(row["f1_score"]), 4),
                    "fpr": round(float(row["fpr"]), 4),
                    "fp": int(row["fp"]),
                    "fn": int(row["fn"]),
                }
            )

    return {
        "strategy": strategy,
        "suspicious_threshold": suspicious_thr,
        "anomaly_threshold": anomaly_thr,
        "validation_metrics": {
            "precision": round(float(chosen["precision"]), 4),
            "recall": round(float(chosen["recall"]), 4),
            "f1_score": round(float(chosen["f1_score"]), 4),
            "fpr": round(float(chosen["fpr"]), 4),
            "fnr": round(float(chosen["fnr"]), 4),
            "tp": int(chosen["tp"]),
            "fp": int(chosen["fp"]),
            "fn": int(chosen["fn"]),
            "tn": int(chosen["tn"]),
        },
        "tradeoff_points": tradeoff_points,
        "sweep_df": sweep_df,
    }
