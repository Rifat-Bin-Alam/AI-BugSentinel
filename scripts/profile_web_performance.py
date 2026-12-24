"""Measure real BugSentinel AI web backend startup, memory, scan speed, and concurrency."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import time
import warnings
from pathlib import Path

import numpy as np
import psutil
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from backend import main as backend_main
from backend.services import WebDetectionService
from backend.storage import WebHistoryStore


def rss_mb(proc: psutil.Process) -> float:
    return round(proc.memory_info().rss / (1024 * 1024), 2)


def main() -> None:
    proc = psutil.Process()
    report: dict[str, object] = {}

    rss_before = rss_mb(proc)
    svc = WebDetectionService()
    t0 = time.perf_counter()
    svc.load_model()
    load_sec = round(time.perf_counter() - t0, 4)
    rss_after = rss_mb(proc)
    assert svc.is_loaded, "Model failed to load"

    report["model"] = svc.get_health_info()
    report["model_load_sec"] = load_sec
    report["rss_before_load_mb"] = rss_before
    report["rss_after_load_mb"] = rss_after
    report["rss_model_delta_mb"] = round(rss_after - rss_before, 2)

    sample_path = REPO_ROOT / "data" / "sample" / "hdfs_sample.log"
    sample_lines = sample_path.read_text(encoding="utf-8", errors="replace").splitlines()

    # 1. Bit-identity check: with vs without warning suppression on 1,000 lines
    subset_1k = sample_lines[:1000]
    t_raw = time.perf_counter()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        raw_res = svc._engine.predict_log_lines(
            lines=subset_1k,
            templates_path=REPO_ROOT / "data" / "sample" / "hdfs_templates.csv",
            operating_point="balanced_f1",
            explain_all=False,
        )
    raw_sec = round(time.perf_counter() - t_raw, 4)

    t_svc = time.perf_counter()
    svc_res = svc.scan_lines(lines=subset_1k, source_name="verify_1k.log", operating_point="balanced_f1")
    svc_sec = round(time.perf_counter() - t_svc, 4)

    raw_scores = [p["anomaly_score"] for p in raw_res["predictions"]]
    svc_scores = [p["anomaly_score"] for p in svc_res["predictions"]]
    raw_labels = [p["predicted_label"] for p in raw_res["predictions"]]
    svc_labels = [p["predicted_label"] for p in svc_res["predictions"]]
    assert np.allclose(raw_scores, svc_scores, atol=0.0), "Scores differ after warning suppression!"
    assert raw_labels == svc_labels, "Labels differ after warning suppression!"
    report["bit_identity_check"] = {
        "lines": len(subset_1k),
        "sessions": len(svc_scores),
        "scores_exact_match": True,
        "labels_exact_match": True,
        "raw_sec": raw_sec,
        "service_sec": svc_sec,
    }

    # 2. Scan timings across small (1k), medium (15k), and large (45k) log inputs
    scan_benchmarks: list[dict[str, object]] = []
    # Build 45k synthetic-offset input by repeating hdfs_sample.log blocks with distinct prefixes
    lines_45k: list[str] = []
    for rep in range(3):
        suffix = f"99{rep}"
        for ln in sample_lines:
            lines_45k.append(ln.replace("blk_", f"blk_{suffix}") if "blk_" in ln else ln)

    for label, lines in (
        ("small_1k_lines", subset_1k),
        ("medium_15k_lines_hdfs_sample", sample_lines),
        ("large_45k_lines_3x_sample", lines_45k),
    ):
        r0 = rss_mb(proc)
        t_start = time.perf_counter()
        out = svc.scan_lines(lines=lines, source_name=f"{label}.log", operating_point="balanced_f1")
        elapsed = round(time.perf_counter() - t_start, 3)
        r1 = rss_mb(proc)
        scan_benchmarks.append(
            {
                "case": label,
                "lines": len(lines),
                "sessions": out["summary"]["total_sessions"],
                "anomalies": out["summary"]["anomaly_count"],
                "duration_sec": elapsed,
                "rss_before_mb": r0,
                "rss_after_mb": r1,
            }
        )
    report["scan_benchmarks"] = scan_benchmarks

    # 3. Concurrent responsiveness check while async scan runs
    with tempfile.TemporaryDirectory() as tmp:
        orig_store = backend_main.history_store
        backend_main.history_store = WebHistoryStore(db_path=Path(tmp) / "perf.db")
        try:
            with TestClient(backend_main.app) as client:
                payload = "\n".join(sample_lines[:2000]).encode("utf-8")
                up = client.post(
                    "/api/scans/upload",
                    files={"file": ("concurrent.log", io.BytesIO(payload), "text/plain")},
                    data={"async_mode": "true", "save_to_history": "true"},
                )
                job_id = up.json()["job_id"]
                latencies_ms: list[float] = []
                while True:
                    th = time.perf_counter()
                    hr = client.get("/api/health")
                    latencies_ms.append((time.perf_counter() - th) * 1000.0)
                    assert hr.status_code == 200
                    st = client.get(f"/api/scans/jobs/{job_id}").json()
                    if st["status"] in ("completed", "failed", "cancelled"):
                        break
                    time.sleep(0.05)
                report["concurrent_health_latency_ms"] = {
                    "samples": len(latencies_ms),
                    "p50_ms": round(float(np.median(latencies_ms)), 2),
                    "max_ms": round(float(np.max(latencies_ms)), 2),
                    "job_status": st["status"],
                }
        finally:
            backend_main.history_store = orig_store

    # 4. Simulation Lab determinism + metrics check
    sim_results: list[dict[str, object]] = []
    for key in ("normal_hdfs", "mixed_workload", "concept_drift_late", "boundary_cases", "malformed_logs"):
        res1 = svc.run_simulation(scenario_key=key, num_blocks=40, anomaly_ratio=0.35, seed=42)
        res2 = svc.run_simulation(scenario_key=key, num_blocks=40, anomaly_ratio=0.35, seed=42)
        s1 = [p["anomaly_score"] for p in res1["predictions"]]
        s2 = [p["anomaly_score"] for p in res2["predictions"]]
        assert s1 == s2, f"Simulation {key} is not deterministic!"
        sim_results.append(
            {
                "scenario": key,
                "deterministic": True,
                "sessions": res1["summary"]["total_sessions"],
                "anomalies": res1["summary"]["anomaly_count"],
                "duration_sec": res1["duration_sec"],
                "metrics": res1["evaluation_metrics"],
            }
        )
    report["simulations"] = sim_results
    report["peak_rss_mb"] = rss_mb(proc)

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
