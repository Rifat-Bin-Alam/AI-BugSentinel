"""Tests for background ScanWorker and SimulationWorker threads."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from desktop.app.services.detection_service import DetectionService
from desktop.app.services.simulation_service import SimulationService
from desktop.app.workers.scan_worker import ScanWorker
from desktop.app.workers.simulation_worker import SimulationWorker


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_scan_worker_handles_valid_and_invalid_files(qapp, tmp_path: Path):
    svc = DetectionService()
    if not svc.model_path.exists():
        pytest.skip("production_engine.joblib not present")
    svc.load_model()

    bad_file = tmp_path / "empty.log"
    bad_file.write_text("", encoding="utf-8")
    good_file = Path(__file__).resolve().parents[2] / "data" / "sample" / "hdfs_sample.log"

    results = {}
    worker = ScanWorker(svc, [bad_file, good_file], max_lines_per_file=500)
    worker.scan_finished.connect(lambda bundle: results.setdefault("bundle", bundle))
    worker.scan_failed.connect(lambda msg: results.setdefault("error", msg))
    worker.start()
    assert worker.wait(15_000)
    qapp.processEvents()

    assert "error" not in results
    bundle = results["bundle"]
    assert bundle["summary"]["total_sessions"] > 0
    assert len(bundle["file_errors"]) == 1  # empty.log captured gracefully


def test_scan_worker_reports_unloaded_model(qapp, tmp_path: Path):
    svc = DetectionService()  # intentionally unloaded
    f = tmp_path / "a.log"
    f.write_text("[INFO] test", encoding="utf-8")

    errors = []
    worker = ScanWorker(svc, [f])
    worker.scan_failed.connect(errors.append)
    worker.start()
    assert worker.wait(5_000)
    qapp.processEvents()
    assert errors and "not loaded" in errors[0].lower()


def test_simulation_worker_runs_real_engine(qapp):
    svc = DetectionService()
    if not svc.model_path.exists():
        pytest.skip("production_engine.joblib not present")
    svc.load_model()

    out = {}
    worker = SimulationWorker(svc, SimulationService(), "repeated_failures", 20, 0.4, 42, "balanced_f1")
    worker.simulation_finished.connect(lambda r: out.setdefault("res", r))
    worker.simulation_failed.connect(lambda e: out.setdefault("err", e))
    worker.start()
    assert worker.wait(15_000)
    qapp.processEvents()

    assert "err" not in out
    assert out["res"]["is_synthetic"] is True
    assert out["res"]["summary"]["total_sessions"] == 20
