"""End-to-end tests for the BugSentinel AI FastAPI backend."""

from __future__ import annotations

import io
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import main as backend_main
from backend import services as backend_services
from backend.storage import WebHistoryStore


@pytest.fixture
def api_client(tmp_path: Path):
    """Provide a FastAPI TestClient wired to an isolated temporary SQLite database."""
    orig_store = backend_main.history_store
    backend_main.history_store = WebHistoryStore(db_path=tmp_path / "test_web_history.db")
    with TestClient(backend_main.app) as client:
        yield client
    backend_main.history_store = orig_store


def test_health_model_info_and_security_headers(api_client: TestClient):
    resp = api_client.get("/api/health")
    assert resp.status_code == 200
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("x-frame-options") == "DENY"
    assert resp.headers.get("referrer-policy") == "no-referrer"
    h = resp.json()
    assert h["status"] == "ok"
    assert h["app_version"] == "1.0.0"
    assert h["model_loaded"] is True
    assert h["model_name"] == "random_forest_v2"

    m = api_client.get("/api/model/info")
    assert m.status_code == 200
    info = m.json()
    assert info["run_name"] == "random_forest_v2"
    assert "model_path" not in info
    assert info["feature_count"] == 255
    assert len(info["feature_importances"]) > 0
    assert len(info["benchmark_summary"]) > 0
    assert "phases" in info["drift_summary"]


def test_upload_validation_and_oversized_guard(api_client: TestClient, monkeypatch):
    # Invalid extension
    r1 = api_client.post(
        "/api/scans/upload",
        files={"file": ("evil.exe", b"hello", "application/octet-stream")},
    )
    assert r1.status_code == 400

    # Empty file
    r2 = api_client.post(
        "/api/scans/upload",
        files={"file": ("empty.log", b"", "text/plain")},
    )
    assert r2.status_code == 400

    # Binary content masquerading as .log
    r3 = api_client.post(
        "/api/scans/upload",
        files={"file": ("bin.log", b"\x00\x01\x02binary", "text/plain")},
    )
    assert r3.status_code == 400

    # Oversized upload guard (bounded read returns 413)
    monkeypatch.setattr(backend_main, "MAX_UPLOAD_BYTES", 64)
    r4 = api_client.post(
        "/api/scans/upload",
        files={"file": ("huge.log", b"A" * 128, "text/plain")},
    )
    assert r4.status_code == 413


