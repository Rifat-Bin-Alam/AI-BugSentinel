"""Thread-safe service wrapping the validated BugSentinelEngine without retraining or leaking paths."""

from __future__ import annotations

import csv
import io
import json
import logging
import re
import threading
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from backend.schemas import APP_VERSION
from backend.web_simulations import (
    WEB_EXTRA_SCENARIO_MAP,
    WEB_EXTRA_SCENARIOS,
    generate_web_extra_scenario,
)
from bugsentinel import BugSentinelEngine
from bugsentinel.hardware import detect_hardware_profile
from desktop.app.services.explanation_service import ExplanationService
from desktop.app.services.simulation_service import SCENARIOS, SCENARIO_MAP

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[1]
SUPPORTED_EXTENSIONS = {".log", ".txt"}
MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MiB limit


def _format_run_timestamp(raw_ts: str | None, run_id: str | None) -> str:
    if raw_ts:
        return str(raw_ts)
    if run_id and len(str(run_id)) >= 15:
        try:
            dt = datetime.strptime(str(run_id)[:15], "%Y%m%d_%H%M%S")
            return dt.strftime("%Y-%m-%d %H:%M:%S UTC")
        except ValueError:
            pass
    return "Recorded in model bundle"


def _sanitize_filename(name: str) -> str:
    base = Path(name or "uploaded.log").name
    cleaned = re.sub(r"[^\w.\- ()]", "_", base).strip()
    return cleaned or "uploaded.log"


def _sanitize_error_message(exc: Exception) -> str:
    msg = str(exc) or exc.__class__.__name__
    msg = re.sub(r"[A-Za-z]:\\[^\s'\"]+", "[local-path]", msg)
    msg = re.sub(r"/(?:home|Users|var|tmp|opt|app)/[^\s'\"]+", "[local-path]", msg)
    return msg[:300]


def _neutralize_csv_cell(value: Any, allow_leading_minus_number: bool = False) -> Any:
    """Prevent spreadsheet formula injection on exported CSV cells."""
    if not isinstance(value, str) or not value:
        return value
    first = value[0]
    if first in ("=", "+", "@", "\t", "\r"):
        return "'" + value
    if first == "-":
        if allow_leading_minus_number:
            # Keep numeric strings like "-0.1234" or HDFS IDs like "blk_-123" safe.
            return value
        return "'" + value
    return value


def _get_templates_path() -> Path | None:
    for candidate in (
        _REPO_ROOT / "data" / "raw" / "hdfs_v1" / "HDFS.log_templates.csv",
        _REPO_ROOT / "data" / "sample" / "hdfs_templates.csv",
    ):
        if candidate.exists():
            return candidate
    return None


def _get_sample_log_path() -> Path:
    return _REPO_ROOT / "data" / "sample" / "hdfs_sample.log"


