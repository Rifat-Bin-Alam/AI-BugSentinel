"""Scan Logs page with drag-and-drop batch queue, pause/cancel, and live worker progress."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from desktop.app.services.detection_service import DetectionService
from desktop.app.services.settings_service import SettingsService
from desktop.app.widgets.drop_zone import LogDropZone
from desktop.app.widgets.glass_card import GlassCard, StatusBadge
from desktop.app.workers.scan_worker import ScanWorker


def _fmt_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KiB"
    return f"{num_bytes / (1024 * 1024):.2f} MiB"


class ScanLogsPage(QWidget):
    """Interactive log scanning workflow powered by background ScanWorker."""

    scan_completed = Signal(dict, bool)  # (result_bundle, save_to_history)
    scan_status_changed = Signal(str)
    notify = Signal(str, str)  # (message, kind)
    open_results_requested = Signal()

    def __init__(
        self,
        detection_service: DetectionService,
        settings_service: SettingsService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._detection = detection_service
        self._settings = settings_service
        self._queued_paths: list[Path] = []
        self._worker: ScanWorker | None = None
        self._paused = False
        self._total_sessions = 0
        self._total_anomalies = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 20)
        root.setSpacing(14)

        # Header
        hdr = QHBoxLayout()
        hdr_text = QVBoxLayout()
        title = QLabel("Scan Log Files")
        title.setObjectName("PageTitle")
        sub = QLabel(
            "Drag and drop raw HDFS or generic application logs. Scanning runs in a background thread."
        )
        sub.setObjectName("MutedText")
        hdr_text.addWidget(title)
        hdr_text.addWidget(sub)
        hdr.addLayout(hdr_text, 1)
        self._status_badge = StatusBadge("Idle", "info")
        hdr.addWidget(self._status_badge)
        root.addLayout(hdr)

        # Drop zone
        self._drop_zone = LogDropZone()
        self._drop_zone.paths_selected.connect(self.add_paths)
        root.addWidget(self._drop_zone)

        # Configuration bar
        cfg_card = GlassCard(padding=(14, 10, 14, 10))
        cfg_row = QHBoxLayout()
        cfg_row.setSpacing(14)

        cfg_row.addWidget(QLabel("Operating Point:"))
        self._op_combo = QComboBox()
        self._op_combo.setMinimumWidth(160)
        cfg_row.addWidget(self._op_combo)

        cfg_row.addWidget(QLabel("Max Lines / File (0 = all):"))
        self._max_lines_spin = QSpinBox()
        self._max_lines_spin.setRange(0, 5_000_000)
        self._max_lines_spin.setSingleStep(5000)
        self._max_lines_spin.setValue(self._settings.settings.max_lines_per_file)
        cfg_row.addWidget(self._max_lines_spin)

        self._chk_history = QCheckBox("Save scan to local history")
        self._chk_history.setChecked(self._settings.settings.auto_save_history)
        cfg_row.addWidget(self._chk_history)

        cfg_row.addStretch(1)
        self._btn_clear = QPushButton("Clear Queue")
        self._btn_clear.clicked.connect(self.clear_queue)
        cfg_row.addWidget(self._btn_clear)
        cfg_card.body_layout.addLayout(cfg_row)
        root.addWidget(cfg_card)

        # File preview table
        queue_card = GlassCard(padding=(14, 12, 14, 12))
        qh = QHBoxLayout()
        qt = QLabel("Queued Files & Preview")
        qt.setObjectName("SectionTitle")
        self._queue_count_lbl = QLabel("0 files queued")
        self._queue_count_lbl.setObjectName("MutedText")
        qh.addWidget(qt, 1)
        qh.addWidget(self._queue_count_lbl)
        queue_card.body_layout.addLayout(qh)

        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(["File", "Size", "First Line Preview", "Sessions", "Status"])
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self._table.verticalHeader().setVisible(False)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setAlternatingRowColors(True)
        queue_card.body_layout.addWidget(self._table)
        root.addWidget(queue_card, 1)

        # Progress & controls card
        ctrl_card = GlassCard(padding=(14, 12, 14, 12))
        prog_row = QHBoxLayout()
        self._progress_bar = QProgressBar()
        self._progress_bar.setValue(0)
        self._progress_lbl = QLabel("Select or drop log files to begin.")
        self._progress_lbl.setObjectName("MutedText")
        prog_row.addWidget(self._progress_lbl, 1)
        prog_row.addWidget(self._progress_bar, 1)
        ctrl_card.body_layout.addLayout(prog_row)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self._live_stats = QLabel("Processed: 0 sessions  |  Anomalies: 0")
        self._live_stats.setObjectName("MutedText")
        btn_row.addWidget(self._live_stats, 1)

        self._btn_open_results = QPushButton("Open Results →")
        self._btn_open_results.setEnabled(False)
        self._btn_open_results.clicked.connect(self.open_results_requested.emit)

        self._btn_pause = QPushButton("Pause")
        self._btn_pause.setEnabled(False)
        self._btn_pause.clicked.connect(self._toggle_pause)

        self._btn_cancel = QPushButton("Cancel")
        self._btn_cancel.setObjectName("DangerButton")
        self._btn_cancel.setEnabled(False)
        self._btn_cancel.clicked.connect(self._cancel_scan)

        self._btn_start = QPushButton("Start Scan")
        self._btn_start.setObjectName("PrimaryButton")
        self._btn_start.setEnabled(False)
        self._btn_start.clicked.connect(self.start_scan)

        btn_row.addWidget(self._btn_open_results)
        btn_row.addWidget(self._btn_pause)
        btn_row.addWidget(self._btn_cancel)
        btn_row.addWidget(self._btn_start)
        ctrl_card.body_layout.addLayout(btn_row)
        root.addWidget(ctrl_card)

        self.refresh_operating_points()

    def refresh_operating_points(self) -> None:
        current = self._op_combo.currentText() or self._settings.settings.default_operating_point
        self._op_combo.clear()
        pts = list(self._detection.get_operating_points().keys()) or ["balanced_f1"]
        self._op_combo.addItems(pts)
        idx = self._op_combo.findText(current)
        if idx >= 0:
            self._op_combo.setCurrentIndex(idx)

    def add_paths(self, raw_paths: list[str]) -> None:
        files = self._detection.collect_supported_files(raw_paths)
        if not files:
            self.notify.emit("No supported log files (.log, .txt) found in selection.", "warning")
            return
        added = 0
        existing = set(self._queued_paths)
        for path in files:
            if path not in existing:
                self._queued_paths.append(path)
                existing.add(path)
                info = self._detection.preview_file(path)
                row = self._table.rowCount()
                self._table.insertRow(row)
                self._table.setItem(row, 0, QTableWidgetItem(info["name"]))
                self._table.setItem(row, 1, QTableWidgetItem(_fmt_size(info["size_bytes"])))
                self._table.setItem(row, 2, QTableWidgetItem(info["preview"]))
                self._table.setItem(row, 3, QTableWidgetItem("—"))
                self._table.setItem(row, 4, QTableWidgetItem("Queued" if info["valid"] else "Empty"))
                added += 1

        self._queue_count_lbl.setText(f"{len(self._queued_paths)} file(s) queued")
        self._btn_start.setEnabled(bool(self._queued_paths) and self._worker is None)
        if added:
            self.notify.emit(f"Added {added} log file(s) to scan queue.", "info")

    def clear_queue(self) -> None:
        if self._worker is not None:
            return
        self._queued_paths.clear()
        self._table.setRowCount(0)
        self._queue_count_lbl.setText("0 files queued")
        self._btn_start.setEnabled(False)
        self._progress_bar.setValue(0)
        self._progress_lbl.setText("Select or drop log files to begin.")

    def start_scan(self) -> None:
        if not self._queued_paths:
            self.notify.emit("Add at least one log file before scanning.", "warning")
            return
        if not self._detection.is_loaded():
            self.notify.emit("No ML model loaded. Check Settings.", "error")
            return

        self._total_sessions = 0
        self._total_anomalies = 0
        self._paused = False
        self._live_stats.setText("Processed: 0 sessions  |  Anomalies: 0")
        self._progress_bar.setValue(0)
        self._btn_open_results.setEnabled(False)
        self._btn_start.setEnabled(False)
        self._btn_clear.setEnabled(False)
        self._btn_pause.setEnabled(True)
        self._btn_pause.setText("Pause")
        self._btn_cancel.setEnabled(True)
        self._status_badge.set_badge("Scanning", "info")
        self.scan_status_changed.emit("Scanning")

        self._worker = ScanWorker(
            detection_service=self._detection,
            file_paths=list(self._queued_paths),
            operating_point=self._op_combo.currentText() or "balanced_f1",
            max_lines_per_file=int(self._max_lines_spin.value()),
            parent=self,
        )
        self._worker.progress_changed.connect(self._on_progress)
        self._worker.file_completed.connect(self._on_file_completed)
        self._worker.scan_finished.connect(self._on_scan_finished)
        self._worker.scan_failed.connect(self._on_scan_failed)
        self._worker.scan_cancelled.connect(self._on_scan_cancelled)
        self._worker.start()

    def _toggle_pause(self) -> None:
        if self._worker is None:
            return
        if self._paused:
            self._worker.resume()
            self._paused = False
            self._btn_pause.setText("Pause")
            self._status_badge.set_badge("Scanning", "info")
            self.scan_status_changed.emit("Scanning")
        else:
            self._worker.pause()
            self._paused = True
            self._btn_pause.setText("Resume")
            self._status_badge.set_badge("Paused", "suspicious")
            self.scan_status_changed.emit("Paused")

    def _cancel_scan(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            self._progress_lbl.setText("Cancelling scan...")

    def _on_progress(self, pct: int, message: str) -> None:
        self._progress_bar.setValue(pct)
        self._progress_lbl.setText(message)

    def _on_file_completed(self, info: dict[str, Any]) -> None:
        self._total_sessions += int(info.get("sessions", 0))
        self._total_anomalies += int(info.get("anomalies", 0))
        self._live_stats.setText(
            f"Processed: {self._total_sessions:,} sessions  |  Anomalies: {self._total_anomalies:,}"
        )
        for row in range(self._table.rowCount()):
            if self._table.item(row, 0).text() == info["name"]:
                self._table.setItem(row, 3, QTableWidgetItem(f"{info['sessions']:,}"))
                self._table.setItem(row, 4, QTableWidgetItem(str(info["status"])))
                break

    def _cleanup_worker(self) -> None:
        if self._worker is not None:
            self._worker.wait(2000)
            self._worker.deleteLater()
            self._worker = None
        self._btn_start.setEnabled(bool(self._queued_paths))
        self._btn_clear.setEnabled(True)
        self._btn_pause.setEnabled(False)
        self._btn_pause.setText("Pause")
        self._btn_cancel.setEnabled(False)

    def _on_scan_finished(self, bundle: dict[str, Any]) -> None:
        self._cleanup_worker()
        self._progress_bar.setValue(100)
        summary = bundle.get("summary", {})
        self._progress_lbl.setText(
            f"Completed in {bundle['duration_sec']:.2f}s — "
            f"{summary.get('total_sessions', 0):,} sessions, "
            f"{summary.get('anomaly_count', 0):,} anomalies."
        )
        self._status_badge.set_badge("Completed", "completed")
        self._btn_open_results.setEnabled(True)
        self.scan_status_changed.emit("Idle")

        err_count = len(bundle.get("file_errors", []))
        if err_count:
            self.notify.emit(
                f"Scan completed with {err_count} file warning(s). Check table status.", "warning"
            )
        else:
            self.notify.emit(
                f"Scan complete: {summary.get('anomaly_count', 0):,} anomalies found.", "success"
            )
        self.scan_completed.emit(bundle, bool(self._chk_history.isChecked()))

    def _on_scan_failed(self, error_msg: str) -> None:
        self._cleanup_worker()
        self._status_badge.set_badge("Error", "error")
        self._progress_lbl.setText(error_msg)
        self.scan_status_changed.emit("Idle")
        self.notify.emit(error_msg, "error")

    def _on_scan_cancelled(self) -> None:
        self._cleanup_worker()
        self._status_badge.set_badge("Cancelled", "suspicious")
        self._progress_lbl.setText("Scan cancelled by user.")
        self.scan_status_changed.emit("Idle")
        self.notify.emit("Scan cancelled.", "warning")
