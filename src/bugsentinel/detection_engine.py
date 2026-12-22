"""Modular ML anomaly detection engine with model-based explanations and persistence."""

from __future__ import annotations

import warnings
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import (
    ExtraTreesClassifier,
    HistGradientBoostingClassifier,
    IsolationForest,
    RandomForestClassifier,
)
from sklearn.linear_model import LogisticRegression
from sklearn.neighbors import LocalOutlierFactor

from bugsentinel.feature_engineering import LogFeatureExtractor

HUMAN_FEATURE_LABELS: dict[str, str] = {
    "event_count": "total events in session",
    "unique_template_count": "unique event templates",
    "unique_template_ratio": "unique template ratio",
    "unique_component_count": "distinct log components",
    "unique_pid_count": "distinct process/thread IDs",
    "level_diversity": "distinct severity levels",
    "duration_seconds": "session duration (s)",
    "events_per_second": "event rate (events/s)",
    "peak_events_per_10s": "peak events in 10s burst",
    "mean_inter_event_seconds": "avg gap between events (s)",
    "max_inter_event_seconds": "max gap between events (s)",
    "mean_message_length": "avg message length",
    "min_message_length": "min message length",
    "max_message_length": "max message length",
    "std_message_length": "message length variance",
    "message_length_range": "message length range",
    "mean_token_count": "avg tokens per message",
    "mean_numeric_token_count": "avg numeric tokens",
    "warn_count": "WARNING event count",
    "error_count": "ERROR/CRITICAL event count",
    "warn_ratio": "WARNING event ratio",
    "error_ratio": "ERROR/CRITICAL event ratio",
    "fault_keyword_count": "fault keyword occurrences",
    "fault_keyword_ratio": "fault keyword ratio",
    "repeated_fault_count": "consecutive fault events",
    "consecutive_repeat_count": "consecutive repeated templates",
    "consecutive_repeat_ratio": "consecutive repeat ratio",
    "dominant_template_ratio": "dominant template share",
    "component_entropy": "component entropy",
    "dominant_component_ratio": "dominant component share",
    "template_entropy": "event template entropy",
    "rare_template_ratio": "rare/unseen template ratio",
    "unseen_template_count": "unseen templates (vs train)",
    "mean_template_rarity": "avg template rarity (-log p)",
    "first_template_rarity": "opening template rarity",
    "last_template_rarity": "closing template rarity",
    "mean_bigram_rarity": "avg transition bigram rarity",
    "unseen_bigram_count": "unseen transitions (vs train)",
    "unseen_bigram_ratio": "unseen transition ratio",
}

SUPPORTED_SUPERVISED_ALGORITHMS = {
    "logistic_regression",
    "random_forest",
    "extra_trees",
    "hist_gradient_boosting",
    "lightgbm",
    "xgboost_cpu",
    "xgboost_gpu",
}


def _friendly_feature_name(raw_name: str) -> str:
    if raw_name in HUMAN_FEATURE_LABELS:
        return HUMAN_FEATURE_LABELS[raw_name]
    if raw_name.startswith("tpl_count:"):
        return f"count of template '{raw_name.split(':', 1)[1]}'"
    if raw_name.startswith("tpl_ratio:"):
        return f"share of template '{raw_name.split(':', 1)[1]}'"
    if raw_name.startswith("tpl_tfidf:"):
        return f"template pattern '{raw_name.split(':', 1)[1]}'"
    if raw_name.startswith("txt_tfidf:"):
        return f"log term '{raw_name.split(':', 1)[1]}'"
    return raw_name


def _numeric_count(feature_extractor: LogFeatureExtractor) -> int:
    if hasattr(feature_extractor, "numeric_feature_names_") and feature_extractor.numeric_feature_names_:
        return len(feature_extractor.numeric_feature_names_)
    return len(feature_extractor.numeric_train_mean_)


