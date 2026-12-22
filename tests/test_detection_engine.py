"""Unit tests for bugsentinel.detection_engine."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from bugsentinel.detection_engine import (
    DetectionEngine,
    IsolationForestDetector,
    LocalOutlierFactorDetector,
    SupervisedBaselineDetector,
)


def test_isolation_forest_detects_anomalies_and_persists(synthetic_sessions_df, tmp_path: Path):
    train_df = synthetic_sessions_df.iloc[:28].copy()
    test_df = synthetic_sessions_df.iloc[28:].copy()

    detector = IsolationForestDetector(
        n_estimators=100,
        random_state=42,
        suspicious_quantile=0.82,
        anomaly_quantile=0.90,
    )
    engine = DetectionEngine.fit_from_sessions(train_df, detector=detector)
    preds = engine.predict_dataframe(test_df)

    assert set(preds["predicted_label"]).issubset({"Normal", "Suspicious", "Anomaly"})
    anom_scores = preds.loc[preds["ground_truth_label"] == "Anomaly", "anomaly_score"]
    norm_scores = preds.loc[preds["ground_truth_label"] == "Normal", "anomaly_score"]
    assert anom_scores.mean() > norm_scores.mean()

    flagged_rows = preds[preds["predicted_label"] != "Normal"]
    assert not flagged_rows.empty
    assert len(flagged_rows.iloc[0]["explanation"]) > 10

    model_path = tmp_path / "iforest.joblib"
    engine.save(model_path)
    reloaded = DetectionEngine.load(model_path)
    preds_reloaded = reloaded.predict_dataframe(test_df)

    np.testing.assert_allclose(
        preds["anomaly_score"].to_numpy(),
        preds_reloaded["anomaly_score"].to_numpy(),
    )
    assert list(preds["predicted_label"]) == list(preds_reloaded["predicted_label"])

    # Verify threshold override updates metadata consistently.
    engine.set_thresholds(suspicious_threshold=0.01, anomaly_threshold=0.05)
    assert engine.metadata["thresholds"]["anomaly_threshold"] == 0.05


def test_local_outlier_factor_detector(synthetic_sessions_df):
    train_df = synthetic_sessions_df.iloc[:28].copy()
    test_df = synthetic_sessions_df.iloc[28:].copy()

    detector = LocalOutlierFactorDetector(n_neighbors=5)
    engine = DetectionEngine.fit_from_sessions(
        train_df, detector=detector, feature_mode="v2_enhanced"
    )
    preds = engine.predict_dataframe(test_df)
    assert len(preds) == len(test_df)
    assert set(preds["predicted_label"]).issubset({"Normal", "Suspicious", "Anomaly"})


@pytest.mark.parametrize(
    "algorithm",
    [
        "logistic_regression",
        "random_forest",
        "extra_trees",
        "hist_gradient_boosting",
    ],
)
def test_supervised_detectors_train_and_explain(synthetic_sessions_df, algorithm: str):
    train_df = synthetic_sessions_df.iloc[:28].copy()
    test_df = synthetic_sessions_df.iloc[28:].copy()

    detector = SupervisedBaselineDetector(algorithm=algorithm, random_state=42)
    engine = DetectionEngine.fit_from_sessions(
        train_df, detector=detector, feature_mode="v2_enhanced"
    )
    preds = engine.predict_dataframe(test_df)

    anom_preds = preds.loc[preds["ground_truth_label"] == "Anomaly"]
    assert (anom_preds["binary_prediction"] == "Anomaly").all()
    assert len(anom_preds.iloc[0]["top_features"]) > 0
