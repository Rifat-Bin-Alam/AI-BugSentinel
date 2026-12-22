"""Unit tests for validation-only threshold tuning."""

from __future__ import annotations

import numpy as np

from bugsentinel.threshold_tuning import (
    select_multi_operating_points,
    select_operating_thresholds,
    sweep_thresholds,
)


def test_sweep_thresholds_returns_expected_columns():
    y_val = np.array([0, 0, 0, 0, 1, 1, 1])
    scores = np.array([0.1, 0.2, 0.3, 0.4, 0.6, 0.7, 0.9])
    df = sweep_thresholds(y_val, scores)

    assert not df.empty
    for col in ("threshold", "precision", "recall", "f1_score", "fpr", "fnr", "tp", "fp", "fn", "tn"):
        assert col in df.columns


def test_select_operating_thresholds_max_f1():
    y_val = np.array([0, 0, 0, 0, 0, 1, 1, 1])
    scores = np.array([0.05, 0.12, 0.20, 0.25, 0.30, 0.60, 0.80, 0.95])
    result = select_operating_thresholds(y_val, scores, strategy="max_f1")

    assert result["validation_metrics"]["f1_score"] == 1.0
    assert result["suspicious_threshold"] < result["anomaly_threshold"]
    assert 0.30 < result["anomaly_threshold"] <= 0.60


def test_select_operating_thresholds_controlled_fpr():
    y_val = np.array([0] * 100 + [1] * 10)
    scores = np.concatenate([np.linspace(0.0, 0.5, 100), np.linspace(0.45, 0.95, 10)])
    result = select_operating_thresholds(
        y_val, scores, strategy="high_recall_controlled_fp", max_fpr=0.02
    )
    assert result["validation_metrics"]["fpr"] <= 0.02
    assert result["validation_metrics"]["recall"] >= 0.8
    assert len(result["tradeoff_points"]) > 0


def test_select_multi_operating_points_ordering():
    y_val = np.array([0] * 100 + [1] * 20)
    scores = np.concatenate([np.linspace(0.0, 0.55, 100), np.linspace(0.40, 0.99, 20)])
    multi = select_multi_operating_points(y_val, scores)
    pts = multi["operating_points"]

    assert set(pts.keys()) == {"high_recall", "balanced_f1", "high_precision"}
    assert (
        pts["high_recall"]["anomaly_threshold"]
        <= pts["balanced_f1"]["anomaly_threshold"]
        <= pts["high_precision"]["anomaly_threshold"]
    )
    assert pts["high_recall"]["validation_metrics"]["recall"] >= pts["high_precision"]["validation_metrics"]["recall"]