def _perturbation_explain(
    detector: BaseAnomalyDetector,
    x_row: np.ndarray,
    raw_numeric_row: np.ndarray,
    feature_extractor: LogFeatureExtractor,
    base_score: float,
    scaled_medians: np.ndarray,
    top_k: int = 4,
) -> list[dict[str, Any]]:
    """Model-agnostic single-feature perturbation attribution against training medians."""
    feature_names = feature_extractor.feature_names_
    num_count = _numeric_count(feature_extractor)

    num_deviations = np.abs(x_row[:num_count] - scaled_medians[:num_count])
    top_num_idx = np.argsort(num_deviations)[::-1][:12].tolist()
    candidate_indices = [idx for idx in top_num_idx if num_deviations[idx] > 1e-6]

    if x_row.shape[0] > num_count:
        extra_vals = np.abs(x_row[num_count:] - scaled_medians[num_count:])
        top_extra_local = np.argsort(extra_vals)[::-1][:8]
        for local_idx in top_extra_local:
            if extra_vals[local_idx] > 0.05:
                candidate_indices.append(num_count + int(local_idx))

    if not candidate_indices:
        return []

    perturbed_batch = np.tile(x_row, (len(candidate_indices), 1))
    for row_i, feat_i in enumerate(candidate_indices):
        perturbed_batch[row_i, feat_i] = scaled_medians[feat_i]

    perturbed_scores = detector.score_samples(perturbed_batch)

    drivers: list[dict[str, Any]] = []
    for feat_i, pert_score in zip(candidate_indices, perturbed_scores):
        impact = float(base_score - pert_score)
        raw_name = feature_names[feat_i]
        entry: dict[str, Any] = {
            "feature": raw_name,
            "label": _friendly_feature_name(raw_name),
            "score_impact": round(impact, 5),
        }
        if feat_i < num_count:
            train_mean = float(feature_extractor.numeric_train_mean_[feat_i])
            train_std = float(feature_extractor.numeric_train_std_[feat_i])
            observed = float(raw_numeric_row[feat_i])
            z_score = (observed - train_mean) / train_std if train_std > 1e-9 else 0.0
            entry["observed_value"] = round(observed, 4)
            entry["train_mean"] = round(train_mean, 4)
            entry["z_score"] = round(float(z_score), 2)
        else:
            entry["tfidf_weight"] = round(float(x_row[feat_i]), 4)
        drivers.append(entry)

    positive = [d for d in drivers if d["score_impact"] > 0]
    if positive:
        positive.sort(key=lambda d: d["score_impact"], reverse=True)
        return positive[:top_k]

    drivers.sort(
        key=lambda d: abs(d.get("z_score", d.get("tfidf_weight", 0.0))),
        reverse=True,
    )
    return drivers[:top_k]


class BaseAnomalyDetector(ABC):
    """Abstract interface allowing new anomaly detection models to plug in cleanly."""

    name: str
    is_supervised: bool

    @abstractmethod
    def fit(self, X: np.ndarray, y: np.ndarray | None = None) -> BaseAnomalyDetector:
        """Train the detector on scaled feature matrix X (and optional binary labels y)."""

    @abstractmethod
    def score_samples(self, X: np.ndarray) -> np.ndarray:
        """Return raw anomaly scores where higher values indicate more anomalous behavior.

        Note: scores are NOT calibrated probabilities.
        """

    @abstractmethod
    def get_thresholds(self) -> dict[str, float]:
        """Return dictionary with suspicious_threshold, anomaly_threshold, train_score_mean, train_score_std."""

    def set_thresholds(self, suspicious_threshold: float, anomaly_threshold: float) -> None:
        """Override decision thresholds (e.g., after validation-set threshold tuning)."""
        if suspicious_threshold > anomaly_threshold:
            raise ValueError(
                f"suspicious_threshold ({suspicious_threshold}) must be <= "
                f"anomaly_threshold ({anomaly_threshold})."
            )
        self.suspicious_threshold_ = float(suspicious_threshold)  # type: ignore[attr-defined]
        self.anomaly_threshold_ = float(anomaly_threshold)  # type: ignore[attr-defined]

    @abstractmethod
    def explain_instance(
        self,
        x_row: np.ndarray,
        raw_numeric_row: np.ndarray,
        feature_extractor: LogFeatureExtractor,
        base_score: float,
        top_k: int = 4,
    ) -> list[dict[str, Any]]:
        """Return model-based feature attributions explaining why a session scored high."""


