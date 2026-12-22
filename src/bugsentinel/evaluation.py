"""Evaluation metrics and diagnostic plots for anomaly detection models."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)


def evaluate_predictions(
    predictions_df: pd.DataFrame,
    model_name: str,
    thresholds: dict[str, float],
) -> dict[str, Any]:
    """Evaluate model predictions against original ground-truth labels.

    Primary binary metrics treat ``predicted_label == 'Anomaly'`` as positive.
    Secondary ``flagged_*`` metrics treat both ``Suspicious`` and ``Anomaly`` as
    positive so false-positive vs. false-negative tradeoffs remain transparent.
    """
    if "ground_truth_label" not in predictions_df.columns:
        raise ValueError("Cannot evaluate without a 'ground_truth_label' column.")

    valid = predictions_df[
        predictions_df["ground_truth_label"].isin(["Normal", "Anomaly"])
    ].copy()
    dropped_unlabeled = int(len(predictions_df) - len(valid))

    if valid.empty:
        raise ValueError("No labeled rows available ('Normal' or 'Anomaly') for evaluation.")

    y_true = (valid["ground_truth_label"] == "Anomaly").astype(int).to_numpy()
    y_pred = (valid["binary_prediction"] == "Anomaly").astype(int).to_numpy()
    y_flagged = valid["predicted_label"].isin(["Suspicious", "Anomaly"]).astype(int).to_numpy()
    scores = valid["anomaly_score"].astype(float).to_numpy()

    cm = confusion_matrix(y_true, y_pred, labels=[0, 1])
    tn, fp, fn, tp = (int(cm[0, 0]), int(cm[0, 1]), int(cm[1, 0]), int(cm[1, 1]))

    fpr = float(fp / (fp + tn)) if (fp + tn) > 0 else 0.0
    fnr = float(fn / (fn + tp)) if (fn + tp) > 0 else 0.0

    has_both_classes = len(np.unique(y_true)) == 2
    roc_auc = float(roc_auc_score(y_true, scores)) if has_both_classes else None
    pr_auc = float(average_precision_score(y_true, scores)) if has_both_classes else None

    tier_counts = valid["predicted_label"].value_counts().to_dict()

    return {
        "model_name": model_name,
        "evaluated_sessions": int(len(valid)),
        "dropped_unlabeled_sessions": dropped_unlabeled,
        "actual_normal_count": int((y_true == 0).sum()),
        "actual_anomaly_count": int((y_true == 1).sum()),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1_score": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "roc_auc": round(roc_auc, 4) if roc_auc is not None else None,
        "pr_auc": round(pr_auc, 4) if pr_auc is not None else None,
        "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
        "false_positive_rate": round(fpr, 4),
        "false_negative_rate": round(fnr, 4),
        "flagged_including_suspicious": {
            "precision": round(float(precision_score(y_true, y_flagged, zero_division=0)), 4),
            "recall": round(float(recall_score(y_true, y_flagged, zero_division=0)), 4),
            "f1_score": round(float(f1_score(y_true, y_flagged, zero_division=0)), 4),
        },
        "prediction_tier_counts": {
            "Normal": int(tier_counts.get("Normal", 0)),
            "Suspicious": int(tier_counts.get("Suspicious", 0)),
            "Anomaly": int(tier_counts.get("Anomaly", 0)),
        },
        "thresholds": {k: round(float(v), 6) for k, v in thresholds.items()},
    }


def plot_confusion_matrix(eval_result: dict[str, Any], output_path: Path | str) -> Path:
    """Save a labeled confusion matrix heatmap PNG."""
    cm_dict = eval_result["confusion_matrix"]
    matrix = np.array([[cm_dict["tn"], cm_dict["fp"]], [cm_dict["fn"], cm_dict["tp"]]])

    fig, ax = plt.subplots(figsize=(5.6, 4.8))
    im = ax.imshow(matrix, interpolation="nearest", cmap="Blues")
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)

    classes = ["Normal", "Anomaly"]
    ax.set(
        xticks=[0, 1],
        yticks=[0, 1],
        xticklabels=classes,
        yticklabels=classes,
        xlabel="Predicted Label",
        ylabel="Ground-Truth Label",
        title=f"Confusion Matrix — {eval_result['model_name']}",
    )

    thresh = matrix.max() / 2.0 if matrix.max() > 0 else 0.5
    labels = [["TN", "FP"], ["FN", "TP"]]
    for i in range(2):
        for j in range(2):
            color = "white" if matrix[i, j] > thresh else "black"
            ax.text(
                j,
                i,
                f"{labels[i][j]}\n{matrix[i, j]:,}",
                ha="center",
                va="center",
                color=color,
                fontsize=12,
                fontweight="bold",
            )

    fig.tight_layout()
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def plot_score_distribution(
    predictions_df: pd.DataFrame,
    thresholds: dict[str, float],
    model_name: str,
    output_path: Path | str,
) -> Path:
    """Save anomaly score histogram separated by ground-truth class with threshold lines."""
    valid = predictions_df[predictions_df["ground_truth_label"].isin(["Normal", "Anomaly"])]
    normal_scores = valid.loc[valid["ground_truth_label"] == "Normal", "anomaly_score"]
    anomaly_scores = valid.loc[valid["ground_truth_label"] == "Anomaly", "anomaly_score"]

    fig, ax = plt.subplots(figsize=(8.0, 4.8))
    bins = 40
    ax.hist(
        normal_scores,
        bins=bins,
        alpha=0.65,
        density=True,
        label=f"Normal (n={len(normal_scores):,})",
        color="#2E86AB",
    )
    if not anomaly_scores.empty:
        ax.hist(
            anomaly_scores,
            bins=bins,
            alpha=0.65,
            density=True,
            label=f"Anomaly (n={len(anomaly_scores):,})",
            color="#D1495B",
        )

    susp_thr = thresholds.get("suspicious_threshold")
    anom_thr = thresholds.get("anomaly_threshold")
    if susp_thr is not None:
        ax.axvline(
            susp_thr,
            color="#F18F01",
            linestyle="--",
            linewidth=1.8,
            label=f"Suspicious threshold ({susp_thr:.3f})",
        )
    if anom_thr is not None:
        ax.axvline(
            anom_thr,
            color="#8F2D56",
            linestyle="-",
            linewidth=1.8,
            label=f"Anomaly threshold ({anom_thr:.3f})",
        )

    ax.set_title(f"Anomaly Score Distribution (Uncalibrated) — {model_name}")
    ax.set_xlabel("Anomaly Score (higher = more anomalous)")
    ax.set_ylabel("Density")
    ax.legend(loc="upper right", fontsize=9)
    ax.grid(axis="y", alpha=0.25)

    fig.tight_layout()
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def plot_model_comparison(
    eval_results: dict[str, dict[str, Any]], output_path: Path | str
) -> Path:
    """Save a grouped bar chart comparing evaluation metrics across trained models."""
    metrics = ["precision", "recall", "f1_score", "roc_auc", "pr_auc"]
    metric_labels = ["Precision", "Recall", "F1 Score", "ROC-AUC", "PR-AUC"]
    model_names = list(eval_results.keys())

    x = np.arange(len(metrics))
    width = 0.72 / max(len(model_names), 1)
    palette = ["#2E86AB", "#D1495B", "#2A9D8F", "#F18F01"]

    fig, ax = plt.subplots(figsize=(8.2, 4.8))
    for idx, model_name in enumerate(model_names):
        res = eval_results[model_name]
        values = [res[m] if res[m] is not None else 0.0 for m in metrics]
        offset = (idx - (len(model_names) - 1) / 2.0) * width
        bars = ax.bar(
            x + offset,
            values,
            width,
            label=model_name,
            color=palette[idx % len(palette)],
        )
        for bar, val in zip(bars, values):
            ax.text(
                bar.get_x() + bar.get_width() / 2.0,
                val + 0.015,
                f"{val:.2f}",
                ha="center",
                va="bottom",
                fontsize=8.5,
            )

    ax.set_xticks(x)
    ax.set_xticklabels(metric_labels)
    ax.set_ylim(0.0, 1.12)
    ax.set_ylabel("Score")
    ax.set_title("BugSentinel AI — Model Evaluation Comparison (Test Set)")
    ax.legend(loc="upper right", fontsize=9)
    ax.grid(axis="y", alpha=0.25)

    fig.tight_layout()
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out
