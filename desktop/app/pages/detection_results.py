"""Interactive Detection Results explorer with search, filtering, and AI explanations."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from desktop.app.services.detection_service import DetectionService
from desktop.app.services.explanation_service import ExplanationService
from desktop.app.services.settings_service import SettingsService
from desktop.app.theme import STATUS_COLORS
from desktop.app.widgets.glass_card import GlassCard, StatusBadge


class _ResultsTableModel(QAbstractTableModel):
    COLUMNS = [
        "Session ID",
        "Prediction",
        "Score",
        "Severity",
        "Events",
        "Timestamp",
        "Source",
    ]

    def __init__(self, records: list[dict[str, Any]] | None = None) -> None:
        super().__init__()
        self._records: list[dict[str, Any]] = records or []

    def set_records(self, records: list[dict[str, Any]]) -> None:
        self.beginResetModel()
        self._records = list(records)
        self.endResetModel()

    def record_at(self, row: int) -> dict[str, Any] | None:
        if 0 <= row < len(self._records):
            return self._records[row]
        return None

    def all_records(self) -> list[dict[str, Any]]:
        return self._records

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return len(self._records)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return len(self.COLUMNS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole) -> Any:  # noqa: N802
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.COLUMNS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        rec = self._records[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.UserRole:
            if col == 2:
                return float(rec.get("anomaly_score", 0.0))
            if col == 4:
                return int(rec.get("event_count", 0))
            return str(self.data(index, Qt.ItemDataRole.DisplayRole) or "")

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return str(rec.get("entity_id", ""))
            if col == 1:
                return str(rec.get("predicted_label", ""))
            if col == 2:
                return f"{float(rec.get('anomaly_score', 0.0)):.4f}"
            if col == 3:
                return str(rec.get("severity_estimate", ""))
            if col == 4:
                return str(int(rec.get("event_count", 0)))
            if col == 5:
                return str(rec.get("first_timestamp") or "N/A")
            if col == 6:
                return str(rec.get("source_file", ""))

        if role == Qt.ItemDataRole.ForegroundRole:
            if col == 1:
                lbl = str(rec.get("predicted_label", "")).lower()
                if lbl in STATUS_COLORS:
                    return QColor(STATUS_COLORS[lbl])
            if col == 3:
                sev = str(rec.get("severity_estimate", "")).lower()
                if sev in STATUS_COLORS:
                    return QColor(STATUS_COLORS[sev])
        return None


class _ResultsFilterProxy(QSortFilterProxyModel):
    def __init__(self) -> None:
        super().__init__()
        self._query = ""
        self._pred_filter = "All"
        self._sev_filter = "All"
        self.setSortRole(Qt.ItemDataRole.UserRole)

    def set_filters(self, query: str, pred_filter: str, sev_filter: str) -> None:
        self.beginFilterChange()
        self._query = query.strip().lower()
        self._pred_filter = pred_filter
        self._sev_filter = sev_filter
        self.endFilterChange()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:  # noqa: N802
        model: _ResultsTableModel = self.sourceModel()  # type: ignore[assignment]
        rec = model.record_at(source_row)
        if rec is None:
            return False
        if self._pred_filter != "All" and rec.get("predicted_label") != self._pred_filter:
            return False
        if self._sev_filter != "All" and rec.get("severity_estimate") != self._sev_filter:
            return False
        if self._query:
            hay = " ".join(
                [
                    str(rec.get("entity_id", "")),
                    str(rec.get("explanation", "")),
                    str(rec.get("source_file", "")),
                    str(rec.get("sample_messages", "")),
                ]
            ).lower()
            if self._query not in hay:
                return False
        return True


class DetectionResultsPage(QWidget):
    """Filterable, sortable results table paired with an evidence-grounded AI inspector."""

    notify = Signal(str, str)

    def __init__(
        self,
        detection_service: DetectionService,
        explanation_service: ExplanationService,
        settings_service: SettingsService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._detection = detection_service
        self._explainer = explanation_service
        self._settings = settings_service
        self._current_bundle: dict[str, Any] = {"predictions": []}
        self._current_record: dict[str, Any] | None = None
        self._current_offline_exp: dict[str, Any] | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 20)
        root.setSpacing(12)

        # Header
        hdr = QHBoxLayout()
        ht = QVBoxLayout()
        title = QLabel("Detection Results & Explanation Inspector")
        title.setObjectName("PageTitle")
        self._subtitle = QLabel(
            "No scan loaded yet. Run a scan or open a record from Detection History."
        )
        self._subtitle.setObjectName("MutedText")
        ht.addWidget(title)
        ht.addWidget(self._subtitle)
        hdr.addLayout(ht, 1)

        self._btn_export_csv = QPushButton("Export CSV")
        self._btn_export_csv.setEnabled(False)
        self._btn_export_csv.clicked.connect(self._export_csv)
        self._btn_export_json = QPushButton("Export JSON")
        self._btn_export_json.setObjectName("PrimaryButton")
        self._btn_export_json.setEnabled(False)
        self._btn_export_json.clicked.connect(self._export_json)
        hdr.addWidget(self._btn_export_csv)
        hdr.addWidget(self._btn_export_json)
        root.addLayout(hdr)

        # Filter bar
        filter_card = GlassCard(padding=(12, 10, 12, 10))
        frow = QHBoxLayout()
        frow.setSpacing(10)
        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("Search session ID, message text, or explanation...")
        self._search_input.textChanged.connect(self._apply_filters)

        self._pred_combo = QComboBox()
        self._pred_combo.addItems(["All", "Anomaly", "Suspicious", "Normal"])
        self._pred_combo.currentTextChanged.connect(self._apply_filters)

        self._sev_combo = QComboBox()
        self._sev_combo.addItems(["All", "Critical", "High", "Medium", "Low"])
        self._sev_combo.currentTextChanged.connect(self._apply_filters)

        self._count_lbl = QLabel("0 shown")
        self._count_lbl.setObjectName("MutedText")

        frow.addWidget(self._search_input, 2)
        frow.addWidget(QLabel("Label:"))
        frow.addWidget(self._pred_combo)
        frow.addWidget(QLabel("Severity:"))
        frow.addWidget(self._sev_combo)
        frow.addWidget(self._count_lbl)
        filter_card.body_layout.addLayout(frow)
        root.addWidget(filter_card)

        # Splitter: table on left, explanation inspector on right
        splitter = QSplitter(Qt.Orientation.Horizontal)

        self._model = _ResultsTableModel()
        self._proxy = _ResultsFilterProxy()
        self._proxy.setSourceModel(self._model)

        self._table = QTableView()
        self._table.setModel(self._proxy)
        self._table.setSortingEnabled(True)
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.verticalHeader().setVisible(False)
        for col in (0, 1, 2, 3, 4, 5):
            self._table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self._table.selectionModel().currentRowChanged.connect(self._on_row_selected)
        splitter.addWidget(self._table)

        # Right inspector card
        inspector_scroll = QScrollArea()
        inspector_scroll.setWidgetResizable(True)
        inspector_card = GlassCard(padding=(16, 14, 16, 14))
        self._insp_layout = inspector_card.body_layout

        ihdr = QHBoxLayout()
        self._insp_title = QLabel("Select a session to inspect")
        self._insp_title.setStyleSheet("font-size: 14px; font-weight: 700; color: #F8FAFC;")
        self._insp_badge = StatusBadge("—", "info")
        ihdr.addWidget(self._insp_title, 1)
        ihdr.addWidget(self._insp_badge)
        self._insp_layout.addLayout(ihdr)

        self._insp_meta = QLabel("Uncalibrated anomaly score, event count, and ML explanation appear here.")
        self._insp_meta.setWordWrap(True)
        self._insp_meta.setObjectName("MutedText")
        self._insp_layout.addWidget(self._insp_meta)

        self._score_bar = QProgressBar()
        self._score_bar.setRange(0, 100)
        self._score_bar.setValue(0)
        self._score_bar.setFormat("Score: %v / 100 (uncalibrated)")
        self._insp_layout.addWidget(self._score_bar)

        self._insp_summary = QLabel("")
        self._insp_summary.setWordWrap(True)
        self._insp_summary.setStyleSheet("color: #E2E8F0; line-height: 1.4;")
        self._insp_layout.addWidget(self._insp_summary)

        self._lbl_features = QLabel("Contributing Features & ML Attribution")
        self._lbl_features.setObjectName("SectionTitle")
        self._insp_layout.addWidget(self._lbl_features)
        self._txt_features = QLabel("—")
        self._txt_features.setWordWrap(True)
        self._txt_features.setObjectName("MutedText")
        self._insp_layout.addWidget(self._txt_features)

        self._lbl_hyp = QLabel("Candidate Root-Cause Hypotheses (Not Confirmed)")
        self._lbl_hyp.setObjectName("SectionTitle")
        self._insp_layout.addWidget(self._lbl_hyp)
        self._txt_hyp = QLabel("—")
        self._txt_hyp.setWordWrap(True)
        self._txt_hyp.setObjectName("MutedText")
        self._insp_layout.addWidget(self._txt_hyp)

        self._lbl_steps = QLabel("Suggested Investigation Steps")
        self._lbl_steps.setObjectName("SectionTitle")
        self._insp_layout.addWidget(self._lbl_steps)
        self._txt_steps = QLabel("—")
        self._txt_steps.setWordWrap(True)
        self._txt_steps.setObjectName("MutedText")
        self._insp_layout.addWidget(self._txt_steps)

        self._lbl_events = QLabel("Observed Log Events")
        self._lbl_events.setObjectName("SectionTitle")
        self._insp_layout.addWidget(self._lbl_events)
        self._txt_events = QPlainTextEdit()
        self._txt_events.setReadOnly(True)
        self._txt_events.setMinimumHeight(110)
        self._txt_events.setStyleSheet('font-family: "Cascadia Code", "Consolas", monospace; font-size: 11px;')
        self._insp_layout.addWidget(self._txt_events)

        self._btn_ai_enrich = QPushButton("Optional: Request External AI Summary")
        self._btn_ai_enrich.setEnabled(False)
        self._btn_ai_enrich.clicked.connect(self._request_ai_summary)
        self._insp_layout.addWidget(self._btn_ai_enrich)

        self._txt_disclaimer = QLabel(
            "Model scores are uncalibrated ranking values, not probabilities. "
            "Hypotheses are derived from observed evidence only."
        )
        self._txt_disclaimer.setWordWrap(True)
        self._txt_disclaimer.setObjectName("TinyMuted")
        self._insp_layout.addWidget(self._txt_disclaimer)
        self._insp_layout.addStretch(1)

        inspector_scroll.setWidget(inspector_card)
        splitter.addWidget(inspector_scroll)
        splitter.setSizes([700, 420])
        root.addWidget(splitter, 1)

    def load_bundle(self, bundle: dict[str, Any]) -> None:
        self._current_bundle = bundle
        preds = bundle.get("predictions", [])
        self._model.set_records(preds)
        summary = bundle.get("summary", {})
        source = bundle.get("source_name", "Scan Results")
        op_name = bundle.get("operating_point", {}).get("name", "balanced_f1")
        synth_tag = " [SYNTHETIC]" if bundle.get("is_synthetic") else ""
        self._subtitle.setText(
            f"{source}{synth_tag}  ·  {summary.get('total_sessions', len(preds)):,} sessions  ·  "
            f"{summary.get('anomaly_count', 0):,} anomalies  ·  operating point: {op_name}"
        )
        has_rows = len(preds) > 0
        self._btn_export_csv.setEnabled(has_rows)
        self._btn_export_json.setEnabled(has_rows)
        self._proxy.sort(2, Qt.SortOrder.DescendingOrder)
        self._apply_filters()

        if self._proxy.rowCount() > 0:
            self._table.selectRow(0)

    def _apply_filters(self) -> None:
        self._proxy.set_filters(
            query=self._search_input.text(),
            pred_filter=self._pred_combo.currentText(),
            sev_filter=self._sev_combo.currentText(),
        )
        shown = self._proxy.rowCount()
        total = self._model.rowCount()
        self._count_lbl.setText(f"{shown:,} / {total:,} shown")

    def _on_row_selected(self, current: QModelIndex, _previous: QModelIndex) -> None:
        if not current.isValid():
            return
        src_idx = self._proxy.mapToSource(current)
        rec = self._model.record_at(src_idx.row())
        if rec is None:
            return
        self._current_record = rec

        thr = self._current_bundle.get("operating_point", {}).get("anomaly_threshold")
        exp = self._explainer.build_explanation(rec, threshold=thr)
        self._current_offline_exp = exp

        pred_lbl = str(rec.get("predicted_label", "Normal"))
        self._insp_title.setText(str(rec.get("entity_id", "")))
        self._insp_badge.set_badge(pred_lbl, pred_lbl.lower())

        score = float(rec.get("anomaly_score", 0.0))
        thr_text = f"{float(thr):.4f}" if thr is not None else "N/A"
        self._insp_meta.setText(
            f"Uncalibrated Score: {score:.4f} (threshold {thr_text})  ·  "
            f"Severity: {rec.get('severity_estimate', 'N/A')}  ·  "
            f"Events: {rec.get('event_count', 0)}"
        )
        # Scale bar cleanly for both [0, 1] supervised scores and [-0.3, 0.3] IF scores.
        pct = int(max(0, min(100, round(score * 100)))) if 0 <= score <= 1 else int(max(0, min(100, round((score + 0.3) / 0.6 * 100))))
        self._score_bar.setValue(pct)
        self._score_bar.setFormat(f"Score: {score:.4f} (uncalibrated)")

        self._insp_summary.setText(exp["summary"])
        if exp["contributing_features"]:
            lines = [
                f"• <b>{f['label']}</b>: {f['detail']} (impact {f['impact']})"
                for f in exp["contributing_features"]
            ]
            self._txt_features.setText("<br>".join(lines))
        else:
            self._txt_features.setText("No anomalous feature deviations reported.")

        if exp["root_cause_hypotheses"]:
            h_lines = [
                f"• <b>{h['category']}</b><br>&nbsp;&nbsp;{h['rationale']}"
                for h in exp["root_cause_hypotheses"]
            ]
            self._txt_hyp.setText("<br>".join(h_lines))
        else:
            self._txt_hyp.setText("None — session aligns with normal baseline.")

        self._txt_steps.setText("<br>".join(f"• {s}" for s in exp["investigation_steps"]))
        self._txt_events.setPlainText("\n".join(exp["unusual_events"]) or "(No sample messages)")
        self._txt_disclaimer.setText(exp["disclaimer"])

        ai_ready = (
            self._settings.settings.ai_provider != "none"
            and bool(self._settings.settings.ai_endpoint.strip())
            and bool(self._settings.settings.ai_api_key.strip())
        )
        self._btn_ai_enrich.setEnabled(ai_ready)

    def _request_ai_summary(self) -> None:
        if not self._current_record or not self._current_offline_exp:
            return
        s = self._settings.settings
        try:
            note = self._explainer.enrich_with_external_ai(
                record=self._current_record,
                offline_explanation=self._current_offline_exp,
                endpoint=s.ai_endpoint,
                api_key=s.ai_api_key,
                model=s.ai_model or "gpt-4o-mini",
            )
            self._insp_summary.setText(f"{self._current_offline_exp['summary']}\n\n[AI Triage Note]\n{note}")
            self.notify.emit("External AI triage note added.", "success")
        except Exception as exc:  # noqa: BLE001
            self.notify.emit(str(exc), "error")

    def _export_csv(self) -> None:
        default_dir = self._settings.settings.default_export_dir
        Path(default_dir).mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Detection Results (CSV)",
            str(Path(default_dir) / "bugsentinel_results.csv"),
            "CSV Files (*.csv)",
        )
        if not path:
            return
        self._detection.export_results_csv(self._model.all_records(), path)
        self.notify.emit(f"Exported CSV to {Path(path).name}", "success")

    def _export_json(self) -> None:
        default_dir = self._settings.settings.default_export_dir
        Path(default_dir).mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Detailed Report (JSON)",
            str(Path(default_dir) / "bugsentinel_report.json"),
            "JSON Files (*.json)",
        )
        if not path:
            return
        self._detection.export_results_json(self._current_bundle, path)
        self.notify.emit(f"Exported JSON report to {Path(path).name}", "success")
