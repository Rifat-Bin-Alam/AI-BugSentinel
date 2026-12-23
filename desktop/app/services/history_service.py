"""SQLite-backed local scan history persistence (zero external uploads)."""

from __future__ import annotations

import contextlib
import json
import sqlite3
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from desktop.app.paths import get_app_data_dir

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS scans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scanned_at TEXT NOT NULL,
    source_name TEXT NOT NULL,
    file_paths_json TEXT NOT NULL,
    duration_sec REAL NOT NULL,
    session_count INTEGER NOT NULL,
    normal_count INTEGER NOT NULL,
    suspicious_count INTEGER NOT NULL,
    anomaly_count INTEGER NOT NULL,
    detection_rate REAL NOT NULL,
    model_name TEXT NOT NULL,
    model_version TEXT NOT NULL,
    operating_point TEXT NOT NULL,
    status TEXT NOT NULL,
    is_synthetic INTEGER NOT NULL DEFAULT 0,
    results_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_scans_scanned_at ON scans(scanned_at DESC);
"""


class HistoryService:
    """Stores and retrieves local scan history and detailed detection bundles."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or (get_app_data_dir() / "history.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)

    def record_scan(
        self,
        source_name: str,
        file_paths: list[str],
        duration_sec: float,
        result_bundle: dict[str, Any],
        status: str = "Completed",
        is_synthetic: bool = False,
        scanned_at: str | None = None,
    ) -> int:
        """Persist a completed (or cancelled/partial) scan and return its row ID."""
        summary = result_bundle.get("summary", {})
        meta = result_bundle.get("metadata", {})
        op = result_bundle.get("operating_point", {})

        session_count = int(summary.get("total_sessions", 0))
        normal_count = int(summary.get("normal_count", 0))
        suspicious_count = int(summary.get("suspicious_count", 0))
        anomaly_count = int(summary.get("anomaly_count", 0))
        det_rate = float(anomaly_count / session_count) if session_count > 0 else 0.0

        ts = scanned_at or datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO scans (
                    scanned_at, source_name, file_paths_json, duration_sec,
                    session_count, normal_count, suspicious_count, anomaly_count,
                    detection_rate, model_name, model_version, operating_point,
                    status, is_synthetic, results_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ts,
                    source_name,
                    json.dumps(file_paths),
                    float(duration_sec),
                    session_count,
                    normal_count,
                    suspicious_count,
                    anomaly_count,
                    round(det_rate, 6),
                    str(meta.get("run_name", meta.get("model_name", "unknown"))),
                    str(meta.get("model_version", "unknown")),
                    str(op.get("name", "balanced_f1")),
                    status,
                    int(bool(is_synthetic)),
                    json.dumps(result_bundle, default=str),
                ),
            )
            return int(cur.lastrowid)

    def list_scans(self, include_synthetic: bool = True, limit: int = 200) -> list[dict[str, Any]]:
        """Return scan history summaries ordered newest first (omitting full payload JSON)."""
        query = (
            "SELECT id, scanned_at, source_name, file_paths_json, duration_sec, "
            "session_count, normal_count, suspicious_count, anomaly_count, "
            "detection_rate, model_name, model_version, operating_point, status, is_synthetic "
            "FROM scans "
        )
        params: list[Any] = []
        if not include_synthetic:
            query += "WHERE is_synthetic = 0 "
        query += "ORDER BY scanned_at DESC, id DESC LIMIT ?"
        params.append(int(limit))

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()

        items: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["is_synthetic"] = bool(item["is_synthetic"])
            item["file_paths"] = json.loads(item.pop("file_paths_json"))
            items.append(item)
        return items

    def get_scan(self, scan_id: int) -> dict[str, Any] | None:
        """Load full scan record including stored predictions JSON."""
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM scans WHERE id = ?", (int(scan_id),)).fetchone()
        if row is None:
            return None
        item = dict(row)
        item["is_synthetic"] = bool(item["is_synthetic"])
        item["file_paths"] = json.loads(item.pop("file_paths_json"))
        item["result_bundle"] = json.loads(item.pop("results_json"))
        return item

    def get_aggregate_stats(self, include_synthetic: bool = False) -> dict[str, Any]:
        """Compute cumulative Dashboard KPIs and severity counts from real stored scans."""
        where_clause = "" if include_synthetic else "WHERE is_synthetic = 0"
        with self._connect() as conn:
            agg = conn.execute(
                f"""
                SELECT
                    COUNT(*) AS total_scans,
                    COALESCE(SUM(session_count), 0) AS total_sessions,
                    COALESCE(SUM(normal_count), 0) AS total_normal,
                    COALESCE(SUM(suspicious_count), 0) AS total_suspicious,
                    COALESCE(SUM(anomaly_count), 0) AS total_anomalies
                FROM scans {where_clause}
                """
            ).fetchone()

            recent_rows = conn.execute(
                f"SELECT results_json FROM scans {where_clause} ORDER BY scanned_at DESC, id DESC LIMIT 20"
            ).fetchall()

        severity_counts = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
        for row in recent_rows:
            bundle = json.loads(row["results_json"])
            for pred in bundle.get("predictions", []):
                sev = pred.get("severity_estimate", "Low")
                severity_counts[sev] = severity_counts.get(sev, 0) + 1

        total_sessions = int(agg["total_sessions"])
        total_anomalies = int(agg["total_anomalies"])
        return {
            "total_scans": int(agg["total_scans"]),
            "total_sessions": total_sessions,
            "total_normal": int(agg["total_normal"]),
            "total_suspicious": int(agg["total_suspicious"]),
            "total_anomalies": total_anomalies,
            "detection_rate": (total_anomalies / total_sessions) if total_sessions > 0 else 0.0,
            "severity_counts": severity_counts,
        }

    def get_recent_anomalies(
        self, limit: int = 12, include_synthetic: bool = False
    ) -> list[dict[str, Any]]:
        """Return recent flagged Anomaly/Suspicious entries across stored scans."""
        where_clause = "" if include_synthetic else "WHERE is_synthetic = 0"
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT id, scanned_at, source_name, results_json FROM scans {where_clause} "
                "ORDER BY scanned_at DESC, id DESC LIMIT 10"
            ).fetchall()

        alerts: list[dict[str, Any]] = []
        for row in rows:
            bundle = json.loads(row["results_json"])
            for pred in bundle.get("predictions", []):
                if pred.get("predicted_label") in ("Anomaly", "Suspicious"):
                    alerts.append(
                        {
                            "scan_id": int(row["id"]),
                            "scanned_at": row["scanned_at"],
                            "source_name": row["source_name"],
                            **pred,
                        }
                    )
                    if len(alerts) >= limit:
                        return alerts
        return alerts

    def delete_scan(self, scan_id: int) -> bool:
        """Delete a single scan record by ID."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM scans WHERE id = ?", (int(scan_id),))
            return cur.rowcount > 0

    def clear_history(self) -> int:
        """Delete all scan history rows and vacuum the database."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM scans")
            deleted = cur.rowcount
        with self._connect() as conn:
            conn.execute("VACUUM")
        return int(deleted)

    def get_db_size_bytes(self) -> int:
        return self.db_path.stat().st_size if self.db_path.exists() else 0
