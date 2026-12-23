"""Unit tests for desktop services (Detection, Explanation, Simulation, History, Settings)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from desktop.app.services.detection_service import DetectionService
from desktop.app.services.explanation_service import ExplanationService
from desktop.app.services.history_service import HistoryService
from desktop.app.services.settings_service import AppSettings, SettingsService
from desktop.app.services.simulation_service import SCENARIOS, SimulationService


def test_settings_service_persists_and_masks_secret(tmp_path: Path):
    cfg_path = tmp_path / "settings.json"
    svc = SettingsService(settings_path=cfg_path)
    cfg = AppSettings(
        theme_variant="deep_obsidian",
        accent="violet",
        ai_provider="openai_compatible",
        ai_api_key="sk-secret-test-key",
    )
    svc.save(cfg)

    assert "sk-secret-test-key" not in repr(cfg)
    assert cfg.to_safe_dict()["ai_api_key"] == "***"

    reloaded = SettingsService(settings_path=cfg_path)
    assert reloaded.settings.theme_variant == "deep_obsidian"
    assert reloaded.settings.accent == "violet"
    assert reloaded.settings.ai_api_key == "sk-secret-test-key"


def test_history_service_crud_and_aggregates(tmp_path: Path):
    db_path = tmp_path / "history.db"
    svc = HistoryService(db_path=db_path)
    assert svc.get_aggregate_stats()["total_scans"] == 0

    bundle = {
        "summary": {"total_sessions": 10, "normal_count": 8, "suspicious_count": 1, "anomaly_count": 1},
        "metadata": {"run_name": "random_forest_v2", "model_version": "v2.0"},
        "operating_point": {"name": "balanced_f1"},
        "predictions": [
            {
                "entity_id": "blk_1",
                "predicted_label": "Anomaly",
                "anomaly_score": 0.91,
                "severity_estimate": "Critical",
            },
            {
                "entity_id": "blk_2",
                "predicted_label": "Normal",
                "anomaly_score": 0.01,
                "severity_estimate": "Low",
            },
        ],
    }
    sid = svc.record_scan("sample.log", ["sample.log"], 0.42, bundle, is_synthetic=False)
    svc.record_scan("synth", [], 0.12, bundle, is_synthetic=True)

    # Real stats exclude synthetic by default.
    stats = svc.get_aggregate_stats(include_synthetic=False)
    assert stats["total_scans"] == 1
    assert stats["total_anomalies"] == 1
    assert stats["severity_counts"]["Critical"] == 1

    alerts = svc.get_recent_anomalies(include_synthetic=False)
    assert len(alerts) == 1 and alerts[0]["entity_id"] == "blk_1"

    assert svc.get_scan(sid) is not None
    assert svc.delete_scan(sid) is True
    assert svc.clear_history() == 1


def test_explanation_service_evidence_and_hypotheses():
    svc = ExplanationService()
    anom_rec = {
        "entity_id": "blk_99",
        "predicted_label": "Anomaly",
        "anomaly_score": 0.88,
        "event_count": 14,
        "severity_estimate": "Critical",
        "explanation": "Flagged due to rare template E7.",
        "top_features": [
            {"feature": "rare_template_ratio", "label": "rare/unseen template ratio", "observed_value": 0.25, "train_mean": 0.004, "score_impact": 0.12}
        ],
        "sample_messages": "writeBlock blk_99 received exception java.io.IOException: Connection reset",
    }
    exp = svc.build_explanation(anom_rec, threshold=0.22)
    assert exp["contributing_features"]
    assert any("Write" in h["category"] for h in exp["root_cause_hypotheses"])
    assert "HYPOTHESES" in exp["disclaimer"]

    norm_exp = svc.build_explanation({"predicted_label": "Normal", "anomaly_score": 0.01, "event_count": 19})
    assert norm_exp["root_cause_hypotheses"] == []


def test_detection_service_loads_production_scans_and_exports(tmp_path: Path):
    svc = DetectionService()
    if not svc.model_path.exists():
        pytest.skip("production_engine.joblib not present")

    meta = svc.load_model()
    assert svc.is_loaded()
    assert meta["run_name"] == "random_forest_v2"
    assert meta["trained_at_display"]

    # Feature importances & reference assets
    assert len(svc.get_feature_importances(top_n=10)) == 10
    assert not svc.load_benchmark_summary().empty
    assert "phases" in svc.load_drift_summary()

    # Empty/missing file handling
    empty_file = tmp_path / "empty.log"
    empty_file.write_text("", encoding="utf-8")
    assert svc.preview_file(empty_file)["valid"] is False
    with pytest.raises(ValueError):
        svc.scan_file(empty_file)

    # Scan sample fixture
    sample_log = Path(__file__).resolve().parents[2] / "data" / "sample" / "hdfs_sample.log"
    res = svc.scan_file(sample_log, operating_point="balanced_f1", max_lines=1000)
    assert res["summary"]["total_sessions"] > 0

    csv_out = svc.export_results_csv(res["predictions"], tmp_path / "out.csv")
    json_out = svc.export_results_json(res, tmp_path / "out.json")
    assert csv_out.exists() and csv_out.stat().st_size > 0
    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert len(payload["predictions"]) == len(res["predictions"])


def test_simulation_service_all_scenarios_reproducible():
    det = DetectionService()
    if not det.model_path.exists():
        pytest.skip("production_engine.joblib not present")
    det.load_model()
    sim = SimulationService()

    for sc in SCENARIOS:
        gen = sim.generate_scenario(sc.key, num_blocks=20, anomaly_ratio=0.35, seed=7)
        assert gen["is_synthetic"] is True
        assert len(gen["lines"]) > 0
        assert len(gen["expected_labels"]) == 20

    # Full ML run on mixed workload + determinism check
    r1 = sim.run_simulation(det, "mixed_workload", num_blocks=30, anomaly_ratio=0.3, seed=42)
    r2 = sim.run_simulation(det, "mixed_workload", num_blocks=30, anomaly_ratio=0.3, seed=42)
    assert r1["is_synthetic"] is True
    assert r1["evaluation_metrics"]["has_both_classes"] is True
    assert r1["summary"] == r2["summary"]
