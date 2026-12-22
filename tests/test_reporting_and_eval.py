"""Unit tests for bugsentinel.evaluation and bugsentinel.reporting."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from bugsentinel.evaluation import (
    evaluate_predictions,
    plot_confusion_matrix,
    plot_model_comparison,
    plot_score_distribution,
)
from bugsentinel.reporting import (
    export_evaluation_report,
    export_predictions_csv,
    export_predictions_json,
)


def test_evaluate_predictions_metrics_and_plots(tmp_path: Path):
    preds_df = pd.DataFrame(
        [
            {"entity_id": "b1", "ground_truth_label": "Normal", "predicted_label": "Normal", "binary_prediction": "Normal", "anomaly_score": 0.10, "top_features": []},
            {"entity_id": "b2", "ground_truth_label": "Normal", "predicted_label": "Suspicious", "binary_prediction": "Normal", "anomaly_score": 0.45, "top_features": []},
            {"entity_id": "b3", "ground_truth_label": "Normal", "predicted_label": "Anomaly", "binary_prediction": "Anomaly", "anomaly_score": 0.70, "top_features": []},
            {"entity_id": "b4", "ground_truth_label": "Anomaly", "predicted_label": "Anomaly", "binary_prediction": "Anomaly", "anomaly_score": 0.90, "top_features": []},
            {"entity_id": "b5", "ground_truth_label": "Anomaly", "predicted_label": "Normal", "binary_prediction": "Normal", "anomaly_score": 0.25, "top_features": []},
        ]
    )
    thresholds = {"suspicious_threshold": 0.40, "anomaly_threshold": 0.60}
    res = evaluate_predictions(preds_df, model_name="test_model", thresholds=thresholds)

    assert res["confusion_matrix"] == {"tn": 2, "fp": 1, "fn": 1, "tp": 1}
    assert res["accuracy"] == 0.6
    assert res["precision"] == 0.5
    assert res["recall"] == 0.5
    assert res["f1_score"] == 0.5
    assert res["roc_auc"] is not None

    cm_png = plot_confusion_matrix(res, tmp_path / "cm.png")
    dist_png = plot_score_distribution(preds_df, thresholds, "test_model", tmp_path / "dist.png")
    cmp_png = plot_model_comparison({"test_model": res}, tmp_path / "cmp.png")
    assert cm_png.exists() and cm_png.stat().st_size > 0
    assert dist_png.exists() and dist_png.stat().st_size > 0
    assert cmp_png.exists() and cmp_png.stat().st_size > 0


def test_export_csv_json_and_evaluation_report(tmp_path: Path):
    preds_df = pd.DataFrame(
        [
            {
                "entity_id": "blk_1",
                "ground_truth_label": "Anomaly",
                "predicted_label": "Anomaly",
                "binary_prediction": "Anomaly",
                "anomaly_score": 0.85,
                "confidence_indicator": "High",
                "severity_estimate": "Critical",
                "explanation": "Flagged due to error count.",
                "top_features": [{"feature": "error_count", "score_impact": 0.2}],
            }
        ]
    )
    csv_path = export_predictions_csv(preds_df, tmp_path / "preds.csv")
    json_path = export_predictions_json(preds_df, {"model": "demo"}, tmp_path / "preds.json")

    loaded_csv = pd.read_csv(csv_path)
    assert len(loaded_csv) == 1
    assert json.loads(loaded_csv.iloc[0]["top_features"])[0]["feature"] == "error_count"

    loaded_json = json.loads(json_path.read_text(encoding="utf-8"))
    assert loaded_json["summary"]["anomaly_count"] == 1
    assert loaded_json["predictions"][0]["entity_id"] == "blk_1"

    eval_map = {
        "demo": {
            "accuracy": 1.0,
            "precision": 1.0,
            "recall": 1.0,
            "f1_score": 1.0,
            "roc_auc": 1.0,
            "pr_auc": 1.0,
            "confusion_matrix": {"tn": 0, "fp": 0, "fn": 0, "tp": 1},
            "false_positive_rate": 0.0,
            "false_negative_rate": 0.0,
            "flagged_including_suspicious": {"precision": 1.0, "recall": 1.0, "f1_score": 1.0},
        }
    }
    out_json, out_md = export_evaluation_report(eval_map, tmp_path / "e.json", tmp_path / "e.md")
    assert out_json.exists() and out_md.exists()
    assert "demo" in out_md.read_text(encoding="utf-8")
