"""SQLite-backed scan history, settings persistence, and server-side pagination/filtering."""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS web_scans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    source_name TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    duration_sec REAL NOT NULL,
    total_lines INTEGER NOT NULL DEFAULT 0,
    session_count INTEGER NOT NULL,
    normal_count INTEGER NOT NULL,
    suspicious_count INTEGER NOT NULL,
    anomaly_count INTEGER NOT NULL,
    detection_rate REAL NOT NULL,
    model_name TEXT NOT NULL,
    model_version TEXT NOT NULL,
    operating_point TEXT NOT NULL,
    anomaly_threshold REAL,
    suspicious_threshold REAL,
    status TEXT NOT NULL,
    is_synthetic INTEGER NOT NULL DEFAULT 0,
    evaluation_metrics_json TEXT,
    results_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_web_scans_created_at ON web_scans(created_at DESC);

CREATE TABLE IF NOT EXISTS web_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

DEFAULT_SETTINGS: dict[str, Any] = {
    "default_operating_point": "balanced_f1",
    "default_page_size": 50,
    "default_max_lines": 0,
    "auto_save_history": True,
    "show_synthetic_in_history": True,
    "reduced_motion": False,
    "external_ai_enabled": False,
    "external_ai_provider": "none",
    "external_ai_endpoint": "",
    "external_ai_model": "",
    "external_ai_api_key": "",
}


def _mask_secret(secret: str) -> str:
    s = (secret or "").strip()
    if not s:
        return ""
    if len(s) >= 6:
        return f"••••{s[-4:]}"
    return "••••"


def default_db_path() -> Path:
    env_path = os.environ.get("BUGSENTINEL_WEB_DB")
    if env_path:
        return Path(env_path)
    return _REPO_ROOT / "backend_data" / "web_history.db"


