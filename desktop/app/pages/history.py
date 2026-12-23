"""Detection History page backed by local SQLite storage."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from desktop.app.services.detection_service import DetectionService
from desktop.app.services.history_service import HistoryService
from desktop.app.services.settings_service import SettingsService
from desktop.app.widgets.glass_card import GlassCard


class HistoryPage(QWidget):
    """Browse, reopen, export, delete, and clear locally persisted scan history."""

    open_scan_requested = Signal(int)
    history_changed = Signal()
    notify = Signal(str, str)

    def __init__(
        self,
        history_service: HistoryService,
        detection_service: DetectionService,
        settings_service: SettingsService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._history = history_service
        self._detection = detection_service
        self._settings = settings_service

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 20)
        root.setSpacing(12)

        hdr = QHBoxLayout()
        ht = QVBoxLayout()
        title = QLabel("Detection History")
        title.setObjectName("PageTitle")
        sub = QLabel("All scans stay locally on disk in SQLite — no logs are uploaded externally.")
        sub.setObjectName("MutedText")
        ht.addWidget(title)
        ht.addWidget(sub)
        hdr.addLayout(ht, 1)

        self._chk_synth = QCheckBox("Include synthetic simulations")
        self._chk_synth.setChecked(True)
        self._chk_synth.toggled.connect(self.refresh)
        hdr.addWidget(self._chk_synth)
        root.addLayout(hdr)

        card = GlassCard(padding=(14, 12, 14, 12))
        self._table = QTableWidget(0, 8)
        self._table.setHorizontalHeaderLabels(
            ["Date (UTC)", "Source", "Type", "Duration", "Sessions", "Anomalies", "Model Version", "Status"]
        )
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._table.verticalHeader().setVisible(False)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setAlternatingRowColors(True)
        self._table.cellDoubleClicked.connect(lambda _r, _c: self._open_selected())
        self._table.itemSelectionChanged.connect(self._update_buttons)
        card.body_layout.addWidget(self._table)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self._db_info = QLabel("0 scans stored")
        self._db_info.setObjectName("MutedText")
        btn_row.addWidget(self._db_info, 1)

        self._btn_open = QPushButton("Open Details")
        self._btn_open.setObjectName("PrimaryButton")
        self._btn_open.clicked.connect(self._open_selected)

        self._btn_csv = QPushButton("Export CSV")
        self._btn_csv.clicked.connect(self._export_csv)

        self._btn_json = QPushButton("Export JSON")
        self._btn_json.clicked.connect(self._export_json)

        self._btn_delete = QPushButton("Delete Selected")
        self._btn_delete.clicked.connect(self._delete_selected)

        self._btn_clear = QPushButton("Clear All History")
        self._btn_clear.setObjectName("DangerButton")
        self._btn_clear.clicked.connect(self._clear_all)

        for b in (self._btn_open, self._btn_csv, self._btn_json, self._btn_delete, self._btn_clear):
            btn_row.addWidget(b)
        card.body_layout.addLayout(btn_row)
        root.addWidget(card, 1)

        self.refresh()

    def _selected_scan_id(self) -> int | None:
        row = self._table.currentRow()
        if row < 0:
            return None
        item = self._table.item(row, 0)
        return int(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _update_buttons(self) -> None:
        has_sel = self._selected_scan_id() is not None
        self._btn_open.setEnabled(has_sel)
        self._btn_csv.setEnabled(has_sel)
        self._btn_json.setEnabled(has_sel)
        self._btn_delete.setEnabled(has_sel)
        self._btn_clear.setEnabled(self._table.rowCount() > 0)

    def refresh(self) -> None:
        scans = self._history.list_scans(include_synthetic=self._chk_synth.isChecked(), limit=250)
        self._table.setRowCount(len(scans))
        for r, s in enumerate(scans):
            dt_str = str(s["scanned_at"])[:19].replace("T", " ")
            dt_item = QTableWidgetItem(dt_str)
            dt_item.setData(Qt.ItemDataRole.UserRole, int(s["id"]))
            self._table.setItem(r, 0, dt_item)
            self._table.setItem(r, 1, QTableWidgetItem(str(s["source_name"])))
            self._table.setItem(r, 2, QTableWidgetItem("Synthetic" if s["is_synthetic"] else "Real Log"))
            self._table.setItem(r, 3, QTableWidgetItem(f"{s['duration_sec']:.2f}s"))
            self._table.setItem(r, 4, QTableWidgetItem(f"{s['session_count']:,}"))
            self._table.setItem(r, 5, QTableWidgetItem(f"{s['anomaly_count']:,}"))
            self._table.setItem(r, 6, QTableWidgetItem(str(s["model_version"])))
            self._table.setItem(r, 7, QTableWidgetItem(str(s["status"])))

        kb = self._history.get_db_size_bytes() / 1024.0
        self._db_info.setText(f"{len(scans)} scan(s) shown  ·  local DB size: {kb:.1f} KiB")
        self._update_buttons()

    def _open_selected(self) -> None:
        sid = self._selected_scan_id()
        if sid is not None:
            self.open_scan_requested.emit(sid)

    def _export_csv(self) -> None:
        sid = self._selected_scan_id()
        if sid is None:
            return
        record = self._history.get_scan(sid)
        if not record:
            return
        default_dir = self._settings.settings.default_export_dir
        Path(default_dir).mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Scan Results (CSV)",
            str(Path(default_dir) / f"scan_{sid}_results.csv"),
            "CSV Files (*.csv)",
        )
        if path:
            preds = record["result_bundle"].get("predictions", [])
            self._detection.export_results_csv(preds, path)
            self.notify.emit(f"Exported CSV for scan #{sid}.", "success")

    def _export_json(self) -> None:
        sid = self._selected_scan_id()
        if sid is None:
            return
        record = self._history.get_scan(sid)
        if not record:
            return
        default_dir = self._settings.settings.default_export_dir
        Path(default_dir).mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Scan Report (JSON)",
            str(Path(default_dir) / f"scan_{sid}_report.json"),
            "JSON Files (*.json)",
        )
        if path:
            self._detection.export_results_json(record["result_bundle"], path)
            self.notify.emit(f"Exported JSON report for scan #{sid}.", "success")

    def _delete_selected(self) -> None:
        sid = self._selected_scan_id()
        if sid is None:
            return
        reply = QMessageBox.question(
            self,
            "Delete Scan Record",
            f"Delete scan #{sid} from local history? This cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._history.delete_scan(sid)
            self.refresh()
            self.history_changed.emit()
            self.notify.emit(f"Deleted scan #{sid}.", "info")

    def _clear_all(self) -> None:
        reply = QMessageBox.question(
            self,
            "Clear All History",
            "Delete ALL saved scan records from the local SQLite database? This cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            count = self._history.clear_history()
            self.refresh()
            self.history_changed.emit()
            self.notify.emit(f"Cleared {count} record(s) from local history.", "info")