class WebDetectionService:
    """Owns the loaded production BugSentinelEngine, explanations, simulations, and exports."""

    def __init__(self, model_path: Path | None = None) -> None:
        self._lock = threading.Lock()
        self._engine: BugSentinelEngine | None = None
        self._load_error: str | None = None
        self._explainer = ExplanationService()
        self._hw_profile: dict[str, Any] | None = None
        self._target_model = model_path or self._discover_default_model()

    @staticmethod
    def _discover_default_model() -> Path:
        for candidate in (
            _REPO_ROOT / "models" / "production_engine.joblib",
            _REPO_ROOT / "models" / "best_engine.joblib",
            _REPO_ROOT / "models" / "isolation_forest_v2_engine.joblib",
        ):
            if candidate.exists():
                return candidate
        return _REPO_ROOT / "models" / "production_engine.joblib"

    def load_model(self) -> None:
        try:
            engine = BugSentinelEngine.load(self._target_model)
            with self._lock:
                self._engine = engine
                self._load_error = None
            logger.info("Loaded production model: %s", engine.get_model_metadata().get("run_name"))
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._engine = None
                self._load_error = f"Failed to load production model: {_sanitize_error_message(exc)}"
            logger.exception("Model startup load failed")

    @property
    def is_loaded(self) -> bool:
        return self._engine is not None

    @property
    def load_error(self) -> str | None:
        return self._load_error

    def get_health_info(self) -> dict[str, Any]:
        if self._engine is None:
            return {
                "status": "degraded",
                "model_loaded": False,
                "model_name": "unavailable",
                "model_version": "unknown",
                "app_version": APP_VERSION,
                "error": self._load_error or "Model not loaded",
            }
        meta = self._engine.get_model_metadata()
        return {
            "status": "ok",
            "model_loaded": True,
            "model_name": str(meta.get("run_name", "unknown")),
            "model_version": str(meta.get("model_version", "unknown")),
            "app_version": APP_VERSION,
            "error": None,
        }

    def get_model_info(self) -> dict[str, Any]:
        """Return sanitized model metadata, feature importances, benchmarks, and drift data."""
        if self._engine is None:
            raise RuntimeError(self._load_error or "Production ML model is not loaded.")

        meta = dict(self._engine.get_model_metadata())
        # Never expose local filesystem paths to the browser.
        meta.pop("model_path", None)
        inner_meta = getattr(self._engine, "_engine", None)
        run_id = inner_meta.metadata.get("run_id") if inner_meta is not None else None
        meta["trained_at_display"] = _format_run_timestamp(meta.get("trained_at_utc"), run_id)

        meta["feature_importances"] = self._extract_feature_importances(top_n=15)
        meta["benchmark_summary"] = self._load_benchmark_rows()
        meta["drift_summary"] = self._load_drift_summary()
        meta["hardware"] = self._get_sanitized_hardware()
        meta["feature_pipeline"] = [
            {
                "stage": "Log Parsing & Template Extraction",
                "details": "Regex parser extracts timestamp, PID, level, component, BlockId, and official LogHub event templates (E1–E29) with generic app-log fallback.",
            },
            {
                "stage": "Session Aggregation",
                "details": "Events are grouped by BlockId (or chronological time window), computing 31 behavioral metrics including duration, burst rate, message length, warnings, fault keywords, and entropy.",
            },
            {
                "stage": "Training-Only Rarity Features",
                "details": "8 unigram, bigram, and start/end boundary rarity metrics fit strictly on the training split to prevent data leakage.",
            },
            {
                "stage": "Counts & TF-IDF Vectorization",
                "details": "Exact template occurrence counts, per-session template ratios, and L2-normalized TF-IDF unigram/bigram vectors totaling 255 features.",
            },
        ]
        meta["limitations"] = [
            "Trained and evaluated on LogHub HDFS_v1 (a distributed filesystem benchmark whose labels originate from handcrafted domain rules).",
            "Does not guarantee equivalent precision/recall on unrelated software log formats (Kubernetes, web servers, Windows Event Logs) without retraining.",
            "Anomaly scores are uncalibrated ranking values (not calibrated probabilities).",
            "Short or truncated log slices that cut off active sessions can cause false positives because training blocks represent completed lifecycles.",
        ]
        return meta

    def _extract_feature_importances(self, top_n: int = 15) -> list[dict[str, Any]]:
        if self._engine is None:
            return []
        inner = self._engine._engine
        names = inner.feature_extractor.feature_names_
        est = getattr(inner.detector, "model", None)
        if est is None or not names:
            return []
        if hasattr(est, "feature_importances_"):
            values = np.asarray(est.feature_importances_, dtype=np.float64)
            kind = "Gini Importance"
        elif hasattr(est, "coef_"):
            values = np.abs(np.asarray(est.coef_[0], dtype=np.float64))
            kind = "|Coefficient|"
        else:
            return []

        n = min(len(names), len(values))
        pairs = [
            {"feature": names[i], "importance": round(float(values[i]), 5), "kind": kind}
            for i in range(n)
            if values[i] > 0
        ]
        pairs.sort(key=lambda item: item["importance"], reverse=True)
        return pairs[:top_n]

    def _load_benchmark_rows(self) -> list[dict[str, Any]]:
        for path in (
            _REPO_ROOT / "reports" / "full_timeline" / "benchmark_summary.csv",
            _REPO_ROOT / "desktop" / "assets" / "benchmarks" / "benchmark_summary.csv",
        ):
            if path.exists():
                df = pd.read_csv(path)
                df = df.where(pd.notna(df), None)
                return df.to_dict(orient="records")
        return []

    def _load_drift_summary(self) -> dict[str, Any]:
        for path in (
            _REPO_ROOT / "reports" / "drift" / "drift_analysis_report.json",
            _REPO_ROOT / "desktop" / "assets" / "benchmarks" / "drift_analysis_report.json",
        ):
            if path.exists():
                return json.loads(path.read_text(encoding="utf-8"))
        return {}

    def _get_sanitized_hardware(self) -> dict[str, Any]:
        if self._hw_profile is None:
            raw = detect_hardware_profile(probe_cuda=False)
            gpu = raw.get("gpu") or {}
            self._hw_profile = {
                "os": raw.get("os"),
                "python": raw.get("python"),
                "cpu_cores": raw.get("cpu_physical_cores"),
                "cpu_threads": raw.get("cpu_logical_threads"),
                "ram_total_gb": raw.get("ram_total_gb"),
                "gpu_name": gpu.get("name"),
                "gpu_vram_mb": gpu.get("vram_total_mb"),
            }
        return self._hw_profile

    @staticmethod
    def validate_upload(filename: str, raw_bytes: bytes) -> tuple[str, list[str]]:
        safe_name = _sanitize_filename(filename)
        ext = Path(safe_name).suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            raise ValueError(
                f"Unsupported file type '{ext or 'none'}'. Upload a .log or .txt file."
            )
        if not raw_bytes:
            raise ValueError("Uploaded file is empty.")
        if len(raw_bytes) > MAX_UPLOAD_BYTES:
            raise OverflowError(
                f"File exceeds maximum allowed size ({MAX_UPLOAD_BYTES // (1024 * 1024)} MiB)."
            )
        if b"\x00" in raw_bytes[:4096]:
            raise ValueError("Uploaded file appears to be binary rather than a plain-text log.")

        text = raw_bytes.decode("utf-8", errors="replace")
        lines = [line.rstrip("\r") for line in text.splitlines()]
        if not any(line.strip() for line in lines):
            raise ValueError("Uploaded file contains only whitespace.")
        return safe_name, lines

    def scan_lines(
        self,
        lines: list[str],
        source_name: str,
        operating_point: str = "balanced_f1",
        max_lines: int = 0,
        progress_cb: Callable[[int, str], None] | None = None,
    ) -> dict[str, Any]:
        if self._engine is None:
            raise RuntimeError(self._load_error or "Production ML model is not loaded.")

        if max_lines and max_lines > 0:
            lines = lines[:max_lines]

        if progress_cb:
            progress_cb(35, f"Running ML inference on {len(lines):,} lines...")

        templates_path = _get_templates_path()
        t0 = time.perf_counter()
        with self._lock, warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                message=r".*sklearn\.utils\.parallel\.delayed.*",
                category=UserWarning,
            )
            result = self._engine.predict_log_lines(
                lines=lines,
                templates_path=templates_path,
                operating_point=operating_point,
                explain_all=False,
            )
        duration = round(time.perf_counter() - t0, 4)

        if progress_cb:
            progress_cb(85, "Finalizing anomaly evidence and summaries...")

        meta = dict(result.get("metadata", {}))
        meta.pop("model_path", None)
        result["metadata"] = meta
        result["source_name"] = source_name
        result["duration_sec"] = duration
        result["is_synthetic"] = False
        for pred in result.get("predictions", []):
            pred["source_file"] = source_name
        return result

    def scan_sample_log(
        self,
        operating_point: str = "balanced_f1",
        max_lines: int = 0,
        progress_cb: Callable[[int, str], None] | None = None,
    ) -> tuple[str, int, dict[str, Any]]:
        sample_path = _get_sample_log_path()
        if not sample_path.exists():
            raise FileNotFoundError("Bundled sample log (hdfs_sample.log) is missing.")
        raw_bytes = sample_path.read_bytes()
        safe_name, lines = self.validate_upload(sample_path.name, raw_bytes)
        bundle = self.scan_lines(
            lines=lines,
            source_name=safe_name,
            operating_point=operating_point,
            max_lines=max_lines,
            progress_cb=progress_cb,
        )
        return safe_name, len(raw_bytes), bundle

    def build_detail_explanation(
        self, record: dict[str, Any], threshold: float | None = None
    ) -> dict[str, Any]:
        return self._explainer.build_explanation(record, threshold=threshold)

    @staticmethod
    def list_simulation_scenarios() -> list[dict[str, Any]]:
        all_scenarios = [*SCENARIOS, *WEB_EXTRA_SCENARIOS]
        return [
            {
                "key": sc.key,
                "title": sc.title,
                "description": sc.description,
                "default_blocks": sc.default_blocks,
                "default_anomaly_ratio": sc.default_anomaly_ratio,
            }
            for sc in all_scenarios
        ]

    def run_simulation(
        self,
        scenario_key: str,
        num_blocks: int = 60,
        anomaly_ratio: float = 0.35,
        seed: int = 42,
        operating_point: str = "balanced_f1",
    ) -> dict[str, Any]:
        if scenario_key not in SCENARIO_MAP and scenario_key not in WEB_EXTRA_SCENARIO_MAP:
            raise ValueError(f"Unknown simulation scenario '{scenario_key}'.")
        if self._engine is None:
            raise RuntimeError(self._load_error or "Production ML model is not loaded.")

        from sklearn.metrics import confusion_matrix, f1_score, precision_score, recall_score
        from desktop.app.services.simulation_service import SimulationService

        if scenario_key in WEB_EXTRA_SCENARIO_MAP:
            sim_gen = generate_web_extra_scenario(
                scenario_key=scenario_key,
                num_blocks=num_blocks,
                anomaly_ratio=anomaly_ratio,
                seed=seed,
            )
        else:
            sim_gen = SimulationService().generate_scenario(
                scenario_key=scenario_key,
                num_blocks=num_blocks,
                anomaly_ratio=anomaly_ratio,
                seed=seed,
            )
        expected = sim_gen["expected_labels"]

        templates_path = _get_templates_path()
        t0 = time.perf_counter()
        with self._lock, warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                message=r".*sklearn\.utils\.parallel\.delayed.*",
                category=UserWarning,
            )
            result = self._engine.predict_log_lines(
                lines=sim_gen["lines"],
                templates_path=templates_path,
                operating_point=operating_point,
                explain_all=False,
            )
        duration = round(time.perf_counter() - t0, 4)

        meta = dict(result.get("metadata", {}))
        meta.pop("model_path", None)
        result["metadata"] = meta

        y_true: list[int] = []
        y_pred: list[int] = []
        for pred in result.get("predictions", []):
            bid = pred["entity_id"]
            gt = expected.get(bid, "Normal")
            pred["expected_label"] = gt
            pred["ground_truth_label"] = gt
            pred["is_synthetic"] = True
            pred["source_file"] = f"SYNTHETIC:{scenario_key}"
            y_true.append(1 if gt == "Anomaly" else 0)
            y_pred.append(1 if pred["binary_prediction"] == "Anomaly" else 0)

        metrics: dict[str, Any] = {}
        if y_true:
            cm = confusion_matrix(y_true, y_pred, labels=[0, 1])
            tn, fp, fn, tp = (int(cm[0, 0]), int(cm[0, 1]), int(cm[1, 0]), int(cm[1, 1]))
            metrics = {
                "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
                "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
                "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
                "f1_score": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
                "fpr": round(float(fp / (fp + tn)) if (fp + tn) > 0 else 0.0, 4),
                "has_both_classes": len(set(y_true)) == 2,
            }

        result["is_synthetic"] = True
        result["source_name"] = f"SYNTHETIC — {sim_gen['scenario'].title} (seed={seed})"
        result["scenario_key"] = scenario_key
        result["scenario_title"] = sim_gen["scenario"].title
        result["seed"] = seed
        result["duration_sec"] = duration
        result["evaluation_metrics"] = metrics
        result["sample_generated_logs"] = sim_gen["lines"][:120]
        result["total_generated_lines"] = len(sim_gen["lines"])
        return result

    @staticmethod
    def build_csv_bytes(predictions: list[dict[str, Any]]) -> bytes:
        buf = io.StringIO()
        cols = [
            "entity_id",
            "predicted_label",
            "binary_prediction",
            "anomaly_score",
            "confidence_indicator",
            "severity_estimate",
            "event_count",
            "first_timestamp",
            "last_timestamp",
            "expected_label",
            "explanation",
        ]
        writer = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
        writer.writeheader()
        for row in predictions:
            safe_row = {
                k: _neutralize_csv_cell(
                    row.get(k),
                    allow_leading_minus_number=(k in {"anomaly_score", "event_count"}),
                )
                for k in cols
            }
            writer.writerow(safe_row)
        return buf.getvalue().encode("utf-8")

    @staticmethod
    def build_json_bytes(scan: dict[str, Any]) -> bytes:
        bundle = scan["result_bundle"]
        meta = dict(bundle.get("metadata", {}))
        meta.pop("model_path", None)
        payload = {
            "exported_at_utc": datetime.now(timezone.utc).isoformat(),
            "scan_id": scan["id"],
            "source_name": scan["source_name"],
            "is_synthetic": scan["is_synthetic"],
            "operating_point": bundle.get("operating_point", {}),
            "summary": bundle.get("summary", {}),
            "metadata": meta,
            "score_note": "Anomaly scores are uncalibrated model outputs, not probabilities.",
            "predictions": bundle.get("predictions", []),
        }
        return json.dumps(payload, indent=2, default=str).encode("utf-8")