class WebHistoryStore:
    """Thread-safe local SQLite store for scan summaries, detailed results, and settings."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.executescript(_SCHEMA_SQL)

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=15000;")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def record_scan(
        self,
        source_name: str,
        file_size_bytes: int,
        duration_sec: float,
        result_bundle: dict[str, Any],
        status: str = "Completed",
        is_synthetic: bool = False,
    ) -> int:
        summary = result_bundle.get("summary", {})
        meta = result_bundle.get("metadata", {})
        op = result_bundle.get("operating_point", {})
        parse_stats = result_bundle.get("parse_stats", {})

        sessions = int(summary.get("total_sessions", 0))
        normal = int(summary.get("normal_count", 0))
        suspicious = int(summary.get("suspicious_count", 0))
        anomaly = int(summary.get("anomaly_count", 0))
        det_rate = float(anomaly / sessions) if sessions > 0 else 0.0

        eval_json = (
            json.dumps(result_bundle["evaluation_metrics"])
            if result_bundle.get("evaluation_metrics") is not None
            else None
        )
        created_at = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO web_scans (
                    created_at, source_name, file_size_bytes, duration_sec, total_lines,
                    session_count, normal_count, suspicious_count, anomaly_count,
                    detection_rate, model_name, model_version, operating_point,
                    anomaly_threshold, suspicious_threshold, status, is_synthetic,
                    evaluation_metrics_json, results_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    created_at,
                    source_name,
                    int(file_size_bytes),
                    round(float(duration_sec), 4),
                    int(parse_stats.get("total_lines", 0)),
                    sessions,
                    normal,
                    suspicious,
                    anomaly,
                    round(det_rate, 6),
                    str(meta.get("run_name", meta.get("model_name", "unknown"))),
                    str(meta.get("model_version", "unknown")),
                    str(op.get("name", "balanced_f1")),
                    op.get("anomaly_threshold"),
                    op.get("suspicious_threshold"),
                    status,
                    int(bool(is_synthetic)),
                    eval_json,
                    json.dumps(result_bundle, default=str),
                ),
            )
            return int(cur.lastrowid)

    def list_scans(
        self, include_synthetic: bool = True, limit: int = 100, search: str = ""
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if not include_synthetic:
            clauses.append("is_synthetic = 0")
        q = search.strip().lower()
        if q:
            clauses.append(
                "(LOWER(source_name) LIKE ? OR LOWER(model_name) LIKE ? OR LOWER(operating_point) LIKE ?)"
            )
            like = f"%{q}%"
            params.extend([like, like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(int(limit))

        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT id, created_at, source_name, file_size_bytes, duration_sec, total_lines,
                       session_count, normal_count, suspicious_count, anomaly_count,
                       detection_rate, model_name, model_version, operating_point,
                       anomaly_threshold, suspicious_threshold, status, is_synthetic,
                       evaluation_metrics_json
                FROM web_scans {where}
                ORDER BY created_at DESC, id DESC LIMIT ?
                """,
                params,
            ).fetchall()

        out: list[dict[str, Any]] = []
        for row in rows:
            d = dict(row)
            d["is_synthetic"] = bool(d["is_synthetic"])
            raw_eval = d.pop("evaluation_metrics_json", None)
            d["evaluation_metrics"] = json.loads(raw_eval) if raw_eval else None
            out.append(d)
        return out

    def get_scan(self, scan_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM web_scans WHERE id = ?", (int(scan_id),)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["is_synthetic"] = bool(d["is_synthetic"])
        raw_eval = d.pop("evaluation_metrics_json", None)
        d["evaluation_metrics"] = json.loads(raw_eval) if raw_eval else None
        d["result_bundle"] = json.loads(d.pop("results_json"))
        return d

    def query_results(
        self,
        scan_id: int,
        page: int = 1,
        page_size: int = 50,
        search: str = "",
        label: str = "All",
        severity: str = "All",
        sort_by: str = "anomaly_score",
        sort_dir: str = "desc",
    ) -> dict[str, Any] | None:
        scan = self.get_scan(scan_id)
        if scan is None:
            return None

        bundle = scan["result_bundle"]
        items: list[dict[str, Any]] = list(bundle.get("predictions", []))
        q = search.strip().lower()

        filtered: list[dict[str, Any]] = []
        for rec in items:
            if label != "All" and rec.get("predicted_label") != label:
                continue
            if severity != "All" and rec.get("severity_estimate") != severity:
                continue
            if q:
                hay = " ".join(
                    [
                        str(rec.get("entity_id", "")),
                        str(rec.get("explanation", "")),
                        str(rec.get("sample_messages", "")),
                    ]
                ).lower()
                if q not in hay:
                    continue
            filtered.append(rec)

        reverse = sort_dir.lower() != "asc"
        if sort_by == "anomaly_score":
            filtered.sort(key=lambda r: float(r.get("anomaly_score", 0.0)), reverse=reverse)
        elif sort_by == "event_count":
            filtered.sort(key=lambda r: int(r.get("event_count", 0)), reverse=reverse)
        elif sort_by == "entity_id":
            filtered.sort(key=lambda r: str(r.get("entity_id", "")), reverse=reverse)
        elif sort_by == "predicted_label":
            filtered.sort(key=lambda r: str(r.get("predicted_label", "")), reverse=reverse)
        elif sort_by == "severity_estimate":
            sev_rank = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1}
            filtered.sort(
                key=lambda r: sev_rank.get(str(r.get("severity_estimate", "")), 0), reverse=reverse
            )
        elif sort_by == "first_timestamp":
            filtered.sort(key=lambda r: str(r.get("first_timestamp") or ""), reverse=reverse)

        total_filtered = len(filtered)
        page_size = max(10, min(int(page_size), 200))
        total_pages = max(1, (total_filtered + page_size - 1) // page_size)
        page = max(1, min(int(page), total_pages))
        start = (page - 1) * page_size
        page_items = filtered[start : start + page_size]

        compact_items = [
            {
                "entity_id": r.get("entity_id"),
                "predicted_label": r.get("predicted_label"),
                "binary_prediction": r.get("binary_prediction"),
                "anomaly_score": r.get("anomaly_score"),
                "confidence_indicator": r.get("confidence_indicator"),
                "severity_estimate": r.get("severity_estimate"),
                "event_count": r.get("event_count"),
                "first_timestamp": r.get("first_timestamp"),
                "last_timestamp": r.get("last_timestamp"),
                "explanation": r.get("explanation"),
                "expected_label": r.get("expected_label"),
                "is_synthetic": bool(r.get("is_synthetic", scan["is_synthetic"])),
            }
            for r in page_items
        ]

        return {
            "scan_id": int(scan["id"]),
            "source_name": scan["source_name"],
            "is_synthetic": scan["is_synthetic"],
            "model_version": scan["model_version"],
            "operating_point": bundle.get("operating_point", {}),
            "summary": bundle.get("summary", {}),
            "total_filtered": total_filtered,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
            "items": compact_items,
        }

    def get_result_by_entity(
        self, scan_id: int, entity_id: str
    ) -> tuple[dict[str, Any], dict[str, Any]] | None:
        scan = self.get_scan(scan_id)
        if scan is None:
            return None
        for rec in scan["result_bundle"].get("predictions", []):
            if str(rec.get("entity_id")) == str(entity_id):
                return scan, rec
        return None

    def get_dashboard_summary(self, include_synthetic: bool = False) -> dict[str, Any]:
        where = "" if include_synthetic else "WHERE is_synthetic = 0"
        with self._connect() as conn:
            agg = conn.execute(
                f"""
                SELECT
                    COUNT(*) AS total_scans,
                    COALESCE(SUM(total_lines), 0) AS total_lines,
                    COALESCE(SUM(session_count), 0) AS total_sessions,
                    COALESCE(SUM(normal_count), 0) AS total_normal,
                    COALESCE(SUM(suspicious_count), 0) AS total_suspicious,
                    COALESCE(SUM(anomaly_count), 0) AS total_anomalies
                FROM web_scans {where}
                """
            ).fetchone()
            recent_rows = conn.execute(
                f"SELECT id, created_at, source_name, results_json FROM web_scans {where} "
                "ORDER BY created_at DESC, id DESC LIMIT 12"
            ).fetchall()

        severity_counts = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
        recent_alerts: list[dict[str, Any]] = []
        for row in recent_rows:
            bundle = json.loads(row["results_json"])
            for pred in bundle.get("predictions", []):
                sev = str(pred.get("severity_estimate", "Low"))
                severity_counts[sev] = severity_counts.get(sev, 0) + 1
                if len(recent_alerts) < 8 and pred.get("predicted_label") in (
                    "Anomaly",
                    "Suspicious",
                ):
                    recent_alerts.append(
                        {
                            "scan_id": int(row["id"]),
                            "source_name": row["source_name"],
                            "created_at": row["created_at"],
                            "entity_id": pred.get("entity_id"),
                            "predicted_label": pred.get("predicted_label"),
                            "anomaly_score": pred.get("anomaly_score"),
                            "severity_estimate": pred.get("severity_estimate"),
                            "event_count": pred.get("event_count"),
                        }
                    )

        total_sessions = int(agg["total_sessions"])
        total_anomalies = int(agg["total_anomalies"])
        recent_scans = self.list_scans(include_synthetic=include_synthetic, limit=10)
        return {
            "total_scans": int(agg["total_scans"]),
            "total_lines": int(agg["total_lines"]),
            "total_sessions": total_sessions,
            "total_normal": int(agg["total_normal"]),
            "total_suspicious": int(agg["total_suspicious"]),
            "total_anomalies": total_anomalies,
            "detection_rate": round(total_anomalies / total_sessions, 6) if total_sessions else 0.0,
            "severity_counts": severity_counts,
            "recent_scans": recent_scans,
            "recent_alerts": recent_alerts,
            "storage_size_bytes": self.db_path.stat().st_size if self.db_path.exists() else 0,
        }

    def get_settings(self) -> dict[str, Any]:
        settings = dict(DEFAULT_SETTINGS)
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value_json FROM web_settings").fetchall()
        for row in rows:
            key = str(row["key"])
            if key in DEFAULT_SETTINGS:
                try:
                    settings[key] = json.loads(row["value_json"])
                except json.JSONDecodeError:
                    continue
        return settings

    def get_public_settings(self) -> dict[str, Any]:
        raw = self.get_settings()
        api_key = str(raw.pop("external_ai_api_key", "") or "")
        with self._connect() as conn:
            count_row = conn.execute("SELECT COUNT(*) AS cnt FROM web_scans").fetchone()
        return {
            **raw,
            "has_api_key": bool(api_key),
            "api_key_masked": _mask_secret(api_key),
            "storage_size_bytes": self.db_path.stat().st_size if self.db_path.exists() else 0,
            "total_stored_scans": int(count_row["cnt"]) if count_row else 0,
            "local_only_privacy": True,
        }

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        clear_key = bool(patch.pop("clear_api_key", False))
        to_write: dict[str, Any] = {}

        for key, value in patch.items():
            if value is None or key not in DEFAULT_SETTINGS:
                continue
            if key == "external_ai_api_key":
                # Only update when non-empty string provided; ignore blank submissions.
                cleaned = str(value).strip()
                if cleaned:
                    to_write[key] = cleaned
                continue
            to_write[key] = value

        if clear_key:
            to_write["external_ai_api_key"] = ""

        if to_write:
            with self._connect() as conn:
                for key, value in to_write.items():
                    conn.execute(
                        """
                        INSERT INTO web_settings (key, value_json, updated_at)
                        VALUES (?, ?, ?)
                        ON CONFLICT(key) DO UPDATE SET
                            value_json = excluded.value_json,
                            updated_at = excluded.updated_at
                        """,
                        (key, json.dumps(value), now),
                    )
        return self.get_public_settings()

    def reset_settings(self) -> dict[str, Any]:
        with self._connect() as conn:
            conn.execute("DELETE FROM web_settings")
        return self.get_public_settings()

    def delete_scan(self, scan_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM web_scans WHERE id = ?", (int(scan_id),))
            return cur.rowcount > 0

    def clear_all(self) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM web_scans")
            deleted = cur.rowcount
        with self._connect() as conn:
            conn.execute("VACUUM")
        return int(deleted)
