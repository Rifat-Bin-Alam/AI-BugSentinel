"""Model Insights page displaying active model metadata, real feature importances, benchmarks, and drift."""

from __future__ import annotations

import numpy as np
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from desktop.app.services.detection_service import DetectionService
from desktop.app.widgets.chart_canvas import ChartCanvas
from desktop.app.widgets.glass_card import GlassCard, MetricCard, StatusBadge


class ModelInsightsPage(QWidget):
    """Presents real model metadata, Part 1 benchmark comparisons, drift analysis, and limitations."""

    def __init__(self, detection_service: DetectionService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._detection = detection_service

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        root = QVBoxLayout(content)
        root.setContentsMargins(20, 16, 20, 20)
        root.setSpacing(14)
        scroll.setWidget(content)
        outer.addWidget(scroll)

        # Header
        hdr = QHBoxLayout()
        ht = QVBoxLayout()
        title = QLabel("Model Insights & Evaluation")
        title.setObjectName("PageTitle")
        sub = QLabel(
            "Verified metadata, feature importances, full-timeline HDFS benchmarks, and concept drift analysis."
        )
        sub.setObjectName("MutedText")
        ht.addWidget(title)
        ht.addWidget(sub)
        hdr.addLayout(ht, 1)
        self._status_badge = StatusBadge("Checking...", "info")
        hdr.addWidget(self._status_badge)
        root.addLayout(hdr)

        # KPI row
        grid = QGridLayout()
        grid.setSpacing(12)
        self.c_model = MetricCard("Production Model", "—", "", "#22D3EE")
        self.c_thr = MetricCard("Decision Threshold", "—", "balanced_f1", "#A78BFA")
        self.c_feats = MetricCard("Feature Count", "—", "", "#60A5FA")
        self.c_f1 = MetricCard("Holdout F1 (HDFS)", "—", "14,377 blocks", "#34D399")
        self.c_prauc = MetricCard("Holdout PR-AUC", "—", "Untouched late split", "#FBBF24")
        self.c_speed = MetricCard("Inference Runtime", "—", "CPU / GPU profile", "#FB7185")
        for idx, card in enumerate(
            (self.c_model, self.c_thr, self.c_feats, self.c_f1, self.c_prauc, self.c_speed)
        ):
            grid.addWidget(card, idx // 3, idx % 3)
        root.addLayout(grid)

        # Metadata details card
        meta_card = GlassCard(padding=(16, 12, 16, 12))
        mt = QLabel("Model & Hardware Details")
        mt.setObjectName("SectionTitle")
        self._meta_label = QLabel("")
        self._meta_label.setWordWrap(True)
        self._meta_label.setObjectName("MutedText")
        meta_card.body_layout.addWidget(mt)
        meta_card.body_layout.addWidget(self._meta_label)
        root.addWidget(meta_card)

        # Charts row 1: Feature importances + Model Comparison
        row1 = QHBoxLayout()
        row1.setSpacing(12)

        fi_card = GlassCard(padding=(12, 12, 12, 12))
        fi_title = QLabel("Top Feature Importances (Active Model)")
        fi_title.setObjectName("SectionTitle")
        self._fi_chart = ChartCanvas(width=4.4, height=3.2)
        fi_card.body_layout.addWidget(fi_title)
        fi_card.body_layout.addWidget(self._fi_chart)

        cmp_card = GlassCard(padding=(12, 12, 12, 12))
        cmp_title = QLabel("Full-Timeline Holdout Comparison (Part 1 Benchmark)")
        cmp_title.setObjectName("SectionTitle")
        self._cmp_chart = ChartCanvas(width=4.6, height=3.2)
        cmp_card.body_layout.addWidget(cmp_title)
        cmp_card.body_layout.addWidget(self._cmp_chart)

        row1.addWidget(fi_card, 1)
        row1.addWidget(cmp_card, 1.08)
        root.addLayout(row1)

        # Charts row 2: Drift chart
        drift_card = GlassCard(padding=(14, 12, 14, 12))
        dt = QLabel("Temporal Drift Analysis — HDFS_v1 Workload Phases")
        dt.setObjectName("SectionTitle")
        self._drift_chart = ChartCanvas(width=8.6, height=3.0)
        drift_card.body_layout.addWidget(dt)
        drift_card.body_layout.addWidget(self._drift_chart)
        root.addWidget(drift_card)

        # Explicit Generalization Limitation Notice
        lim_card = GlassCard(subtle=True, padding=(14, 12, 14, 12))
        lt = QLabel("Important Generalization & Limitation Notice")
        lt.setObjectName("SectionTitle")
        lb = QLabel(
            "• These evaluation results reflect LogHub HDFS_v1 (a distributed filesystem benchmark "
            "whose official labels come from handcrafted rules over block traces).\n"
            "• BugSentinel AI does NOT claim 99% accuracy on every software system. Unrelated log "
            "domains (web servers, Kubernetes, Windows Event Logs) require domain-specific retraining.\n"
            "• Anomaly scores are uncalibrated ranking signals, not calibrated probabilities."
        )
        lb.setWordWrap(True)
        lb.setObjectName("MutedText")
        lim_card.body_layout.addWidget(lt)
        lim_card.body_layout.addWidget(lb)
        root.addWidget(lim_card)

        self.refresh()

    def refresh(self) -> None:
        meta = self._detection.get_metadata()
        hw = self._detection.get_hardware_profile()
        bench = self._detection.load_benchmark_summary()

        if self._detection.is_loaded():
            self._status_badge.set_badge("Model Loaded", "ready")
            self.c_model.set_value(str(meta["run_name"]), str(meta["model_version"]))
            thr = meta.get("thresholds", {})
            self.c_thr.set_value(
                f"{thr.get('anomaly_threshold', 0.0):.4f}",
                f"suspicious: {thr.get('suspicious_threshold', 0.0):.4f}",
            )
            self.c_feats.set_value(f"{meta['feature_count']}", str(meta.get("feature_mode", "")))
            hm = meta.get("holdout_metrics") or {}
            if hm:
                self.c_f1.set_value(
                    f"{hm.get('f1_score', 0)*100:.2f}%",
                    f"Prec {hm.get('precision', 0)*100:.1f}% · Rec {hm.get('recall', 0)*100:.1f}%",
                )
                self.c_prauc.set_value(
                    f"{hm.get('pr_auc', 0):.4f}",
                    f"ROC-AUC {hm.get('roc_auc', 0):.4f}",
                )
            else:
                self.c_f1.set_value("N/A", "No holdout metadata")
                self.c_prauc.set_value("N/A", "")
        else:
            self._status_badge.set_badge("Model Error", "error")

        # Speed from benchmark CSV matching current run_name
        speed_val = "CPU"
        speed_sub = f"device: {meta.get('device', 'cpu')}"
        if not bench.empty and "run_name" in bench.columns:
            match = bench[bench["run_name"] == meta.get("run_name")]
            if not match.empty:
                r = match.iloc[0]
                speed_val = f"{float(r['sessions_per_sec']):,.0f}/s"
                speed_sub = f"train {float(r['train_sec']):.2f}s · infer {float(r['infer_sec']):.3f}s"
        self.c_speed.set_value(speed_val, speed_sub)

        gpu_info = hw.get("gpu") or {}
        gpu_name = gpu_info.get("name", "None detected")
        self._meta_label.setText(
            f"<b>Dataset:</b> {meta.get('dataset_version', 'N/A')}  |  "
            f"<b>Trained:</b> {meta.get('trained_at_display', 'N/A')}  |  "
            f"<b>Device:</b> {meta.get('device', 'cpu').upper()} (Random Forest runs natively on CPU)<br>"
            f"<b>Host Hardware:</b> {hw.get('cpu_physical_cores')}C/{hw.get('cpu_logical_threads')}T CPU  ·  "
            f"{hw.get('ram_total_gb')} GiB RAM  ·  GPU: {gpu_name}"
        )

        self._render_feature_importances()
        self._render_benchmark_comparison(bench)
        self._render_drift_chart()

    def _render_feature_importances(self) -> None:
        items = self._detection.get_feature_importances(top_n=12)
        if not items:
            self._fi_chart.show_empty("Feature importances unavailable for this model")
            return
        names = [k for k, _ in items][::-1]
        vals = [v for _, v in items][::-1]
        self._fi_chart.clear()
        ax = self._fi_chart.figure.add_subplot(111)
        ax.barh(names, vals, color="#22D3EE", alpha=0.88)
        ax.set_xlabel("Importance / |Coef|")
        ax.tick_params(axis="y", labelsize=8)
        ax.grid(axis="x", alpha=0.25)
        self._fi_chart.draw()

    def _render_benchmark_comparison(self, bench) -> None:
        if bench.empty:
            self._cmp_chart.show_empty("Benchmark summary CSV not found")
            return
        short_names = [
            str(n).replace("_v2", "").replace("_baseline", " (base)").replace("_", " ")
            for n in bench["run_name"]
        ]
        x = np.arange(len(short_names))
        w = 0.26
        self._cmp_chart.clear()
        ax = self._cmp_chart.figure.add_subplot(111)
        ax.bar(x - w, bench["holdout_precision"], width=w, color="#22D3EE", label="Precision")
        ax.bar(x, bench["holdout_recall"], width=w, color="#34D399", label="Recall")
        ax.bar(x + w, bench["holdout_f1"], width=w, color="#A78BFA", label="F1 Score")
        ax.set_xticks(x)
        ax.set_xticklabels(short_names, rotation=28, ha="right", fontsize=7.5)
        ax.set_ylim(0.0, 1.08)
        ax.set_ylabel("Holdout Score")
        ax.grid(axis="y", alpha=0.25)
        ax.legend(loc="lower right", fontsize=8)
        self._cmp_chart.draw()

    def _render_drift_chart(self) -> None:
        drift = self._detection.load_drift_summary()
        phases = drift.get("phases", [])
        top_feats = drift.get("top_drifted_features", [])[:8]
        if not phases or not top_feats:
            self._drift_chart.show_empty("Drift analysis JSON not found")
            return

        self._drift_chart.clear()
        ax1 = self._drift_chart.figure.add_subplot(121)
        p_labels = [p["phase"].replace("Holdout ", "") for p in phases]
        e21 = [p.get("normal_has_E21_rate", 0.0) * 100.0 for p in phases]
        ax1.bar(p_labels, e21, color="#60A5FA", alpha=0.88)
        ax1.set_ylabel("Normal E21 Deleted (%)")
        ax1.set_ylim(0, 112)
        ax1.tick_params(axis="x", rotation=20, labelsize=7.5)
        ax1.set_title("Lifecycle Completion Shift Across Phases", fontsize=9.5)
        ax1.grid(axis="y", alpha=0.25)

        ax2 = self._drift_chart.figure.add_subplot(122)
        f_names = [f["feature"] for f in top_feats][::-1]
        psi = [f["psi"] for f in top_feats][::-1]
        ax2.barh(f_names, psi, color="#FB7185", alpha=0.88)
        ax2.axvline(0.25, color="#FBBF24", linestyle="--", linewidth=1.2, label="Severe (0.25)")
        ax2.set_xlabel("PSI (Train vs Holdout)")
        ax2.tick_params(axis="y", labelsize=8)
        ax2.set_title("Top Drifted Features", fontsize=9.5)
        ax2.legend(fontsize=7.5)
        ax2.grid(axis="x", alpha=0.25)
        self._drift_chart.draw()
