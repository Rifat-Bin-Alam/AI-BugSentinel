"""Offscreen UI startup and navigation smoke tests."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from desktop.app import DEVELOPER_NAME, GITHUB_URL, PORTFOLIO_URL
from desktop.app.main_window import MainWindow
from desktop.app.navigation import NAV_ITEMS
from desktop.app.services.detection_service import DetectionService
from desktop.app.services.history_service import HistoryService
from desktop.app.services.settings_service import SettingsService


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_main_window_startup_all_pages_and_empty_to_populated(qapp, tmp_path: Path):
    settings = SettingsService(settings_path=tmp_path / "settings.json")
    history = HistoryService(db_path=tmp_path / "history.db")
    detection = DetectionService()
    has_model = detection.model_path.exists()

    win = MainWindow(
        settings_service=settings,
        history_service=history,
        detection_service=detection,
        auto_load_model=has_model,
    )
    assert win.dashboard_page._body_stack.currentIndex() == 0  # Empty state initially

    for item in NAV_ITEMS:
        win.navigate_to(item.key)
        assert win.stack.currentWidget() is win._pages[item.key]

    # Verify About metadata constants
    assert DEVELOPER_NAME == "Rifat Bin Alam"
    assert PORTFOLIO_URL == "https://rifat-bin-alam.vercel.app/"
    assert GITHUB_URL == "https://github.com/Rifat-Bin-Alam/AI-BugSentinel"

    # Simulate populated dashboard transition
    bundle = {
        "source_name": "smoke.log",
        "file_paths": ["smoke.log"],
        "duration_sec": 0.2,
        "status": "Completed",
        "metadata": {"run_name": "random_forest_v2", "model_version": "v2.0"},
        "operating_point": {"name": "balanced_f1", "anomaly_threshold": 0.22},
        "summary": {"total_sessions": 5, "normal_count": 4, "suspicious_count": 0, "anomaly_count": 1},
        "predictions": [
            {
                "entity_id": "blk_smoke_1",
                "predicted_label": "Anomaly",
                "anomaly_score": 0.85,
                "severity_estimate": "Critical",
                "event_count": 4,
                "explanation": "Flagged due to fault keyword ratio.",
                "sample_messages": "writeBlock blk_smoke_1 received exception",
                "source_file": "smoke.log",
            }
        ],
    }
    win._on_scan_completed(bundle, save_to_history=True)
    assert win.dashboard_page._body_stack.currentIndex() == 1  # Populated charts/tables
    win.navigate_to("results")
    assert win.results_page._model.rowCount() == 1

    win.close()
