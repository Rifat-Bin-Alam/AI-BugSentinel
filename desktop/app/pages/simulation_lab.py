"""Interactive Simulation Lab using real production ML inference on clearly marked synthetic logs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from desktop.app.services.detection_service import DetectionService
from desktop.app.services.settings_service import SettingsService
from desktop.app.services.simulation_service import SimulationService
from desktop.app.theme import STATUS_COLORS
from desktop.app.widgets.chart_canvas import ChartCanvas
from desktop.app.widgets.glass_card import GlassCard, MetricCard, StatusBadge
from desktop.app.workers.simulation_worker import SimulationWorker


class SimulationLabPage(QWidget):
    """Repeatable synthetic log scenario lab running the real production engine."""

    simulation_completed = Signal(dict)
    notify = Signal(str, str)

    def __init__(
        self,
        detection_service: DetectionService,
        simulation_service: SimulationService,
        settings_service: SettingsService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._detection = detection_service
        self._sim = simulation_service
        self._settings = settings_service
        self._worker: SimulationWorker | None = None
        self._last_result: dict[str, Any] | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 20)
        root.setSpacing(12)

        # Header with explicit SYNTHETIC DATA badge
        hdr = QHBoxLayout()
        ht = QVBoxLayout()
        title = QLabel("Simulation Lab")
        title.setObjectName("PageTitle")
        sub = QLabel(
            "Generate deterministic synthetic HDFS scenarios and score them with the real "
            "production ML engine without altering weights or thresholds."
        )
        sub.setObjectName("MutedText")
        ht.addWidget(title)
        ht.addWidget(sub)
        hdr.addLayout(ht, 1)
        hdr.addWidget(StatusBadge("SYNTHETIC DATA ONLY", "synthetic"))
        root.addLayout(hdr)

        # Controls card
        ctrl_card = GlassCard(padding=(14, 12, 14, 12))
        grid = QGridLayout()
        grid.setSpacing(10)

        self._scenario_combo = QComboBox()
        for sc in self._sim.list_scenarios():
            self._scenario_combo.addItem(sc.title, sc.key)
        self._scenario_combo.currentIndexChanged.connect(self._on_scenario_changed)

        self._blocks_spin = QSpinBox()
        self._blocks_spin.setRange(20, 250)
        self._blocks_spin.setValue(60)

        self._ratio_spin = QDoubleSpinBox()
        self._ratio_spin.setRange(0.0, 1.0)
        self._ratio_spin.setSingleStep(0.05)
        self._ratio_spin.setValue(0.35)

        self._seed_spin = QSpinBox()
        self._seed_spin.setRange(0, 999999)
        self._seed_spin.setValue(42)

        self._op_combo = QComboBox()
        self._btn_run = QPushButton("Run Simulation")
        self._btn_run.setObjectName("PrimaryButton")
        self._btn_run.clicked.connect(self.run_simulation)

        self._btn_export = QPushButton("Export JSON")
        self._btn_export.setEnabled(False)
        self._btn_export.clicked.connect(self._export_json)

        grid.addWidget(QLabel("Scenario:"), 0, 0)
        grid.addWidget(self._scenario_combo, 0, 1, 1, 3)
        grid.addWidget(QLabel("Blocks:"), 0, 4)
        grid.addWidget(self._blocks_spin, 0, 5)

        grid.addWidget(QLabel("Anomaly Ratio:"), 1, 0)
        grid.addWidget(self._ratio_spin, 1, 1)
        grid.addWidget(QLabel("Seed:"), 1, 2)
        grid.addWidget(self._seed_spin, 1, 3)
        grid.addWidget(QLabel("Threshold:"), 1, 4)
        grid.addWidget(self._op_combo, 1, 5)

        self._scenario_desc = QLabel("")
        self._scenario_desc.setObjectName("MutedText")
        ctrl_card.body_layout.addLayout(grid)

        act_row = QHBoxLayout()
        act_row.addWidget(self._scenario_desc, 1)
        self._prog = QProgressBar()
        self._prog.setFixedWidth(140)
        self._prog.setVisible(False)
        act_row.addWidget(self._prog)
        act_row.addWidget(self._btn_export)
        act_row.addWidget(self._btn_run)
        ctrl_card.body_layout.addLayout(act_row)
        root.addWidget(ctrl_card)

        # KPI metrics strip
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.m_prec = MetricCard("Precision", "—", "Synthetic eval", "#22D3EE")
        self.m_rec = MetricCard("Recall", "—", "Synthetic eval", "#34D399")
        self.m_f1 = MetricCard("F1 Score", "—", "Synthetic eval", "#A78BFA")
        self.m_fpr = MetricCard("False Pos. Rate", "—", "Synthetic eval", "#FB7185")
        for m in (self.m_prec, self.m_rec, self.m_f1, self.m_fpr):
            kpi_row.addWidget(m)
        root.addLayout(kpi_row)

        # Charts + tabs
        tabs = QTabWidget()

        # Tab 1: Overview Charts
        charts_tab = QWidget()
        cl = QHBoxLayout(charts_tab)
        cl.setContentsMargins(10, 10, 10, 10)
        self._cm_chart = ChartCanvas(width=4.2, height=3.0)
        self._cm_chart.show_empty("Run a simulation to view confusion matrix")
        self._score_chart = ChartCanvas(width=5.2, height=3.0)
        self._score_chart.show_empty("Run a simulation to view score distribution")
        cl.addWidget(self._cm_chart, 1)
        cl.addWidget(self._score_chart, 1.3)
        tabs.addTab(charts_tab, "Metrics && Confusion Matrix")

        # Tab 2: Expected vs Predicted Table
        self._cmp_table = QTableWidget(0, 6)
        self._cmp_table.setHorizontalHeaderLabels(
            ["Block ID", "Expected (Synth)", "Predicted", "Score (Uncal.)", "Events", "Explanation"]
        )
        self._cmp_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self._cmp_table.verticalHeader().setVisible(False)
        self._cmp_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._cmp_table.setAlternatingRowColors(True)
        tabs.addTab(self._cmp_table, "Expected vs Predicted")

        # Tab 3: Generated Logs
        self._logs_view = QPlainTextEdit()
        self._logs_view.setReadOnly(True)
        self._logs_view.setStyleSheet('font-family: "Cascadia Code", "Consolas", monospace; font-size: 11px;')
        tabs.addTab(self._logs_view, "Generated Synthetic Logs")

        root.addWidget(tabs, 1)

        self.refresh_operating_points()
        self._on_scenario_changed(0)

    def refresh_operating_points(self) -> None:
        self._op_combo.clear()
        pts = list(self._detection.get_operating_points().keys()) or ["balanced_f1"]
        self._op_combo.addItems(pts)

    def _on_scenario_changed(self, _idx: int) -> None:
        key = self._scenario_combo.currentData()
        scenarios = {s.key: s for s in self._sim.list_scenarios()}
        if key in scenarios:
            sc = scenarios[key]
            self._scenario_desc.setText(sc.description)
            self._blocks_spin.setValue(sc.default_blocks)
            self._ratio_spin.setValue(sc.default_anomaly_ratio)
            self._ratio_spin.setEnabled(key != "normal_hdfs")

    def run_simulation(self) -> None:
        if self._worker is not None:
            return
        if not self._detection.is_loaded():
            self.notify.emit("Production model is not loaded.", "error")
            return
        self._btn_run.setEnabled(False)
        self._prog.setVisible(True)
        self._prog.setValue(10)

        self._worker = SimulationWorker(
            detection_service=self._detection,
            simulation_service=self._sim,
            scenario_key=str(self._scenario_combo.currentData()),
            num_blocks=int(self._blocks_spin.value()),
            anomaly_ratio=float(self._ratio_spin.value()),
            seed=int(self._seed_spin.value()),
            operating_point=self._op_combo.currentText() or "balanced_f1",
            parent=self,
        )
        self._worker.progress_changed.connect(lambda pct, _msg: self._prog.setValue(pct))
        self._worker.simulation_finished.connect(self._on_finished)
        self._worker.simulation_failed.connect(self._on_failed)
        self._worker.start()

    def _cleanup_worker(self) -> None:
        if self._worker is not None:
            self._worker.wait(2000)
            self._worker.deleteLater()
            self._worker = None
        self._btn_run.setEnabled(True)
        self._prog.setVisible(False)

    def _on_finished(self, result: dict[str, Any]) -> None:
        self._cleanup_worker()
        self._last_result = result
        self._btn_export.setEnabled(True)

        metrics = result.get("evaluation_metrics", {})
        cm = metrics.get("confusion_matrix", {"tn": 0, "fp": 0, "fn": 0, "tp": 0})
        if metrics.get("has_both_classes"):
            self.m_prec.set_value(f"{metrics['precision']*100:.1f}%")
            self.m_rec.set_value(f"{metrics['recall']*100:.1f}%")
            self.m_f1.set_value(f"{metrics['f1_score']*100:.1f}%")
        else:
            self.m_prec.set_value("N/A", "Single class")
            self.m_rec.set_value("N/A", "Single class")
            self.m_f1.set_value("N/A", "Single class")
        self.m_fpr.set_value(f"{metrics.get('fpr', 0.0)*100:.2f}%", f"FP={cm['fp']} / FN={cm['fn']}")

        # Confusion matrix plot (dark-friendly palette with guaranteed text contrast)
        mat = np.array([[cm["tn"], cm["fp"]], [cm["fn"], cm["tp"]]])
        self._cm_chart.clear()
        ax = self._cm_chart.figure.add_subplot(111)
        ax.imshow(mat, cmap="Blues", interpolation="nearest", vmin=0, vmax=max(int(mat.max()), 1))
        ax.set_xticks([0, 1])
        ax.set_yticks([0, 1])
        ax.set_xticklabels(["Pred Normal", "Pred Anomaly"])
        ax.set_yticklabels(["Exp Normal", "Exp Anomaly"])
        ax.set_title(f"Synthetic Confusion Matrix ({result['scenario_title']})", fontsize=10)
        thresh = max(mat.max() / 2.0, 0.5)
        tags = [["TN", "FP"], ["FN", "TP"]]
        for i in range(2):
            for j in range(2):
                is_dark_cell = mat[i, j] > thresh
                ax.text(
                    j,
                    i,
                    f"{tags[i][j]}\n{mat[i, j]}",
                    ha="center",
                    va="center",
                    color="#F8FAFC" if is_dark_cell else "#0F172A",
                    fontweight="bold",
                    fontsize=12,
                )
        self._cm_chart.draw()

        # Score distribution plot
        preds = result.get("predictions", [])
        norm_s = [p["anomaly_score"] for p in preds if p.get("expected_label") == "Normal"]
        anom_s = [p["anomaly_score"] for p in preds if p.get("expected_label") == "Anomaly"]
        thr = result.get("operating_point", {}).get("anomaly_threshold")
        self._score_chart.clear()
        ax2 = self._score_chart.figure.add_subplot(111)
        if norm_s:
            ax2.hist(norm_s, bins=20, alpha=0.68, color=STATUS_COLORS["normal"], label=f"Normal ({len(norm_s)})")
        if anom_s:
            ax2.hist(anom_s, bins=20, alpha=0.68, color=STATUS_COLORS["anomaly"], label=f"Anomaly ({len(anom_s)})")
        if thr is not None:
            ax2.axvline(thr, color="#22D3EE", linestyle="--", linewidth=1.8, label=f"Threshold ({thr:.3f})")
        ax2.set_title("Uncalibrated Anomaly Score Distribution", fontsize=10)
        ax2.set_xlabel("Score (higher = more anomalous)")
        ax2.set_ylabel("Sessions")
        ax2.legend(fontsize=8)
        ax2.grid(axis="y", alpha=0.25)
        self._score_chart.draw()

        # Comparison table
        self._cmp_table.setRowCount(len(preds))
        for r, p in enumerate(preds):
            self._cmp_table.setItem(r, 0, QTableWidgetItem(str(p.get("entity_id", ""))))
            self._cmp_table.setItem(r, 1, QTableWidgetItem(str(p.get("expected_label", ""))))
            self._cmp_table.setItem(r, 2, QTableWidgetItem(str(p.get("predicted_label", ""))))
            self._cmp_table.setItem(r, 3, QTableWidgetItem(f"{p.get('anomaly_score', 0.0):.4f}"))
            self._cmp_table.setItem(r, 4, QTableWidgetItem(str(p.get("event_count", 0))))
            self._cmp_table.setItem(r, 5, QTableWidgetItem(str(p.get("explanation", ""))))

        # Generated logs preview (first 400 lines to stay snappy)
        lines = result.get("generated_lines", [])
        preview = "\n".join(lines[:400])
        if len(lines) > 400:
            preview += f"\n\n... ({len(lines) - 400:,} more synthetic lines truncated in preview)"
        self._logs_view.setPlainText(preview)

        self.notify.emit(
            f"Simulation complete ({len(preds)} synthetic blocks evaluated).", "success"
        )
        self.simulation_completed.emit(result)

    def _on_failed(self, err: str) -> None:
        self._cleanup_worker()
        self.notify.emit(f"Simulation failed: {err}", "error")

    def _export_json(self) -> None:
        if not self._last_result:
            return
        default_dir = self._settings.settings.default_export_dir
        Path(default_dir).mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Simulation Report (JSON)",
            str(Path(default_dir) / f"simulation_{self._last_result['scenario_key']}.json"),
            "JSON Files (*.json)",
        )
        if not path:
            return
        self._detection.export_results_json(self._last_result, path)
        self.notify.emit(f"Exported simulation report to {Path(path).name}", "success")
