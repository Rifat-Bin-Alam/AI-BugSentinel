"""Capture high-resolution screenshots of the BugSentinel AI desktop app using real Windows fonts."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "windows")

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from desktop.app.main_window import MainWindow
from desktop.app.services.detection_service import DetectionService
from desktop.app.services.history_service import HistoryService
from desktop.app.services.settings_service import SettingsService
from desktop.app.services.simulation_service import SimulationService


def _pump(app: QApplication, count: int = 12) -> None:
    for _ in range(count):
        app.processEvents()


def main() -> int:
    out_dir = REPO_ROOT / "docs" / "screenshots"
    out_dir.mkdir(parents=True, exist_ok=True)

    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        settings = SettingsService(settings_path=tmp_path / "settings.json")
        history = HistoryService(db_path=tmp_path / "history.db")
        detection = DetectionService()
        win = MainWindow(
            settings_service=settings,
            history_service=history,
            detection_service=detection,
            auto_load_model=True,
        )
        win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, False)
        win.resize(1440, 900)
        win.show()
        _pump(app)

        sample_log = REPO_ROOT / "data" / "sample" / "hdfs_sample.log"
        scan1 = detection.scan_file(sample_log, operating_point="balanced_f1", max_lines=5000)
        scan1["source_name"] = "hdfs_sample_part1.log"
        history.record_scan("hdfs_sample_part1.log", [str(sample_log)], scan1["duration_sec"], scan1)

        scan2 = detection.scan_file(sample_log, operating_point="balanced_f1", max_lines=12000)
        scan2["source_name"] = "hdfs_sample.log"
        history.record_scan("hdfs_sample.log", [str(sample_log)], scan2["duration_sec"], scan2)

        sim_res = SimulationService().run_simulation(
            detection,
            scenario_key="mixed_workload",
            num_blocks=80,
            anomaly_ratio=0.32,
            seed=42,
            operating_point="balanced_f1",
        )
        win.simulation_page._on_finished(sim_res)
        win.results_page.load_bundle(scan2)
        win.scan_page.add_paths([str(sample_log)])
        win._refresh_views()
        win.toast.hide()
        _pump(app, 18)

        captures = [
            ("dashboard", "01_dashboard.png"),
            ("scan", "02_scan_logs.png"),
            ("results", "03_detection_results.png"),
            ("simulation", "04_simulation_lab.png"),
            ("insights", "05_model_insights.png"),
            ("about", "06_about.png"),
        ]
        for page_key, filename in captures:
            win.navigate_to(page_key)
            win.toast.hide()
            _pump(app, 20)
            target = out_dir / filename
            win.grab().save(str(target), "PNG")
            print(f"Captured {target} ({target.stat().st_size:,} bytes)")

        win.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
