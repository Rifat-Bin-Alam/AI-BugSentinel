"""Unit tests for the desktop-ready BugSentinelEngine API."""

from __future__ import annotations

from pathlib import Path

import pytest

from bugsentinel.api import BugSentinelEngine
from bugsentinel.detection_engine import DetectionEngine, IsolationForestDetector


def test_api_load_metadata_and_operating_points(synthetic_sessions_df, tmp_path: Path):
    train_df = synthetic_sessions_df.iloc[:28].copy()
    detector = IsolationForestDetector(n_estimators=50, random_state=42)
    engine = DetectionEngine.fit_from_sessions(
        train_df,
        detector=detector,
        feature_mode="v2_enhanced",
        extra_metadata={
            "model_version": "v2.0-test",
            "dataset_version": "synthetic-unit-test",
            "operating_points": {
                "high_recall": {
                    "description": "High recall",
                    "anomaly_threshold": -0.05,
                    "suspicious_threshold": -0.10,
                    "validation_metrics": {"recall": 0.95},
                },
                "balanced_f1": {
                    "description": "Balanced F1",
                    "anomaly_threshold": 0.05,
                    "suspicious_threshold": 0.00,
                    "validation_metrics": {"f1_score": 0.85},
                },
                "high_precision": {
                    "description": "High precision",
                    "anomaly_threshold": 0.15,
                    "suspicious_threshold": 0.10,
                    "validation_metrics": {"precision": 0.98},
                },
            },
        },
    )
    bundle_path = tmp_path / "prod.joblib"
    engine.save(bundle_path)

    api = BugSentinelEngine.load(bundle_path)
    meta = api.get_model_metadata()
    assert meta["model_version"] == "v2.0-test"
    assert meta["dataset_version"] == "synthetic-unit-test"
    assert set(api.get_operating_points().keys()) == {
        "high_recall",
        "balanced_f1",
        "high_precision",
    }

    test_df = synthetic_sessions_df.iloc[28:].copy()
    res_hr = api.predict_sessions(test_df, operating_point="high_recall")
    res_hp = api.predict_sessions(test_df, operating_point="high_precision")
    assert res_hr["summary"]["anomaly_count"] >= res_hp["summary"]["anomaly_count"]
    assert res_hr["operating_point"]["name"] == "high_recall"

    with pytest.raises(ValueError):
        api.predict_sessions(test_df, operating_point="nonexistent")


def test_api_predict_log_file(
    synthetic_sessions_df,
    sample_hdfs_log_file: Path,
    sample_templates_file: Path,
    tmp_path: Path,
):
    detector = IsolationForestDetector(n_estimators=50, random_state=42)
    engine = DetectionEngine.fit_from_sessions(
        synthetic_sessions_df, detector=detector, feature_mode="v2_enhanced"
    )
    bundle_path = tmp_path / "prod.joblib"
    engine.save(bundle_path)

    api = BugSentinelEngine.load(bundle_path)
    result = api.predict_log_file(sample_hdfs_log_file, templates_path=sample_templates_file)
    assert result["summary"]["total_sessions"] == 4
    assert len(result["predictions"]) == 4
    assert "parse_stats" in result

    with pytest.raises(FileNotFoundError):
        BugSentinelEngine.load(tmp_path / "missing.joblib")
