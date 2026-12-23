"""End-to-end tests for the BugSentinel AI FastAPI backend."""

from __future__ import annotations

import io
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import main as backend_main
from backend.storage import WebHistoryStore


@pytest.fixture
def api_client(tmp_path: Path):
    """Provide a FastAPI TestClient wired to an isolated temporary SQLite database."""
    orig_store = backend_main.history_store
    backend_main.history_store = WebHistoryStore(db_path=tmp_path / "test_web_history.db")
    with TestClient(backend_main.app) as client:
        yield client
    backend_main.history_store = orig_store


def test_health_and_model_info_no_local_paths(api_client: TestClient):
    resp = api_client.get("/api/health")
    assert resp.status_code == 200
    h = resp.json()
    assert h["status"] == "ok"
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


def test_upload_validation_errors(api_client: TestClient):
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

    # Dashboard summary reflects real stored scan
    dash = api_client.get("/api/dashboard/summary").json()
    assert dash["total_scans"] == 1
    assert dash["total_sessions"] == data["summary"]["total_sessions"]

    # Delete & clear
    del_resp = api_client.delete(f"/api/history/{scan_id}")
    assert del_resp.status_code == 200
    assert api_client.get("/api/history").json()["total"] == 0


def test_async_upload_job_polling(api_client: TestClient):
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
        st = api_client.get(f"/api/scans/jobs/{job_id}").json()
        if st["status"] in ("completed", "failed"):
            final = st
            break
        time.sleep(0.25)
    assert final is not None
    assert final["status"] == "completed"
    assert final["scan_id"] is not None


def test_simulation_scenarios_and_run(api_client: TestClient):
    sc_resp = api_client.get("/api/simulation/scenarios")
    assert sc_resp.status_code == 200
    scenarios = sc_resp.json()["scenarios"]
    assert len(scenarios) == 9

    run_resp = api_client.post(
        "/api/simulation/run",
        json={
            "scenario_key": "mixed_workload",
            "num_blocks": 30,
            "anomaly_ratio": 0.35,
            "seed": 42,
            "operating_point": "balanced_f1",
            "save_to_history": True,
        },
    )
    assert run_resp.status_code == 200
    sim = run_resp.json()
    assert sim["is_synthetic"] is True
    assert sim["evaluation_metrics"]["has_both_classes"] is True
    assert sim["summary"]["total_sessions"] == 30

    # Real dashboard stats exclude synthetic simulations by default
    dash = api_client.get("/api/dashboard/summary?include_synthetic=false").json()
    assert dash["total_scans"] == 0