class IsolationForestDetector(BaseAnomalyDetector):
    """Unsupervised anomaly detector powered by Scikit-learn Isolation Forest."""

    def __init__(
        self,
        n_estimators: int = 200,
        max_samples: str | int | float = "auto",
        random_state: int = 42,
        suspicious_quantile: float = 0.94,
        anomaly_quantile: float = 0.97,
        n_jobs: int = -1,
    ) -> None:
        self.name = "isolation_forest"
        self.is_supervised = False
        self.n_estimators = n_estimators
        self.max_samples = max_samples
        self.random_state = random_state
        self.suspicious_quantile = suspicious_quantile
        self.anomaly_quantile = anomaly_quantile
        self.n_jobs = n_jobs

        self.model = IsolationForest(
            n_estimators=n_estimators,
            max_samples=max_samples,
            contamination="auto",
            random_state=random_state,
            n_jobs=n_jobs,
        )
        self.suspicious_threshold_: float = 0.0
        self.anomaly_threshold_: float = 0.0
        self.train_score_mean_: float = 0.0
        self.train_score_std_: float = 1.0
        self._scaled_medians: np.ndarray | None = None

    def fit(self, X: np.ndarray, y: np.ndarray | None = None) -> IsolationForestDetector:
        """Fit Isolation Forest strictly on training features and derive quantile thresholds."""
        if X.shape[0] < 2:
            raise ValueError("IsolationForestDetector requires at least 2 training samples.")
        self.model.fit(X)
        train_scores = self.score_samples(X)
        self.suspicious_threshold_ = float(np.quantile(train_scores, self.suspicious_quantile))
        self.anomaly_threshold_ = float(np.quantile(train_scores, self.anomaly_quantile))
        self.train_score_mean_ = float(np.mean(train_scores))
        self.train_score_std_ = float(max(np.std(train_scores), 1e-6))
        return self

    def score_samples(self, X: np.ndarray) -> np.ndarray:
        """Return negated decision_function so higher values mean stronger anomaly signal."""
        if X.shape[0] == 0:
            return np.empty(0, dtype=np.float64)
        return -self.model.decision_function(X).astype(np.float64)

    def get_thresholds(self) -> dict[str, float]:
        return {
            "suspicious_threshold": self.suspicious_threshold_,
            "anomaly_threshold": self.anomaly_threshold_,
            "train_score_mean": self.train_score_mean_,
            "train_score_std": self.train_score_std_,
            "suspicious_quantile": self.suspicious_quantile,
            "anomaly_quantile": self.anomaly_quantile,
        }

    def explain_instance(
        self,
        x_row: np.ndarray,
        raw_numeric_row: np.ndarray,
        feature_extractor: LogFeatureExtractor,
        base_score: float,
        top_k: int = 4,
    ) -> list[dict[str, Any]]:
        if self._scaled_medians is None:
            self._scaled_medians = feature_extractor.get_scaled_medians()
        return _perturbation_explain(
            detector=self,
            x_row=x_row,
            raw_numeric_row=raw_numeric_row,
            feature_extractor=feature_extractor,
            base_score=base_score,
            scaled_medians=self._scaled_medians,
            top_k=top_k,
        )


