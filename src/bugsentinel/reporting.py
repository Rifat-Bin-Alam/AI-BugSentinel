"""Export helpers for prediction tables (CSV/JSON) and evaluation reports."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd


def export_predictions_csv(predictions_df: pd.DataFrame, output_path: Path | str) -> Path:
    """Export anomaly predictions to CSV, serializing nested feature driver lists as JSON."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    df_to_write = predictions_df.copy()
    if "top_features" in df_to_write.columns:
        df_to_write["top_features"] = df_to_write["top_features"].apply(
            lambda value: json.dumps(value) if not isinstance(value, str) else value
        )
    df_to_write.to_csv(out, index=False)
    return out


def export_predictions_json(
    predictions_df: pd.DataFrame,
    metadata: dict[str, Any],
    output_path: Path | str,
) -> Path:
    """Export predictions with run metadata and score disclaimer to JSON."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    records = predictions_df.where(predictions_df.notna(), None).to_dict(orient="records")
    tier_counts = (
        predictions_df["predicted_label"].value_counts().to_dict()
        if "predicted_label" in predictions_df.columns
        else {}
    )

    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "metadata": metadata,
        "summary": {
            "total_sessions": int(len(predictions_df)),
            "normal_count": int(tier_counts.get("Normal", 0)),
            "suspicious_count": int(tier_counts.get("Suspicious", 0)),
            "anomaly_count": int(tier_counts.get("Anomaly", 0)),
        },
        "predictions": records,
    }

    with out.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, default=str)
    return out


def export_evaluation_report(
    eval_results: dict[str, dict[str, Any]],
    output_json: Path | str,
    output_md: Path | str,
) -> tuple[Path, Path]:
    """Save structured evaluation metrics as both JSON and a readable Markdown report."""
    json_path = Path(output_json)
    md_path = Path(output_md)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.parent.mkdir(parents=True, exist_ok=True)

    report_payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "note": (
            "Anomaly scores and confidence indicators are uncalibrated model outputs, "
            "not calibrated probabilities."
        ),
        "models": eval_results,
    }
    with json_path.open("w", encoding="utf-8") as handle:
        json.dump(report_payload, handle, indent=2)

    lines = [
        "# BugSentinel AI — Phase 1 Evaluation Report",
        "",
        f"Generated: `{report_payload['generated_at_utc']}`",
        "",
        "> **Note:** Anomaly scores are uncalibrated model scores (not calibrated probabilities).",
        "> Primary binary metrics treat `Anomaly` as positive. Secondary metrics additionally",
        "> include `Suspicious` alerts as flagged.",
        "",
        "| Model | Accuracy | Precision | Recall | F1 | ROC-AUC | PR-AUC | TN | FP | FN | TP |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    for model_name, res in eval_results.items():
        cm = res["confusion_matrix"]
        roc = f"{res['roc_auc']:.4f}" if res["roc_auc"] is not None else "N/A"
        pr = f"{res['pr_auc']:.4f}" if res["pr_auc"] is not None else "N/A"
        lines.append(
            f"| `{model_name}` | {res['accuracy']:.4f} | {res['precision']:.4f} | "
            f"{res['recall']:.4f} | {res['f1_score']:.4f} | {roc} | {pr} | "
            f"{cm['tn']} | {cm['fp']} | {cm['fn']} | {cm['tp']} |"
        )

    lines.extend(["", "## Flagged (Suspicious + Anomaly) Tradeoff", ""])
    lines.append("| Model | Flagged Precision | Flagged Recall | Flagged F1 | FPR (Anomaly) | FNR (Anomaly) |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: |")
    for model_name, res in eval_results.items():
        fl = res["flagged_including_suspicious"]
        lines.append(
            f"| `{model_name}` | {fl['precision']:.4f} | {fl['recall']:.4f} | "
            f"{fl['f1_score']:.4f} | {res['false_positive_rate']:.4f} | "
            f"{res['false_negative_rate']:.4f} |"
        )

    lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path