def test_malformed_log_upload_handled_gracefully(api_client: TestClient):
    malformed = "\n".join(
        [
            "### totally corrupted log line ###",
            "2026-12-24 10:12:33 ERROR api.gateway: Timeout waiting for upstream",
            "WARN missing timestamp and block id",
            "   ",
            "<<<BAD_JSON{{{",
        ]
    ).encode("utf-8")
    resp = api_client.post(
        "/api/scans/upload",
        files={"file": ("malformed.log", io.BytesIO(malformed), "text/plain")},
        data={"async_mode": "false", "save_to_history": "true"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["mode"] == "sync"
    assert data["scan_id"] is not None
    assert data["summary"]["total_sessions"] >= 1


def test_sample_scan_pagination_detail_export_and_history(api_client: TestClient):
    # Synchronous sample scan on the full 15,000-line / 2.03 MiB HDFS sample file
    scan_resp = api_client.post(
        "/api/scans/sample",
        json={"operating_point": "balanced_f1", "max_lines": 0, "save_to_history": True, "async_mode": False},
    )
    assert scan_resp.status_code == 200
    data = scan_resp.json()
    scan_id = data["scan_id"]
    assert scan_id is not None
    assert data["summary"]["total_sessions"] > 1000

    # Server-side pagination + filter + sort
    res_resp = api_client.get(
        f"/api/history/{scan_id}/results?page=1&page_size=20&label=Anomaly&sort_by=anomaly_score&sort_dir=desc"
    )
    assert res_resp.status_code == 200
    paged = res_resp.json()
    assert len(paged["items"]) == 20
    assert paged["total_filtered"] == data["summary"]["anomaly_count"]
    assert paged["items"][0]["anomaly_score"] >= paged["items"][-1]["anomaly_score"]

    # Detail explanation endpoint
    entity_id = paged["items"][0]["entity_id"]
    det_resp = api_client.get(f"/api/history/{scan_id}/results/{entity_id}")
    assert det_resp.status_code == 200
    detail = det_resp.json()
    assert detail["record"]["entity_id"] == entity_id
    assert "HYPOTHESES" in detail["explanation_detail"]["disclaimer"]

    # CSV and JSON exports
    csv_resp = api_client.get(f"/api/history/{scan_id}/export?format=csv")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert entity_id in csv_resp.text

    json_resp = api_client.get(f"/api/history/{scan_id}/export?format=json")
    assert json_resp.status_code == 200
    exported = json_resp.json()
    assert exported["scan_id"] == scan_id
    assert "model_path" not in exported["metadata"]

    # History search works
    h_search = api_client.get("/api/history?search=hdfs_sample").json()
    assert h_search["total"] == 1
    h_miss = api_client.get("/api/history?search=does_not_exist").json()
    assert h_miss["total"] == 0

    # Dashboard summary reflects real stored scan
    dash = api_client.get("/api/dashboard/summary").json()
    assert dash["total_scans"] == 1
    assert dash["total_sessions"] == data["summary"]["total_sessions"]

    # Delete & clear
    del_resp = api_client.delete(f"/api/history/{scan_id}")
    assert del_resp.status_code == 200
    assert api_client.get("/api/history").json()["total"] == 0


def test_csv_formula_injection_neutralization():
    csv_bytes = backend_services.WebDetectionService.build_csv_bytes(
        [
            {
                "entity_id": "blk_1",
                "predicted_label": "Anomaly",
                "binary_prediction": "Anomaly",
                "anomaly_score": 0.91,
                "explanation": "=CMD|'/C calc'!A0",
            },
            {
                "entity_id": "blk_2",
                "predicted_label": "Normal",
                "binary_prediction": "Normal",
                "anomaly_score": 0.01,
                "explanation": "+SUM(A1:A2)",
            },
        ]
    )
    text = csv_bytes.decode("utf-8")
    assert "'=CMD" in text
    assert "'+SUM" in text


def test_async_upload_job_polling_and_concurrent_health(api_client: TestClient):
    sample_path = Path(__file__).resolve().parents[2] / "data" / "sample" / "hdfs_sample.log"
    content = b"\n".join(sample_path.read_bytes().splitlines()[:250])
    resp = api_client.post(
        "/api/scans/upload",
        files={"file": ("small_hdfs.log", io.BytesIO(content), "text/plain")},
        data={"async_mode": "true", "operating_point": "balanced_f1", "save_to_history": "true"},
    )
    assert resp.status_code == 200
    job = resp.json()
    assert job["mode"] == "async"
    job_id = job["job_id"]

    final = None
    for _ in range(120):
        assert api_client.get("/api/health").status_code == 200
        st = api_client.get(f"/api/scans/jobs/{job_id}").json()
        if st["status"] in ("completed", "failed"):
            final = st
            break
        time.sleep(0.25)
    assert final is not None
    assert final["status"] == "completed"
    assert final["scan_id"] is not None


def test_async_job_cancel_skips_history(api_client: TestClient):
    sample_path = Path(__file__).resolve().parents[2] / "data" / "sample" / "hdfs_sample.log"
    content = b"\n".join(sample_path.read_bytes().splitlines()[:250])
    resp = api_client.post(
        "/api/scans/upload",
        files={"file": ("cancel_me.log", io.BytesIO(content), "text/plain")},
        data={"async_mode": "true", "operating_point": "balanced_f1", "save_to_history": "true"},
    )
    assert resp.status_code == 200
    job_id = resp.json()["job_id"]

    cancel_resp = api_client.post(f"/api/scans/jobs/{job_id}/cancel")
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] in ("cancelling", "cancelled")

    final = None
    for _ in range(200):
        st = api_client.get(f"/api/scans/jobs/{job_id}").json()
        if st["status"] in ("cancelled", "completed", "failed"):
            final = st
            break
        time.sleep(0.2)
    assert final is not None
    assert final["status"] == "cancelled"
    assert api_client.get("/api/history").json()["total"] == 0


def test_settings_persistence_secret_masking_and_reset(api_client: TestClient):
    initial = api_client.get("/api/settings").json()
    assert initial["default_operating_point"] == "balanced_f1"
    assert initial["external_ai_enabled"] is False
    assert initial["has_api_key"] is False
    assert initial["local_only_privacy"] is True

    secret_val = "sk-test-super-secret-9876"
    upd = api_client.put(
        "/api/settings",
        json={
            "default_operating_point": "high_recall",
            "default_page_size": 25,
            "reduced_motion": True,
            "external_ai_provider": "openai_compatible",
            "external_ai_api_key": secret_val,
        },
    )
    assert upd.status_code == 200
    body = upd.json()
    assert body["default_operating_point"] == "high_recall"
    assert body["default_page_size"] == 25
    assert body["reduced_motion"] is True
    assert body["has_api_key"] is True
    assert body["api_key_masked"].endswith("9876")
    assert secret_val not in upd.text

    # Reset restores safe defaults and clears key
    rst = api_client.post("/api/settings/reset").json()
    assert rst["default_operating_point"] == "balanced_f1"
    assert rst["external_ai_enabled"] is False
    assert rst["has_api_key"] is False


def test_simulation_all_11_scenarios_and_reproducibility(api_client: TestClient):
    sc_resp = api_client.get("/api/simulation/scenarios")
    assert sc_resp.status_code == 200
    scenarios = sc_resp.json()["scenarios"]
    assert len(scenarios) == 11
    keys = {s["key"] for s in scenarios}
    assert "boundary_cases" in keys
    assert "malformed_logs" in keys

    for key in ("mixed_workload", "boundary_cases", "malformed_logs"):
        run1 = api_client.post(
            "/api/simulation/run",
            json={
                "scenario_key": key,
                "num_blocks": 30,
                "anomaly_ratio": 0.35,
                "seed": 42,
                "operating_point": "balanced_f1",
                "save_to_history": (key == "mixed_workload"),
            },
        )
        assert run1.status_code == 200
        sim1 = run1.json()
        assert sim1["is_synthetic"] is True
        assert sim1["summary"]["total_sessions"] >= 20

        run2 = api_client.post(
            "/api/simulation/run",
            json={
                "scenario_key": key,
                "num_blocks": 30,
                "anomaly_ratio": 0.35,
                "seed": 42,
                "operating_point": "balanced_f1",
                "save_to_history": False,
            },
        )
        assert run2.status_code == 200
        scores1 = [p["anomaly_score"] for p in sim1["predictions"]]
        scores2 = [p["anomaly_score"] for p in run2.json()["predictions"]]
        assert scores1 == scores2

    # Real dashboard stats exclude synthetic simulations by default
    dash = api_client.get("/api/dashboard/summary?include_synthetic=false").json()
    assert dash["total_scans"] == 0


def test_spa_static_mounting_helper(tmp_path: Path):
    from fastapi import FastAPI

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html><body>BugSentinel SPA</body></html>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('ok')", encoding="utf-8")

    mini_app = FastAPI()
    backend_main._mount_frontend_spa(mini_app, dist)
    with TestClient(mini_app) as client:
        r_index = client.get("/")
        assert r_index.status_code == 200
        assert "BugSentinel SPA" in r_index.text

        r_asset = client.get("/assets/app.js")
        assert r_asset.status_code == 200

        r_api = client.get("/api/nonexistent")
        assert r_api.status_code == 404
