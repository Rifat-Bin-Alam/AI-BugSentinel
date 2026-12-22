"""Clean Desktop-Ready Detection API for BugSentinel AI."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from bugsentinel.config import load_config
from bugsentinel.data_loader import load_raw_log_lines
from bugsentinel.detection_engine import DetectionEngine
from bugsentinel.log_parser import LogParser
from bugsentinel.preprocessing import build_sessions


class BugSentinelEngine:
    """High-level inference interface designed for desktop UI and service integration.

    Provides model loading, metadata introspection, documented validation-tuned
    operating points (``high_recall``, ``balanced_f1``, ``high_precision``), and
    structured JSON-serializable anomaly detection results.
    """

    def __init__(self, engine: DetectionEngine, model_path: Path | None = None) -> None:
        self._engine = engine
        self.model_path = model_path

    @classmethod
    def load(cls, model_path: Path | str | None = None) -> BugSentinelEngine:
        """Load the promoted production model (or a specified `.joblib` bundle)."""
        if model_path is None:
            cfg = load_config()
            candidates = [
                cfg.paths.models_dir / "production_engine.joblib",
                cfg.paths.models_dir / "best_engine.joblib",
                cfg.paths.models_dir / "isolation_forest_v2_engine.joblib",
            ]
            resolved = next((p for p in candidates if p.exists()), None)
            if resolved is None:
                raise FileNotFoundError(
                    "No trained model bundle found in models/. Run benchmark_models.py or train_model.py first."
                )
        else:
            resolved = Path(model_path)
            if not resolved.exists():
                raise FileNotFoundError(f"Model file not found: {resolved}")

        engine = DetectionEngine.load(resolved)
        return cls(engine=engine, model_path=resolved)

    def get_operating_points(self) -> dict[str, dict[str, Any]]:
        """Return documented validation-tuned operating points (or default threshold)."""
        pts = self._engine.metadata.get("operating_points")
        if isinstance(pts, dict) and pts:
            return pts

        thr = self._engine.detector.get_thresholds()
        return {
            "balanced_f1": {
                "description": "Default decision threshold stored in model bundle",
                "anomaly_threshold": float(thr["anomaly_threshold"]),
                "suspicious_threshold": float(thr["suspicious_threshold"]),
                "validation_metrics": {},
            }
        }

    def get_model_metadata(self) -> dict[str, Any]:
        """Return model version, training info, thresholds, and evaluation summaries."""
        meta = self._engine.metadata
        return {
            "model_version": meta.get("model_version", meta.get("run_id", "unknown")),
            "run_name": meta.get("run_name", meta.get("model_name", "unknown")),
            "model_name": meta.get("model_name", self._engine.detector.name),
            "is_supervised": bool(meta.get("is_supervised", self._engine.detector.is_supervised)),
            "trained_at_utc": meta.get("trained_at_utc"),
            "dataset_version": meta.get("dataset_version", "LogHub HDFS_v1"),
            "feature_mode": meta.get("feature_mode", "unknown"),
            "feature_count": int(
                meta.get("feature_count", len(self._engine.feature_extractor.feature_names_))
            ),
            "device": meta.get("device", getattr(self._engine.detector, "actual_device_", "cpu")),
            "default_operating_point": meta.get("default_operating_point", "balanced_f1"),
            "operating_points": self.get_operating_points(),
            "thresholds": self._engine.detector.get_thresholds(),
            "validation_metrics": meta.get("validation_metrics"),
            "holdout_metrics": meta.get("holdout_metrics", meta.get("test_metrics")),
            "model_path": str(self.model_path) if self.model_path else None,
            "score_note": (
                "Anomaly scores and confidence indicators are uncalibrated model outputs, "
                "not calibrated probabilities."
            ),
        }

    def _resolve_thresholds(
        self, operating_point: str, custom_threshold: float | None
    ) -> tuple[float, float, str]:
        if custom_threshold is not None:
            anom = float(custom_threshold)
            susp = float(anom * 0.85) if anom > 0 else float(anom - 0.02)
            if susp >= anom:
                susp = float(anom - max(abs(anom) * 0.05, 1e-4))
            return susp, anom, "custom"

        pts = self.get_operating_points()
        if operating_point not in pts:
            raise ValueError(
                f"Unknown operating_point '{operating_point}'. "
                f"Available: {sorted(pts.keys())}"
            )
        chosen = pts[operating_point]
        return float(chosen["suspicious_threshold"]), float(chosen["anomaly_threshold"]), operating_point

    def predict_sessions(
        self,
        sessions_df: pd.DataFrame,
        operating_point: str = "balanced_f1",
        custom_threshold: float | None = None,
        explain_all: bool = False,
    ) -> dict[str, Any]:
        """Score pre-aggregated session rows using the selected documented threshold."""
        orig_thr = self._engine.detector.get_thresholds()
        susp_thr, anom_thr, active_op = self._resolve_thresholds(operating_point, custom_threshold)

        try:
            self._engine.detector.set_thresholds(susp_thr, anom_thr)
            predictions = self._engine.predict_sessions(sessions_df, explain_all=explain_all)
        finally:
            self._engine.detector.set_thresholds(
                float(orig_thr["suspicious_threshold"]),
                float(orig_thr["anomaly_threshold"]),
            )

        counts = {"Normal": 0, "Suspicious": 0, "Anomaly": 0}
        for rec in predictions:
            label = rec["predicted_label"]
            counts[label] = counts.get(label, 0) + 1

        return {
            "metadata": self.get_model_metadata(),
            "operating_point": {
                "name": active_op,
                "suspicious_threshold": round(susp_thr, 6),
                "anomaly_threshold": round(anom_thr, 6),
            },
            "summary": {
                "total_sessions": len(predictions),
                "normal_count": counts["Normal"],
                "suspicious_count": counts["Suspicious"],
                "anomaly_count": counts["Anomaly"],
            },
            "predictions": predictions,
        }

    def predict_log_lines(
        self,
        lines: list[str],
        templates_path: Path | str | None = None,
        operating_point: str = "balanced_f1",
        custom_threshold: float | None = None,
        explain_all: bool = False,
    ) -> dict[str, Any]:
        """Parse raw log lines, group into sessions, and return structured anomaly results."""
        cfg = load_config()
        if templates_path is None:
            default_tpl = cfg.paths.sample_dir / "hdfs_templates.csv"
            templates_path = default_tpl if default_tpl.exists() else None

        parser = LogParser.from_templates_file(templates_path)
        events_df, parse_stats = parser.parse_lines(lines)
        if events_df.empty:
            return {
                "metadata": self.get_model_metadata(),
                "operating_point": {"name": operating_point},
                "parse_stats": parse_stats,
                "summary": {
                    "total_sessions": 0,
                    "normal_count": 0,
                    "suspicious_count": 0,
                    "anomaly_count": 0,
                },
                "predictions": [],
            }

        sessions_df = build_sessions(
            events_df,
            fallback_window_seconds=cfg.features.fallback_window_seconds,
            trim_tail_seconds=0,
        )
        result = self.predict_sessions(
            sessions_df,
            operating_point=operating_point,
            custom_threshold=custom_threshold,
            explain_all=explain_all,
        )
        result["parse_stats"] = parse_stats
        return result

    def predict_log_file(
        self,
        log_path: Path | str,
        templates_path: Path | str | None = None,
        operating_point: str = "balanced_f1",
        custom_threshold: float | None = None,
        max_lines: int | None = None,
        explain_all: bool = False,
    ) -> dict[str, Any]:
        """Load a raw log file, run inference, and return JSON-serializable results."""
        lines = load_raw_log_lines(log_path, max_lines=max_lines)
        result = self.predict_log_lines(
            lines=lines,
            templates_path=templates_path,
            operating_point=operating_point,
            custom_threshold=custom_threshold,
            explain_all=explain_all,
        )
        result["input_log_file"] = str(Path(log_path).resolve())
        return result
