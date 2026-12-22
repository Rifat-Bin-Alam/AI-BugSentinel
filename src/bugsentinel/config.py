"""Configuration management for BugSentinel AI using pathlib and JSON."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def get_project_root() -> Path:
    """Return the repository root directory relative to this module."""
    return Path(__file__).resolve().parents[2]


@dataclass
class PathsConfig:
    """Directory paths resolved relative to the project root."""

    raw_dir: Path
    processed_dir: Path
    sample_dir: Path
    models_dir: Path
    reports_dir: Path


@dataclass
class DatasetConfig:
    """Dataset download and splitting configuration."""

    zenodo_url: str = "https://zenodo.org/records/8196385/files/HDFS_v1.zip?download=1"
    max_raw_lines: int = 250_000
    sample_raw_lines: int = 15_000
    trim_tail_seconds: int = 120
    test_size: float = 0.30


@dataclass
class FeaturesConfig:
    """Feature extraction hyperparameters."""

    tfidf_template_max_features: int = 80
    tfidf_text_max_features: int = 50
    rare_template_threshold: float = 0.01
    fallback_window_seconds: int = 60


@dataclass
class ModelConfig:
    """Model training and thresholding configuration."""

    random_state: int = 42
    isolation_forest_n_estimators: int = 200
    isolation_forest_contamination: float = 0.03
    suspicious_quantile: float = 0.94
    anomaly_quantile: float = 0.97
    supervised_model: str = "logistic_regression"


@dataclass
class BugSentinelConfig:
    """Top-level configuration container for BugSentinel AI."""

    project_root: Path
    paths: PathsConfig
    dataset: DatasetConfig = field(default_factory=DatasetConfig)
    features: FeaturesConfig = field(default_factory=FeaturesConfig)
    model: ModelConfig = field(default_factory=ModelConfig)

    def to_dict(self) -> dict[str, Any]:
        """Serialize configuration to a JSON-compatible dictionary."""
        return {
            "paths": {
                "raw_dir": str(self.paths.raw_dir),
                "processed_dir": str(self.paths.processed_dir),
                "sample_dir": str(self.paths.sample_dir),
                "models_dir": str(self.paths.models_dir),
                "reports_dir": str(self.paths.reports_dir),
            },
            "dataset": {
                "zenodo_url": self.dataset.zenodo_url,
                "max_raw_lines": self.dataset.max_raw_lines,
                "sample_raw_lines": self.dataset.sample_raw_lines,
                "trim_tail_seconds": self.dataset.trim_tail_seconds,
                "test_size": self.dataset.test_size,
            },
            "features": {
                "tfidf_template_max_features": self.features.tfidf_template_max_features,
                "tfidf_text_max_features": self.features.tfidf_text_max_features,
                "rare_template_threshold": self.features.rare_template_threshold,
                "fallback_window_seconds": self.features.fallback_window_seconds,
            },
            "model": {
                "random_state": self.model.random_state,
                "isolation_forest_n_estimators": self.model.isolation_forest_n_estimators,
                "isolation_forest_contamination": self.model.isolation_forest_contamination,
                "suspicious_quantile": self.model.suspicious_quantile,
                "anomaly_quantile": self.model.anomaly_quantile,
                "supervised_model": self.model.supervised_model,
            },
        }


def _resolve_path(root: Path, value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else (root / path).resolve()


def load_config(config_path: Path | str | None = None) -> BugSentinelConfig:
    """Load configuration from JSON file, defaulting to config/default_config.json."""
    root = get_project_root()
    path = Path(config_path).resolve() if config_path else root / "config" / "default_config.json"

    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {path}")

    with path.open("r", encoding="utf-8") as handle:
        raw = json.load(handle)

    raw_paths = raw.get("paths", {})
    paths = PathsConfig(
        raw_dir=_resolve_path(root, raw_paths.get("raw_dir", "data/raw")),
        processed_dir=_resolve_path(root, raw_paths.get("processed_dir", "data/processed")),
        sample_dir=_resolve_path(root, raw_paths.get("sample_dir", "data/sample")),
        models_dir=_resolve_path(root, raw_paths.get("models_dir", "models")),
        reports_dir=_resolve_path(root, raw_paths.get("reports_dir", "reports")),
    )

    dataset = DatasetConfig(**raw.get("dataset", {}))
    features = FeaturesConfig(**raw.get("features", {}))
    model = ModelConfig(**raw.get("model", {}))

    if not (0.0 < dataset.test_size < 1.0):
        raise ValueError(f"dataset.test_size must be between 0 and 1, got {dataset.test_size}")
    if not (0.0 < model.suspicious_quantile < model.anomaly_quantile < 1.0):
        raise ValueError(
            "Model quantiles must satisfy 0 < suspicious_quantile < anomaly_quantile < 1"
        )

    return BugSentinelConfig(
        project_root=root,
        paths=paths,
        dataset=dataset,
        features=features,
        model=model,
    )
