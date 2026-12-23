"""Non-blocking background log scanning worker with pause, resume, and cancel."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QThread, Signal

from desktop.app.services.detection_service import DetectionService


class ScanWorker(QThread):
    """Runs batch log file scanning off the Qt main thread."""

    progress_changed = Signal(int, str)
    file_completed = Signal(dict)
    scan_finished = Signal(dict)
    scan_failed = Signal(str)
    scan_cancelled = Signal()

    def __init__(
        self,
        detection_service: DetectionService,
        file_paths: list[Path],
        operating_point: str = "balanced_f1",
        max_lines_per_file: int = 0,
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self._service = detection_service
        self._file_paths = file_paths
        self._operating_point = operating_point
        self._max_lines = max_lines_per_file if max_lines_per_file > 0 else None

        self._cancel_event = threading.Event()
        self._pause_event = threading.Event()
        self._pause_event.set()  # set == running, cleared == paused

    def pause(self) -> None:
        self._pause_event.clear()

    def resume(self) -> None:
        self._pause_event.set()

    def cancel(self) -> None:
        self._cancel_event.set()
        self._pause_event.set()

    def run(self) -> None:  # noqa: D401
        if not self._file_paths:
            self.scan_failed.emit("No supported log files selected for scanning.")
            return
        if not self._service.is_loaded():
            self.scan_failed.emit("ML model is not loaded. Check Settings to load a model.")
            return

        total_files = len(self._file_paths)
        all_predictions: list[dict[str, Any]] = []
        file_errors: list[dict[str, str]] = []
        total_lines = 0
        total_normal = 0
        total_suspicious = 0
        total_anomaly = 0
        active_meta: dict[str, Any] = self._service.get_metadata()
        active_op: dict[str, Any] = {"name": self._operating_point}
        t_start = time.perf_counter()

        try:
            for idx, path in enumerate(self._file_paths, start=1):
                while not self._pause_event.is_set():
                    if self._cancel_event.is_set():
                        self.scan_cancelled.emit()
                        return
                    self.msleep(80)

                if self._cancel_event.is_set():
                    self.scan_cancelled.emit()
                    return

                pct = int(((idx - 1) / total_files) * 100)
                self.progress_changed.emit(pct, f"Scanning ({idx}/{total_files}): {path.name}")

                try:
                    res = self._service.scan_file(
                        log_path=path,
                        operating_point=self._operating_point,
                        max_lines=self._max_lines,
                    )
                    summary = res.get("summary", {})
                    parse_stats = res.get("parse_stats", {})
                    total_lines += int(parse_stats.get("total_lines", 0))
                    total_normal += int(summary.get("normal_count", 0))
                    total_suspicious += int(summary.get("suspicious_count", 0))
                    total_anomaly += int(summary.get("anomaly_count", 0))
                    active_meta = res.get("metadata", active_meta)
                    active_op = res.get("operating_point", active_op)
                    all_predictions.extend(res.get("predictions", []))
                    self.file_completed.emit(
                        {
                            "path": str(path),
                            "name": path.name,
                            "status": "Completed",
                            "sessions": int(summary.get("total_sessions", 0)),
                            "anomalies": int(summary.get("anomaly_count", 0)),
                            "duration_sec": res.get("duration_sec", 0.0),
                        }
                    )
                except Exception as exc:  # noqa: BLE001
                    file_errors.append({"file": path.name, "error": str(exc)})
                    self.file_completed.emit(
                        {
                            "path": str(path),
                            "name": path.name,
                            "status": f"Error: {exc}",
                            "sessions": 0,
                            "anomalies": 0,
                            "duration_sec": 0.0,
                        }
                    )

                pct_done = int((idx / total_files) * 100)
                self.progress_changed.emit(pct_done, f"Processed {idx}/{total_files} file(s)")

            duration_sec = round(time.perf_counter() - t_start, 4)
            source_name = (
                self._file_paths[0].name
                if total_files == 1
                else f"Batch Scan ({total_files} files)"
            )
            bundle = {
                "source_name": source_name,
                "file_paths": [str(p) for p in self._file_paths],
                "duration_sec": duration_sec,
                "is_synthetic": False,
                "status": "Completed" if not file_errors else "Completed with warnings",
                "metadata": active_meta,
                "operating_point": active_op,
                "parse_stats": {"total_lines": total_lines},
                "file_errors": file_errors,
                "summary": {
                    "total_sessions": len(all_predictions),
                    "normal_count": total_normal,
                    "suspicious_count": total_suspicious,
                    "anomaly_count": total_anomaly,
                },
                "predictions": all_predictions,
            }
            self.scan_finished.emit(bundle)
        except Exception as exc:  # noqa: BLE001
            self.scan_failed.emit(f"Unexpected scan error: {exc}")
