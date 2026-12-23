"""Background scan job manager using a bounded ThreadPoolExecutor."""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Callable


class ScanJobManager:
    """Executes log scans asynchronously and tracks lightweight polling status."""

    def __init__(self, max_workers: int = 2) -> None:
        self._max_workers = max_workers
        self._executor: ThreadPoolExecutor | None = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="bs-scan"
        )
        self._closed = False
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}

    def _get_executor(self) -> ThreadPoolExecutor:
        with self._lock:
            if self._executor is None or self._closed:
                self._executor = ThreadPoolExecutor(
                    max_workers=self._max_workers, thread_name_prefix="bs-scan"
                )
                self._closed = False
            return self._executor

    def submit(
        self,
        filename: str,
        task_fn: Callable[[Callable[[int, str], None]], dict[str, Any]],
    ) -> dict[str, Any]:
        job_id = uuid.uuid4().hex[:12]
        job: dict[str, Any] = {
            "job_id": job_id,
            "filename": filename,
            "status": "queued",
            "progress": 5,
            "message": "Queued for ML analysis...",
            "scan_id": None,
            "summary": None,
            "duration_sec": None,
            "error": None,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "completed_at": None,
        }
        with self._lock:
            self._jobs[job_id] = job
            # Keep only most recent 50 jobs in memory.
            if len(self._jobs) > 50:
                oldest_key = next(iter(self._jobs))
                del self._jobs[oldest_key]

        def _update(progress: int, message: str) -> None:
            with self._lock:
                if job_id in self._jobs:
                    self._jobs[job_id]["progress"] = max(0, min(int(progress), 99))
                    self._jobs[job_id]["message"] = message
                    self._jobs[job_id]["status"] = "running"

        def _runner() -> None:
            _update(15, "Parsing raw log lines...")
            try:
                outcome = task_fn(_update)
                with self._lock:
                    if job_id in self._jobs:
                        self._jobs[job_id].update(
                            {
                                "status": "completed",
                                "progress": 100,
                                "message": "Scan completed successfully.",
                                "scan_id": outcome.get("scan_id"),
                                "summary": outcome.get("summary"),
                                "duration_sec": outcome.get("duration_sec"),
                                "completed_at": datetime.now(timezone.utc).isoformat(),
                            }
                        )
            except Exception as exc:  # noqa: BLE001
                with self._lock:
                    if job_id in self._jobs:
                        self._jobs[job_id].update(
                            {
                                "status": "failed",
                                "progress": 100,
                                "message": "Scan failed.",
                                "error": str(exc),
                                "completed_at": datetime.now(timezone.utc).isoformat(),
                            }
                        )

        self._get_executor().submit(_runner)
        return dict(job)

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job is not None else None

    def shutdown(self) -> None:
        with self._lock:
            executor = self._executor
            self._executor = None
            self._closed = True
        if executor is not None:
            executor.shutdown(wait=False)