class LocalOutlierFactorDetector(BaseAnomalyDetector):
    """Unsupervised density-based novelty detector using Scikit-learn Local Outlier Factor."""

    def __init__(
        self,
        n_neighbors: int = 35,
        metric: str = "euclidean",
        suspicious_quantile: float = 0.94,
        anomaly_quantile: float = 0.97,
        n_jobs: int = -1,
    ) -> None:
        self.name = "local_outlier_factor"
        self.is_supervised = False
        self.n_neighbors = n_neighbors
        self.metric = metric
        self.suspicious_quantile = suspicious_quantile
        self.anomaly_quantile = anomaly_quantile
        self.n_jobs = n_jobs

        self.model = LocalOutlierFactor(
            n_neighbors=n_neighbors,
            metric=metric,
            novelty=True,
            n_jobs=n_jobs,
        )
        self.suspicious_threshold_: float = 0.0
        self.anomaly_threshold_: float = 0.0
        self.train_score_mean_: float = 0.0
        self.train_score_std_: float = 1.0
        self._scaled_medians: np.ndarray | None = None

    def fit(self, X: np.ndarray, y: np.ndarray | None = None) -> LocalOutlierFactorDetector:
        if X.shape[0] < 3:
            raise ValueError("LocalOutlierFactorDetector requires at least 3 training samples.")
        effective_k = min(self.n_neighbors, X.shape[0] - 1)
        if effective_k != self.n_neighbors:
            self.model = LocalOutlierFactor(
                n_neighbors=effective_k,
                metric=self.metric,
                novelty=True,
                n_jobs=self.n_jobs,
            )
        self.model.fit(X)
        train_scores = self.score_samples(X)
        self.suspicious_threshold_ = float(np.quantile(train_scores, self.suspicious_quantile))
        self.anomaly_threshold_ = float(np.quantile(train_scores, self.anomaly_quantile))
        self.train_score_mean_ = float(np.mean(train_scores))
        self.train_score_std_ = float(max(np.std(train_scores), 1e-6))
        return self

    def score_samples(self, X: np.ndarray) -> np.ndarray:
        if X.shape[0] == 0:
            return np.empty(0, dtype=np.float64)
        return -self.model.decision_function(X).astype(np.float64)

    def get_thresholds(self) -> dict[str, float]:
        return {
            "suspicious_threshold": self.suspicious_threshold_,
            "anomaly_threshold": self.anomaly_threshold_,
            "train_score_mean": self.train_score_mean_,
            "train_score_std": self.train_score_std_,
            "suspicious_quantile": self.suspicious_quantile,
            "anomaly_quantile": self.anomaly_quantile,
        }

    def explain_instance(
        self,
        x_row: np.ndarray,
        raw_numeric_row: np.ndarray,
        feature_extractor: LogFeatureExtractor,
        base_score: float,
        top_k: int = 4,
    ) -> list[dict[str, Any]]:
        if self._scaled_medians is None:
            self._scaled_medians = feature_extractor.get_scaled_medians()
        return _perturbation_explain(
            detector=self,
            x_row=x_row,
            raw_numeric_row=raw_numeric_row,
            feature_extractor=feature_extractor,
            base_score=base_score,
            scaled_medians=self._scaled_medians,
            top_k=top_k,
        )


def _create_supervised_model(
    algorithm: str, random_state: int, scale_pos_weight: float, n_pos: int = 20
) -> tuple[Any, str]:
    """Instantiate the requested supervised classifier and return (estimator, actual_device)."""
    if algorithm == "logistic_regression":
        return (
            LogisticRegression(
                class_weight="balanced",
                max_iter=1000,
                random_state=random_state,
            ),
            "cpu",
        )
    if algorithm == "random_forest":
        return (
            RandomForestClassifier(
                n_estimators=300,
                class_weight="balanced_subsample",
                max_features="sqrt",
                n_jobs=-1,
                random_state=random_state,
            ),
            "cpu",
        )
    if algorithm == "extra_trees":
        return (
            ExtraTreesClassifier(
                n_estimators=300,
                class_weight="balanced_subsample",
                max_features="sqrt",
                n_jobs=-1,
                random_state=random_state,
            ),
            "cpu",
        )
    if algorithm == "hist_gradient_boosting":
        min_leaf = min(20, max(1, n_pos))
        return (
            HistGradientBoostingClassifier(
                max_iter=300,
                learning_rate=0.08,
                max_depth=8,
                min_samples_leaf=min_leaf,
                class_weight="balanced",
                random_state=random_state,
            ),
            "cpu",
        )
    if algorithm == "lightgbm":
        try:
            import lightgbm as lgb
        except ImportError as exc:
            raise ImportError(
                "LightGBM is not installed. Install optional dependencies with "
                "`pip install -r requirements-optional.txt`."
            ) from exc
        return (
            lgb.LGBMClassifier(
                n_estimators=400,
                learning_rate=0.05,
                num_leaves=63,
                class_weight="balanced",
                n_jobs=-1,
                random_state=random_state,
                verbose=-1,
            ),
            "cpu",
        )
    if algorithm in {"xgboost_cpu", "xgboost_gpu"}:
        try:
            import xgboost as xgb
        except ImportError as exc:
            raise ImportError(
                "XGBoost is not installed. Install optional dependencies with "
                "`pip install -r requirements-optional.txt`."
            ) from exc
        device = "cuda" if algorithm == "xgboost_gpu" else "cpu"
        return (
            xgb.XGBClassifier(
                n_estimators=400,
                learning_rate=0.05,
                max_depth=6,
                subsample=0.9,
                colsample_bytree=0.9,
                tree_method="hist",
                device=device,
                scale_pos_weight=scale_pos_weight,
                n_jobs=-1 if device == "cpu" else None,
                eval_metric="aucpr",
                random_state=random_state,
                verbosity=0,
            ),
            device,
        )
    raise ValueError(
        f"Unsupported supervised algorithm '{algorithm}'. "
        f"Allowed: {sorted(SUPPORTED_SUPERVISED_ALGORITHMS)}"
    )


