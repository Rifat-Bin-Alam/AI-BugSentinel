"""Desktop wrapper around the validated bugsentinel.BugSentinelEngine API.

Never retrains models, never alters model weights, and never fabricates metrics.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from bugsentinel import BugSentinelEngine
from bugsentinel.hardware import detect_hardware_profile
from bugsentinel.reporting import export_predictions_csv, export_predictions_json
from desktop.app.paths import (
    get_assets_dir,
    get_default_model_path,
    get_default_templates_path,
    get_repo_root,
)

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".log", ".txt"}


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


class DetectionService:
    """Manages loading, introspection, scanning, and exporting with BugSentinelEngine."""

    def __init__(self, model_path: Path | str | None = None) -> None:
        self._engine: BugSentinelEngine | None = None
        self._load_error: str | None = None
        self._model_path: Path = Path(model_path) if model_path else get_default_model_path()
        self._hw_profile: dict[str, Any] | None = None

    @property
    def model_path(self) -> Path:
        return self._model_path

    @property
    def load_error(self) -> str | None:
        return self._load_error

    def is_loaded(self) -> bool:
        return self._engine is not None

    def get_status(self) -> str:
        if self._engine is not None:
            return "Ready"
        if self._load_error:
            return f"Error: {self._load_error}"
        return "Not Loaded"

    def load_model(self, model_path: Path | str | None = None) -> dict[str, Any]:
        """Load the specified (or default production) BugSentinel model bundle."""
        target = Path(model_path) if model_path else self._model_path
        try:
            engine = BugSentinelEngine.load(target)
            self._engine = engine
            self._model_path = target
            self._load_error = None
            logger.info("Loaded model %s from %s", engine.get_model_metadata().get("run_name"), target)
            return self.get_metadata()
        except Exception as exc:  # noqa: BLE001
            self._engine = None
            self._load_error = str(exc)
            logger.exception("Failed to load model from %s", target)
            raise

    def get_metadata(self) -> dict[str, Any]:
        """Return enriched, display-ready metadata without mutating the underlying model."""
        if self._engine is None:
            return {
                "model_version": "N/A",
                "run_name": "No model loaded",
                "model_name": "N/A",
                "is_supervised": False,
                "trained_at_display": "N/A",
                "dataset_version": "N/A",
                "feature_mode": "N/A",
                "feature_count": 0,
                "device": "cpu",
                "default_operating_point": "balanced_f1",
                "operating_points": {},
                "thresholds": {},
                "validation_metrics": None,
                "holdout_metrics": None,
                "model_path": str(self._model_path),
                "score_note": "Scores are uncalibrated model outputs, not probabilities.",
            }
        meta = self._engine.get_model_metadata()
        run_id = None
        raw_meta = getattr(self._engine, "_engine", None)
        if raw_meta is not None:
            run_id = raw_meta.metadata.get("run_id")
        meta["trained_at_display"] = _format_run_timestamp(meta.get("trained_at_utc"), run_id)
        return meta

    def get_operating_points(self) -> dict[str, dict[str, Any]]:
        if self._engine is None:
            return {}
        return self._engine.get_operating_points()

    def get_feature_importances(self, top_n: int = 15) -> list[tuple[str, float]]:
        """Extract top real feature importances (or |coef|) from the active model."""
        if self._engine is None:
            return []
        inner = self._engine._engine
        names = inner.feature_extractor.feature_names_
        est = getattr(inner.detector, "model", None)
        if est is None or not names:
            return []

        if hasattr(est, "feature_importances_"):
            values = np.asarray(est.feature_importances_, dtype=np.float64)
        elif hasattr(est, "coef_"):
            values = np.abs(np.asarray(est.coef_[0], dtype=np.float64))
        else:
            return []

        n = min(len(names), len(values))
        pairs = [(names[i], float(values[i])) for i in range(n) if values[i] > 0]
        pairs.sort(key=lambda item: item[1], reverse=True)
        return pairs[:top_n]

    def get_hardware_profile(self) -> dict[str, Any]:
        if self._hw_profile is None:
            self._hw_profile = detect_hardware_profile(probe_cuda=False)
        return self._hw_profile

    def list_available_models(self) -> list[dict[str, str]]:
        """Discover saved `.joblib` models in models/ without touching them."""
        models_dir = get_repo_root() / "models"
        found: list[dict[str, str]] = []
        if not models_dir.exists():
            return found

        preferred = [
            ("Production (random_forest_v2)", models_dir / "production_engine.joblib"),
            ("Unsupervised (isolation_forest)", models_dir / "isolation_forest_v2_engine.joblib"),
            ("Phase 1 Baseline (isolation_forest)", models_dir / "baseline_v1" / "isolation_forest_engine.joblib"),
        ]
        seen: set[Path] = set()
        for label, path in preferred:
            if path.exists():
                found.append({"label": label, "path": str(path.resolve())})
                seen.add(path.resolve())

        for path in sorted(models_dir.glob("*.joblib")):
            rp = path.resolve()
            if rp not in seen:
                found.append({"label": path.stem, "path": str(rp)})
                seen.add(rp)
        return found

    def load_benchmark_summary(self) -> pd.DataFrame:
        """Load the verified Part 1 full-timeline benchmark CSV if present."""
        candidates = [
            get_repo_root() / "reports" / "full_timeline" / "benchmark_summary.csv",
            get_assets_dir() / "benchmarks" / "benchmark_summary.csv",
        ]
        for path in candidates:
            if path.exists():
                return pd.read_csv(path)
        return pd.DataFrame()

    def load_drift_summary(self) -> dict[str, Any]:
        """Load the verified Part 1 temporal drift analysis JSON if present."""
        candidates = [
            get_repo_root() / "reports" / "drift" / "drift_analysis_report.json",
            get_assets_dir() / "benchmarks" / "drift_analysis_report.json",
        ]
        for path in candidates:
            if path.exists():
                return json.loads(path.read_text(encoding="utf-8"))
        return {}

    @staticmethod
    def preview_file(path: Path | str) -> dict[str, Any]:
        """Return lightweight file info + first non-empty line for UI queue preview."""
        p = Path(path)
        if not p.exists() or not p.is_file():
            return {"path": str(p), "name": p.name, "size_bytes": 0, "preview": "Missing file", "valid": False}
        size = p.stat().st_size
        if size == 0:
            return {"path": str(p), "name": p.name, "size_bytes": 0, "preview": "(Empty file)", "valid": False}
        try:
            with p.open("r", encoding="utf-8", errors="replace") as handle:
                first_line = ""
                for line in handle:
                    stripped = line.strip()
                    if stripped:
                        first_line = stripped[:140]
                        break
            return {
                "path": str(p.resolve()),
                "name": p.name,
                "size_bytes": size,
                "preview": first_line or "(Whitespace only)",
                "valid": bool(first_line),
            }
        except OSError as exc:
            return {"path": str(p), "name": p.name, "size_bytes": size, "preview": str(exc), "valid": False}

    @staticmethod
    def collect_supported_files(paths: list[str | Path]) -> list[Path]:
        """Expand files and folders into a deduplicated list of supported log files."""
        collected: list[Path] = []
        seen: set[Path] = set()
        for raw in paths:
            p = Path(raw)
            if p.is_dir():
                for child in sorted(p.rglob("*")):
                    if child.is_file() and child.suffix.lower() in SUPPORTED_EXTENSIONS:
                        rc = child.resolve()
                        if rc not in seen:
                            seen.add(rc)
                            collected.append(rc)
            elif p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS:
                rp = p.resolve()
                if rp not in seen:
                    seen.add(rp)
                    collected.append(rp)
        return collected

    def scan_file(
        self,
        log_path: Path | str,
        operating_point: str = "balanced_f1",
        max_lines: int | None = None,
    ) -> dict[str, Any]:
        """Run the validated ML detection pipeline on a single raw log file."""
        if self._engine is None:
            raise RuntimeError("No ML model is loaded. Load a model before scanning.")
        p = Path(log_path)
        if not p.exists():
            raise FileNotFoundError(f"Log file not found: {p}")
        if p.stat().st_size == 0:
            raise ValueError(f"Log file is empty: {p.name}")

        limit = max_lines if (max_lines is not None and max_lines > 0) else None
        templates_path = get_default_templates_path()

        t0 = time.perf_counter()
        result = self._engine.predict_log_file(
            log_path=p,
            templates_path=templates_path,
            operating_point=operating_point,
            max_lines=limit,
            explain_all=False,
        )
        duration = time.perf_counter() - t0
        for pred in result.get("predictions", []):
            pred["source_file"] = p.name
        result["duration_sec"] = round(duration, 4)
        return result

    def predict_log_lines(
        self,
        lines: list[str],
        operating_point: str = "balanced_f1",
        explain_all: bool = False,
    ) -> dict[str, Any]:
        """Score raw log lines (used by Simulation Lab without mutating the model)."""
        if self._engine is None:
            raise RuntimeError("No ML model is loaded.")
        templates_path = get_default_templates_path()
        t0 = time.perf_counter()
        result = self._engine.predict_log_lines(
            lines=lines,
            templates_path=templates_path,
            operating_point=operating_point,
            explain_all=explain_all,
        )
        result["duration_sec"] = round(time.perf_counter() - t0, 4)
        return result

    def export_results_csv(self, predictions: list[dict[str, Any]], output_path: Path | str) -> Path:
        df = pd.DataFrame(predictions)
        return export_predictions_csv(df, output_path)

    def export_results_json(self, result_bundle: dict[str, Any], output_path: Path | str) -> Path:
        df = pd.DataFrame(result_bundle.get("predictions", []))
        metadata = {
            "model_metadata": result_bundle.get("metadata", self.get_metadata()),
            "operating_point": result_bundle.get("operating_point", {}),
            "is_synthetic": bool(result_bundle.get("is_synthetic", False)),
            "source_name": result_bundle.get("source_name", ""),
        }
        return export_predictions_json(df, metadata, output_path)
