"""Dashboard page with real KPIs, live charts, empty state, and benchmark snapshot."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from desktop.app.services.detection_service import DetectionService
from desktop.app.services.history_service import HistoryService
from desktop.app.theme import STATUS_COLORS
from desktop.app.widgets.chart_canvas import ChartCanvas
from desktop.app.widgets.glass_card import GlassCard, MetricCard, StatusBadge


class DashboardPage(QWidget):
    """Overview dashboard backed strictly by real scan history & validated model metadata."""

    navigate_requested = Signal(str)
    open_scan_requested = Signal(int)

    def __init__(
        self,
        detection_service: DetectionService,
        history_service: HistoryService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._detection = detection_service
        self._history = history_service
        self._scan_status = "Idle"

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        self._root = QVBoxLayout(content)
        self._root.setContentsMargins(20, 16, 20, 20)
        self._root.setSpacing(16)
        scroll.setWidget(content)
        outer.addWidget(scroll)

        # Header banner row
        hdr = QHBoxLayout()
        hdr_text = QVBoxLayout()
        title = QLabel("Security & Anomaly Overview")
        title.setObjectName("PageTitle")
        self._subtitle = QLabel("Real-time workspace metrics derived from local scan history.")
        self._subtitle.setObjectName("MutedText")
        hdr_text.addWidget(title)
        hdr_text.addWidget(self._subtitle)
        hdr.addLayout(hdr_text, 1)

        self._scan_status_badge = StatusBadge("Scan: Idle", "info")
        self._model_badge = StatusBadge("Model: Checking...", "info")
        hdr.addWidget(self._scan_status_badge)
        hdr.addWidget(self._model_badge)
        self._root.addLayout(hdr)

        # KPI grid
        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(12)
        self.kpi_sessions = MetricCard("Scanned Sessions", "0", "Across local scans", "#22D3EE")
        self.kpi_anomalies = MetricCard("Anomalies Detected", "0", "Flagged as Anomaly", "#FB7185")
        self.kpi_suspicious = MetricCard("Suspicious", "0", "Borderline alerts", "#FBBF24")
        self.kpi_normal = MetricCard("Normal Sessions", "0", "Within baseline", "#34D399")
        self.kpi_rate = MetricCard("Detection Rate", "0.0%", "Anomalies / sessions", "#A78BFA")
        self.kpi_model = MetricCard("Active Model", "—", "Production engine", "#60A5FA")

        for idx, card in enumerate(
            (
                self.kpi_sessions,
                self.kpi_anomalies,
                self.kpi_suspicious,
                self.kpi_normal,
                self.kpi_rate,
                self.kpi_model,
            )
        ):
            kpi_grid.addWidget(card, idx // 3, idx % 3)
        self._root.addLayout(kpi_grid)

        # Stack: Empty state vs populated live charts + tables
        self._body_stack = QStackedWidget()
        self._body_stack.addWidget(self._build_empty_state())
        self._body_stack.addWidget(self._build_populated_view())
        self._root.addWidget(self._body_stack, 1)

        # Always visible historical offline benchmark card
        self._benchmark_card = GlassCard(padding=(16, 14, 16, 14))
        b_hdr = QHBoxLayout()
        b_title = QLabel("Historical HDFS_v1 Holdout Benchmark  (Offline Evaluation — Not Live Accuracy)")
        b_title.setObjectName("SectionTitle")
        self._bench_badge = StatusBadge("HDFS_v1 Holdout", "synthetic")
        b_hdr.addWidget(b_title, 1)
        b_hdr.addWidget(self._bench_badge)
        self._benchmark_card.body_layout.addLayout(b_hdr)

        self._bench_row = QHBoxLayout()
        self._bench_row.setSpacing(24)
        self._bench_labels: dict[str, QLabel] = {}
        for key, caption in [
            ("precision", "Precision"),
            ("recall", "Recall"),
            ("f1_score", "F1 Score"),
            ("pr_auc", "PR-AUC"),
            ("roc_auc", "ROC-AUC"),
            ("fp_fn", "FP / FN"),
        ]:
            box = QVBoxLayout()
            box.setSpacing(2)
            cap = QLabel(caption.upper())
            cap.setObjectName("TinyMuted")
            val = QLabel("—")
            val.setStyleSheet("font-size: 16px; font-weight: 700; color: #F1F5F9;")
            box.addWidget(cap)
            box.addWidget(val)
            self._bench_labels[key] = val
            self._bench_row.addLayout(box)
        self._bench_row.addStretch(1)
        btn_insights = QPushButton("Open Model Insights →")
        btn_insights.clicked.connect(lambda: self.navigate_requested.emit("insights"))
        self._bench_row.addWidget(btn_insights)
        self._benchmark_card.body_layout.addLayout(self._bench_row)
        self._root.addWidget(self._benchmark_card)

    def _build_empty_state(self) -> QWidget:
        card = GlassCard(padding=(32, 36, 32, 36))
        card.body_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.body_layout.setSpacing(12)

        headline = QLabel("Ready to Inspect Your Logs")
        headline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        headline.setStyleSheet("font-size: 19px; font-weight: 700; color: #F8FAFC;")

        body = QLabel(
            "No local log scans have been recorded yet. Load real application or HDFS logs "
            "to populate live charts, anomaly alerts, and AI-assisted explanations — or test "
            "the production engine with synthetic scenarios in the Simulation Lab."
        )
        body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.setWordWrap(True)
        body.setMaximumWidth(620)
        body.setObjectName("MutedText")

        btns = QHBoxLayout()
        btns.setAlignment(Qt.AlignmentFlag.AlignCenter)
        btns.setSpacing(12)
        b_scan = QPushButton("Scan Log Files")
        b_scan.setObjectName("PrimaryButton")
        b_scan.clicked.connect(lambda: self.navigate_requested.emit("scan"))
        b_sim = QPushButton("Open Simulation Lab")
        b_sim.clicked.connect(lambda: self.navigate_requested.emit("simulation"))
        btns.addWidget(b_scan)
        btns.addWidget(b_sim)

        card.body_layout.addWidget(headline)
        card.body_layout.addWidget(body)
        card.body_layout.addSpacing(6)
        card.body_layout.addLayout(btns)
        return card

    def _build_populated_view(self) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        # Charts row
        charts_row = QHBoxLayout()
        charts_row.setSpacing(12)

        c1 = GlassCard(padding=(12, 12, 12, 12))
        l1 = QLabel("Session Distribution")
        l1.setObjectName("SectionTitle")
        self._chart_dist = ChartCanvas(width=3.0, height=2.5)
        c1.body_layout.addWidget(l1)
        c1.body_layout.addWidget(self._chart_dist)

        c2 = GlassCard(padding=(12, 12, 12, 12))
        l2 = QLabel("Severity Breakdown")
        l2.setObjectName("SectionTitle")
        self._chart_sev = ChartCanvas(width=3.0, height=2.5)
        c2.body_layout.addWidget(l2)
        c2.body_layout.addWidget(self._chart_sev)

        c3 = GlassCard(padding=(12, 12, 12, 12))
        l3 = QLabel("Recent Scan Activity")
        l3.setObjectName("SectionTitle")
        self._chart_timeline = ChartCanvas(width=3.6, height=2.5)
        c3.body_layout.addWidget(l3)
        c3.body_layout.addWidget(self._chart_timeline)

        charts_row.addWidget(c1, 1)
        charts_row.addWidget(c2, 1)
        charts_row.addWidget(c3, 1.3)
        layout.addLayout(charts_row)

        # Tables row
        tables_row = QHBoxLayout()
        tables_row.setSpacing(12)

        scans_card = GlassCard(padding=(14, 12, 14, 12))
        sh = QHBoxLayout()
        st = QLabel("Recent Scans")
        st.setObjectName("SectionTitle")
        s_more = QPushButton("View History")
        s_more.clicked.connect(lambda: self.navigate_requested.emit("history"))
        sh.addWidget(st, 1)
        sh.addWidget(s_more)
        scans_card.body_layout.addLayout(sh)

        self._scans_table = QTableWidget(0, 4)
        self._scans_table.setHorizontalHeaderLabels(["Source", "Sessions", "Anomalies", "Status"])
        self._scans_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3):
            self._scans_table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self._scans_table.verticalHeader().setVisible(False)
        self._scans_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._scans_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._scans_table.setMinimumHeight(180)
        self._scans_table.cellDoubleClicked.connect(self._on_scan_row_activated)
        scans_card.body_layout.addWidget(self._scans_table)

        alerts_card = GlassCard(padding=(14, 12, 14, 12))
        ah = QHBoxLayout()
        at = QLabel("Recent Anomaly Alerts")
        at.setObjectName("SectionTitle")
        a_more = QPushButton("Open Results")
        a_more.clicked.connect(lambda: self.navigate_requested.emit("results"))
        ah.addWidget(at, 1)
        ah.addWidget(a_more)
        alerts_card.body_layout.addLayout(ah)

        self._alerts_table = QTableWidget(0, 4)
        self._alerts_table.setHorizontalHeaderLabels(["Session ID", "Label", "Score", "Severity"])
        self._alerts_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3):
            self._alerts_table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self._alerts_table.verticalHeader().setVisible(False)
        self._alerts_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._alerts_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._alerts_table.setMinimumHeight(180)
        self._alerts_table.cellDoubleClicked.connect(self._on_alert_row_activated)
        alerts_card.body_layout.addWidget(self._alerts_table)

        tables_row.addWidget(scans_card, 1)
        tables_row.addWidget(alerts_card, 1)
        layout.addLayout(tables_row)
        return container

    def set_scan_status(self, status: str) -> None:
        self._scan_status = status
        kind = "completed" if status == "Idle" else ("info" if "Scan" in status else "suspicious")
        self._scan_status_badge.set_badge(f"Scan: {status}", kind)

    def refresh(self, include_synthetic: bool = False) -> None:
        meta = self._detection.get_metadata()
        if self._detection.is_loaded():
            self._model_badge.set_badge(f"Model Ready: {meta['run_name']}", "ready")
            self.kpi_model.set_value(
                str(meta["run_name"]).replace("_", " "),
                f"{meta['model_version']} · {meta['feature_count']} features",
            )
        else:
            self._model_badge.set_badge("Model Error", "error")
            self.kpi_model.set_value("Unavailable", self._detection.get_status())

        # Historical offline benchmark metrics (strictly labeled as HDFS_v1 Holdout).
        hm = meta.get("holdout_metrics") or {}
        if hm:
            cm = hm.get("confusion_matrix", {})
            self._bench_labels["precision"].setText(f"{hm.get('precision', 0)*100:.2f}%")
            self._bench_labels["recall"].setText(f"{hm.get('recall', 0)*100:.2f}%")
            self._bench_labels["f1_score"].setText(f"{hm.get('f1_score', 0)*100:.2f}%")
            self._bench_labels["pr_auc"].setText(f"{hm.get('pr_auc', 0):.4f}")
            self._bench_labels["roc_auc"].setText(f"{hm.get('roc_auc', 0):.4f}")
            self._bench_labels["fp_fn"].setText(f"{cm.get('fp', 0)} / {cm.get('fn', 0)}")
            self._bench_badge.set_badge(
                f"Holdout: {hm.get('evaluated_sessions', 0):,} blocks", "synthetic"
            )
        else:
            for lbl in self._bench_labels.values():
                lbl.setText("N/A")

        stats = self._history.get_aggregate_stats(include_synthetic=include_synthetic)
        self.kpi_sessions.set_value(f"{stats['total_sessions']:,}", f"{stats['total_scans']} scan(s)")
        self.kpi_anomalies.set_value(f"{stats['total_anomalies']:,}", "Flagged as Anomaly")
        self.kpi_suspicious.set_value(f"{stats['total_suspicious']:,}", "Borderline alerts")
        self.kpi_normal.set_value(f"{stats['total_normal']:,}", "Within baseline")
        self.kpi_rate.set_value(f"{stats['detection_rate']*100:.2f}%", "Flagged / total")

        if stats["total_scans"] == 0:
            self._body_stack.setCurrentIndex(0)
            return

        self._body_stack.setCurrentIndex(1)
        self._render_charts(stats, include_synthetic=include_synthetic)
        self._populate_tables(include_synthetic=include_synthetic)

    def _render_charts(self, stats: dict, include_synthetic: bool) -> None:
        # 1. Distribution donut
        vals = [stats["total_normal"], stats["total_suspicious"], stats["total_anomalies"]]
        labels = ["Normal", "Suspicious", "Anomaly"]
        colors = [STATUS_COLORS["normal"], STATUS_COLORS["suspicious"], STATUS_COLORS["anomaly"]]
        filtered = [(l, v, c) for l, v, c in zip(labels, vals, colors) if v > 0]
        if filtered:
            self._chart_dist.clear()
            ax = self._chart_dist.figure.add_subplot(111)
            ax.set_facecolor((0, 0, 0, 0))
            wedges, _, _ = ax.pie(
                [x[1] for x in filtered],
                colors=[x[2] for x in filtered],
                startangle=90,
                wedgeprops={"width": 0.42, "edgecolor": "#0B1120", "linewidth": 1.5},
                autopct=lambda pct: f"{pct:.1f}%" if pct >= 3.0 else "",
                pctdistance=0.78,
                textprops={"color": "#F1F5F9", "fontsize": 8},
            )
            ax.legend(
                wedges,
                [f"{x[0]} ({x[1]:,})" for x in filtered],
                loc="lower center",
                bbox_to_anchor=(0.5, -0.14),
                ncol=len(filtered),
                fontsize=7.5,
                frameon=False,
            )
            self._chart_dist.draw()
        else:
            self._chart_dist.show_empty("No sessions scanned")

        # 2. Severity bar chart
        sev_map = stats["severity_counts"]
        sev_keys = ["Critical", "High", "Medium", "Low"]
        sev_vals = [sev_map.get(k, 0) for k in sev_keys]
        sev_colors = [
            STATUS_COLORS["critical"],
            STATUS_COLORS["high"],
            STATUS_COLORS["medium"],
            STATUS_COLORS["low"],
        ]
        self._chart_sev.clear()
        ax2 = self._chart_sev.figure.add_subplot(111)
        bars = ax2.bar(sev_keys, sev_vals, color=sev_colors, width=0.56)
        ax2.grid(axis="y", alpha=0.25)
        ax2.set_ylabel("Sessions")
        for b, v in zip(bars, sev_vals):
            if v > 0:
                ax2.text(
                    b.get_x() + b.get_width() / 2.0,
                    v + max(sev_vals) * 0.03,
                    f"{v:,}",
                    ha="center",
                    va="bottom",
                    fontsize=8,
                )
        self._chart_sev.draw()

        # 3. Recent scan activity timeline
        scans = list(reversed(self._history.list_scans(include_synthetic=include_synthetic, limit=12)))
        if scans:
            self._chart_timeline.clear()
            ax3 = self._chart_timeline.figure.add_subplot(111)
            xs = list(range(1, len(scans) + 1))
            anom_counts = [s["anomaly_count"] for s in scans]
            sess_counts = [s["session_count"] for s in scans]
            ax3.bar(xs, sess_counts, color="#38BDF8", alpha=0.35, label="Total sessions")
            ax3.plot(xs, anom_counts, color="#FB7185", marker="o", linewidth=2.0, label="Anomalies")
            ax3.set_xticks(xs)
            ax3.set_xticklabels([f"#{s['id']}" for s in scans], fontsize=7.5)
            ax3.set_ylabel("Count")
            ax3.grid(axis="y", alpha=0.25)
            ax3.legend(loc="upper left", fontsize=7.5)
            self._chart_timeline.draw()
        else:
            self._chart_timeline.show_empty("No scan timeline yet")

    def _populate_tables(self, include_synthetic: bool) -> None:
        scans = self._history.list_scans(include_synthetic=include_synthetic, limit=8)
        self._scans_table.setRowCount(len(scans))
        for r, s in enumerate(scans):
            src_item = QTableWidgetItem(s["source_name"])
            src_item.setData(Qt.ItemDataRole.UserRole, int(s["id"]))
            self._scans_table.setItem(r, 0, src_item)
            self._scans_table.setItem(r, 1, QTableWidgetItem(f"{s['session_count']:,}"))
            self._scans_table.setItem(r, 2, QTableWidgetItem(f"{s['anomaly_count']:,}"))
            self._scans_table.setItem(r, 3, QTableWidgetItem(s["status"]))

        alerts = self._history.get_recent_anomalies(limit=8, include_synthetic=include_synthetic)
        self._alerts_table.setRowCount(len(alerts))
        for r, a in enumerate(alerts):
            id_item = QTableWidgetItem(str(a.get("entity_id", "")))
            id_item.setData(Qt.ItemDataRole.UserRole, int(a["scan_id"]))
            self._alerts_table.setItem(r, 0, id_item)
            self._alerts_table.setItem(r, 1, QTableWidgetItem(str(a.get("predicted_label", ""))))
            self._alerts_table.setItem(r, 2, QTableWidgetItem(f"{a.get('anomaly_score', 0.0):.4f}"))
            self._alerts_table.setItem(r, 3, QTableWidgetItem(str(a.get("severity_estimate", ""))))

    def _on_scan_row_activated(self, row: int, _col: int) -> None:
        item = self._scans_table.item(row, 0)
        if item is not None:
            self.open_scan_requested.emit(int(item.data(Qt.ItemDataRole.UserRole)))

    def _on_alert_row_activated(self, row: int, _col: int) -> None:
        item = self._alerts_table.item(row, 0)
        if item is not None:
            self.open_scan_requested.emit(int(item.data(Qt.ItemDataRole.UserRole)))