class SupervisedBaselineDetector(BaseAnomalyDetector):
    """Supervised detector supporting linear, tree ensemble, and GBDT/CUDA models."""

    def __init__(
        self,
        algorithm: str = "logistic_regression",
        random_state: int = 42,
        suspicious_threshold: float = 0.30,
        anomaly_threshold: float = 0.50,
    ) -> None:
        if algorithm not in SUPPORTED_SUPERVISED_ALGORITHMS:
            raise ValueError(
                f"Unsupported supervised algorithm '{algorithm}'. "
                f"Use one of {sorted(SUPPORTED_SUPERVISED_ALGORITHMS)}."
            )
        self.name = f"supervised_{algorithm}"
        self.algorithm = algorithm
        self.is_supervised = True
        self.random_state = random_state
        self.suspicious_threshold_ = float(suspicious_threshold)
        self.anomaly_threshold_ = float(anomaly_threshold)
        self.train_score_mean_: float = 0.0
        self.train_score_std_: float = 1.0
        self.actual_device_: str = "cpu"
        self.model: Any = None
        self._scaled_medians: np.ndarray | None = None

    def fit(self, X: np.ndarray, y: np.ndarray | None = None) -> SupervisedBaselineDetector:
        if y is None:
            raise ValueError("SupervisedBaselineDetector requires binary labels y during fit().")
        unique_classes = np.unique(y)
        if len(unique_classes) < 2:
            raise ValueError(
                f"Supervised training requires both Normal (0) and Anomaly (1) examples; "
                f"found classes {unique_classes.tolist()}."
            )

        n_pos = max(int((y == 1).sum()), 1)
        n_neg = max(int((y == 0).sum()), 1)
        scale_pos_weight = float(n_neg / n_pos)

        X_fit = np.asarray(X, dtype=np.float32) if "xgboost" in self.algorithm else X
        model, device = _create_supervised_model(
            self.algorithm, self.random_state, scale_pos_weight, n_pos=n_pos
        )

        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                model.fit(X_fit, y)
            self.model = model
            self.actual_device_ = device
        except Exception as exc:  # noqa: BLE001
            if self.algorithm == "xgboost_gpu":
                warnings.warn(
                    f"CUDA GPU training failed ({exc}); falling back to CPU histogram mode.",
                    RuntimeWarning,
                    stacklevel=2,
                )
                model_cpu, _ = _create_supervised_model(
                    "xgboost_cpu", self.random_state, scale_pos_weight
                )
                model_cpu.fit(X_fit, y)
                self.model = model_cpu
                self.actual_device_ = "cpu_fallback"
            else:
                raise

        train_scores = self.score_samples(X_fit)
        self.train_score_mean_ = float(np.mean(train_scores))
        self.train_score_std_ = float(max(np.std(train_scores), 1e-6))
        return self

    def score_samples(self, X: np.ndarray) -> np.ndarray:
        """Return uncalibrated positive-class model score in [0, 1]."""
        if X.shape[0] == 0:
            return np.empty(0, dtype=np.float64)
        X_in = np.asarray(X, dtype=np.float32) if "xgboost" in self.algorithm else X
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return self.model.predict_proba(X_in)[:, 1].astype(np.float64)

    def get_thresholds(self) -> dict[str, float]:
        return {
            "suspicious_threshold": self.suspicious_threshold_,
            "anomaly_threshold": self.anomaly_threshold_,
            "train_score_mean": self.train_score_mean_,
            "train_score_std": self.train_score_std_,
        }

    def explain_instance(
        self,
        x_row: np.ndarray,
        raw_numeric_row: np.ndarray,
        feature_extractor: LogFeatureExtractor,
        base_score: float,
        top_k: int = 4,
    ) -> list[dict[str, Any]]:
        """Explain supervised predictions via linear coefs, importances, or perturbation."""
        feature_names = feature_extractor.feature_names_
        num_count = _numeric_count(feature_extractor)

        if self.algorithm == "logistic_regression":
            contributions = self.model.coef_[0] * x_row
        elif hasattr(self.model, "feature_importances_"):
            if self._scaled_medians is None:
                self._scaled_medians = feature_extractor.get_scaled_medians()
            importances = np.asarray(self.model.feature_importances_, dtype=np.float64)
            contributions = importances * np.abs(x_row - self._scaled_medians)
        else:
            # HistGradientBoosting does not expose feature_importances_; use perturbation.
            if self._scaled_medians is None:
                self._scaled_medians = feature_extractor.get_scaled_medians()
            return _perturbation_explain(
                detector=self,
                x_row=x_row,
                raw_numeric_row=raw_numeric_row,
                feature_extractor=feature_extractor,
                base_score=base_score,
                scaled_medians=self._scaled_medians,
                top_k=top_k,
            )

        ranked_idx = np.argsort(contributions)[::-1]
        drivers: list[dict[str, Any]] = []
        for feat_i in ranked_idx:
            score_val = float(contributions[feat_i])
            if score_val <= 0:
                continue
            raw_name = feature_names[int(feat_i)]
            entry: dict[str, Any] = {
                "feature": raw_name,
                "label": _friendly_feature_name(raw_name),
                "score_impact": round(score_val, 5),
            }
            if feat_i < num_count:
                train_mean = float(feature_extractor.numeric_train_mean_[feat_i])
                train_std = float(feature_extractor.numeric_train_std_[feat_i])
                observed = float(raw_numeric_row[feat_i])
                z_score = (observed - train_mean) / train_std if train_std > 1e-9 else 0.0
                entry["observed_value"] = round(observed, 4)
                entry["train_mean"] = round(train_mean, 4)
                entry["z_score"] = round(float(z_score), 2)
            else:
                entry["tfidf_weight"] = round(float(x_row[feat_i]), 4)
            drivers.append(entry)
            if len(drivers) >= top_k:
                break
        return drivers


