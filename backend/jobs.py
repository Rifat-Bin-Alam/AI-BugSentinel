"""Background scan job manager using a bounded ThreadPoolExecutor with cancellation support."""

from __future__ import annotations

import re
import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Callable


def _sanitize_job_error(exc: Exception) -> str:
    msg = str(exc) or exc.__class__.__name__
    msg = re.sub(r"[A-Za-z]:\\[^\s'\"]+", "[local-path]", msg)
    msg = re.sub(r"/(?:home|Users|var|tmp|opt|app)/[^\s'\"]+", "[local-path]", msg)
    return msg[:300]


class ScanJobManager:
    """Executes log scans asynchronously and tracks polling status and cancellation."""

    def __init__(self, max_workers: int = 2) -> None:
        self._max_workers = max_workers
        self._executor: ThreadPoolExecutor | None = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="bs-scan"
        )
        self._closed = False
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._controls: dict[str, tuple[Future[None], threading.Event]] = {}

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
        task_fn: Callable[[Callable[[int, str], None], threading.Event], dict[str, Any]],
    ) -> dict[str, Any]:
        job_id = uuid.uuid4().hex[:12]
        cancel_event = threading.Event()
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
            if len(self._jobs) > 50:
                oldest_key = next(iter(self._jobs))
                self._jobs.pop(oldest_key, None)
                self._controls.pop(oldest_key, None)

        def _update(progress: int, message: str) -> None:
            with self._lock:
                cur = self._jobs.get(job_id)
                if cur is None or cur["status"] in ("cancelled", "failed", "completed"):
                    return
                cur["progress"] = max(0, min(int(progress), 99))
                cur["message"] = message
                if cur["status"] != "cancelling":
                    cur["status"] = "running"

        def _mark_cancelled() -> None:
            with self._lock:
                cur = self._jobs.get(job_id)
                if cur is not None:
                    cur.update(
                        {
                            "status": "cancelled",
                            "progress": 100,
                            "message": "Scan cancelled by user. No results were saved.",
                            "scan_id": None,
                            "summary": None,
                            "error": None,
                            "completed_at": datetime.now(timezone.utc).isoformat(),
                        }
                    )

        def _runner() -> None:
            if cancel_event.is_set():
                _mark_cancelled()
                return
            _update(15, "Parsing raw log lines...")
            try:
                outcome = task_fn(_update, cancel_event)
                if cancel_event.is_set() or outcome.get("cancelled"):
                    _mark_cancelled()
                    return
                with self._lock:
                    cur = self._jobs.get(job_id)
                    if cur is not None:
                        cur.update(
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
                if cancel_event.is_set():
                    _mark_cancelled()
                    return
                with self._lock:
                    cur = self._jobs.get(job_id)
                    if cur is not None:
                        cur.update(
                            {
                                "status": "failed",
                                "progress": 100,
                                "message": "Scan failed.",
                                "error": _sanitize_job_error(exc),
                                "completed_at": datetime.now(timezone.utc).isoformat(),
                            }
                        )

        future = self._get_executor().submit(_runner)
        with self._lock:
            self._controls[job_id] = (future, cancel_event)
        return dict(job)

    def cancel(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            if job["status"] in ("completed", "failed", "cancelled"):
                return dict(job)
            ctrl = self._controls.get(job_id)
            if ctrl is not None:
                future, cancel_event = ctrl
                cancel_event.set()
                cancelled_early = future.cancel()
            else:
                cancelled_early = True

            if cancelled_early:
                job.update(
                    {
                        "status": "cancelled",
                        "progress": 100,
                        "message": "Scan cancelled by user. No results were saved.",
                        "completed_at": datetime.now(timezone.utc).isoformat(),
                    }
                )
            else:
                job.update(
                    {
                        "status": "cancelling",
                        "message": "Cancellation requested — finishing active step without saving...",
                    }
                )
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