def _format_explanation(
    predicted_label: str,
    drivers: list[dict[str, Any]],
    model_name: str,
) -> str:
    """Build a concise, beginner-friendly natural-language explanation from ML drivers."""
    if predicted_label == "Normal":
        return "Event pattern aligns with the training baseline."
    if not drivers:
        return f"Flagged as {predicted_label} by {model_name} based on combined feature distribution."

    parts: list[str] = []
    for driver in drivers[:3]:
        label = driver["label"]
        if "observed_value" in driver and "train_mean" in driver:
            parts.append(
                f"{label} ({driver['observed_value']:g} vs train avg {driver['train_mean']:g})"
            )
        else:
            parts.append(f"{label} (weight {driver.get('tfidf_weight', 0.0):.2f})")

    prefix = "Flagged due to" if predicted_label == "Anomaly" else "Borderline deviation in"
    return f"{prefix}: " + "; ".join(parts) + "."


def _compute_confidence_indicator(
    score: float, anomaly_threshold: float, score_std: float
) -> str:
    """Heuristic confidence tier derived from distance to the decision threshold."""
    margin = abs(score - anomaly_threshold) / max(score_std, 1e-6)
    if margin >= 1.5:
        return "High"
    if margin >= 0.5:
        return "Medium"
    return "Low"


def _compute_severity_estimate(
    predicted_label: str,
    score: float,
    anomaly_threshold: float,
    score_std: float,
    error_count: int,
    warn_count: int,
    fault_keyword_count: int,
) -> str:
    """Estimate operational severity from anomaly tier and log fault context."""
    if predicted_label == "Normal":
        return "Low"
    if predicted_label == "Suspicious":
        if error_count > 0 or fault_keyword_count >= 2:
            return "High"
        return "Medium"

    margin = (score - anomaly_threshold) / max(score_std, 1e-6)
    if margin >= 1.5 or error_count > 0 or fault_keyword_count >= 2:
        return "Critical"
    if margin >= 0.5 or warn_count > 0 or fault_keyword_count >= 1:
        return "High"
    return "Medium"


class DetectionEngine:
    """End-to-end anomaly detection bundle containing feature extractor, detector, and metadata."""

    def __init__(
        self,
        feature_extractor: LogFeatureExtractor,
        detector: BaseAnomalyDetector,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.feature_extractor = feature_extractor
        self.detector = detector
        self.metadata = metadata or {}

    def set_thresholds(self, suspicious_threshold: float, anomaly_threshold: float) -> None:
        """Update detector and metadata thresholds consistently."""
        self.detector.set_thresholds(suspicious_threshold, anomaly_threshold)
        self.metadata["thresholds"] = self.detector.get_thresholds()

    @classmethod
    def fit_from_sessions(
        cls,
        train_sessions_df: pd.DataFrame,
        detector: BaseAnomalyDetector,
        tfidf_template_max_features: int = 80,
        tfidf_text_max_features: int = 50,
        rare_template_threshold: float = 0.01,
        feature_mode: str = "v1_baseline",
        extra_metadata: dict[str, Any] | None = None,
    ) -> DetectionEngine:
        """Fit feature extractor and detector strictly on training sessions."""
        extractor = LogFeatureExtractor(
            tfidf_template_max_features=tfidf_template_max_features,
            tfidf_text_max_features=tfidf_text_max_features,
            rare_template_threshold=rare_template_threshold,
            feature_mode=feature_mode,
        )
        X_train, _ = extractor.fit_transform(train_sessions_df)

        y_train: np.ndarray | None = None
        if detector.is_supervised:
            if "ground_truth_label" not in train_sessions_df.columns:
                raise ValueError(
                    "Supervised detector requires a 'ground_truth_label' column in training data."
                )
            labeled_mask = train_sessions_df["ground_truth_label"].isin(["Normal", "Anomaly"])
            if not labeled_mask.all():
                X_train = X_train[labeled_mask.to_numpy()]
                y_series = train_sessions_df.loc[labeled_mask, "ground_truth_label"]
            else:
                y_series = train_sessions_df["ground_truth_label"]
            y_train = (y_series == "Anomaly").astype(int).to_numpy()

        detector.fit(X_train, y_train)

        metadata = {
            "model_name": detector.name,
            "is_supervised": detector.is_supervised,
            "feature_mode": feature_mode,
            "trained_at_utc": datetime.now(timezone.utc).isoformat(),
            "train_session_count": int(len(train_sessions_df)),
            "feature_count": int(len(extractor.feature_names_)),
            "thresholds": detector.get_thresholds(),
            "score_note": "Anomaly scores are uncalibrated model scores, not probabilities.",
        }
        if extra_metadata:
            metadata.update(extra_metadata)

        return cls(feature_extractor=extractor, detector=detector, metadata=metadata)

    def predict_sessions(
        self, sessions_df: pd.DataFrame, explain_all: bool = False
    ) -> list[dict[str, Any]]:
        """Run anomaly detection on a session DataFrame and return structured predictions."""
        if sessions_df.empty:
            return []

        X, raw_numeric = self.feature_extractor.transform(sessions_df)
        scores = self.detector.score_samples(X)
        thresholds = self.detector.get_thresholds()
        susp_thr = thresholds["suspicious_threshold"]
        anom_thr = thresholds["anomaly_threshold"]
        score_std = thresholds["train_score_std"]

        has_gt = "ground_truth_label" in sessions_df.columns
        records: list[dict[str, Any]] = []

        for idx in range(len(sessions_df)):
            row = sessions_df.iloc[idx]
            score = float(scores[idx])

            if score >= anom_thr:
                predicted_label = "Anomaly"
                binary_prediction = "Anomaly"
            elif score >= susp_thr:
                predicted_label = "Suspicious"
                binary_prediction = "Normal"
            else:
                predicted_label = "Normal"
                binary_prediction = "Normal"

            confidence_indicator = _compute_confidence_indicator(score, anom_thr, score_std)
            severity_estimate = _compute_severity_estimate(
                predicted_label=predicted_label,
                score=score,
                anomaly_threshold=anom_thr,
                score_std=score_std,
                error_count=int(row.get("error_count", 0) or 0),
                warn_count=int(row.get("warn_count", 0) or 0),
                fault_keyword_count=int(row.get("fault_keyword_count", 0) or 0),
            )

            should_explain = explain_all or predicted_label != "Normal"
            drivers = (
                self.detector.explain_instance(
                    x_row=X[idx],
                    raw_numeric_row=raw_numeric[idx],
                    feature_extractor=self.feature_extractor,
                    base_score=score,
                )
                if should_explain
                else []
            )
            explanation = _format_explanation(predicted_label, drivers, self.detector.name)

            first_ts = row.get("first_timestamp")
            last_ts = row.get("last_timestamp")
            gt_val = row.get("ground_truth_label") if has_gt else None
            if pd.isna(gt_val):
                gt_val = None

            records.append(
                {
                    "entity_id": str(row["entity_id"]),
                    "session_mode": str(row.get("session_mode", "unknown")),
                    "first_timestamp": str(first_ts) if pd.notna(first_ts) else None,
                    "last_timestamp": str(last_ts) if pd.notna(last_ts) else None,
                    "event_count": int(row.get("event_count", 0) or 0),
                    "ground_truth_label": gt_val,
                    "predicted_label": predicted_label,
                    "binary_prediction": binary_prediction,
                    "anomaly_score": round(score, 6),
                    "confidence_indicator": confidence_indicator,
                    "severity_estimate": severity_estimate,
                    "explanation": explanation,
                    "top_features": drivers,
                    "sample_messages": str(row.get("sample_messages", "")),
                }
            )

        return records

    def predict_dataframe(
        self, sessions_df: pd.DataFrame, explain_all: bool = False
    ) -> pd.DataFrame:
        """Return predictions as a tidy pandas DataFrame."""
        records = self.predict_sessions(sessions_df, explain_all=explain_all)
        if not records:
            return pd.DataFrame(
                columns=[
                    "entity_id",
                    "session_mode",
                    "first_timestamp",
                    "last_timestamp",
                    "event_count",
                    "ground_truth_label",
                    "predicted_label",
                    "binary_prediction",
                    "anomaly_score",
                    "confidence_indicator",
                    "severity_estimate",
                    "explanation",
                    "top_features",
                    "sample_messages",
                ]
            )
        return pd.DataFrame(records)

    def save(self, path: Path | str) -> Path:
        """Persist the full DetectionEngine bundle using joblib."""
        output_path = Path(path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "feature_extractor": self.feature_extractor,
            "detector": self.detector,
            "metadata": self.metadata,
        }
        joblib.dump(payload, output_path)
        return output_path

    @classmethod
    def load(cls, path: Path | str) -> DetectionEngine:
        """Load a previously saved DetectionEngine bundle."""
        model_path = Path(path)
        if not model_path.exists():
            raise FileNotFoundError(f"Trained model file not found: {model_path}")
        payload = joblib.load(model_path)
        return cls(
            feature_extractor=payload["feature_extractor"],
            detector=payload["detector"],
            metadata=payload.get("metadata", {}),
        )
