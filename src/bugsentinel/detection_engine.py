"""Modular ML anomaly detection engine with model-based explanations and persistence."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.linear_model import LogisticRegression

from bugsentinel.feature_engineering import NUMERIC_FEATURE_NAMES, LogFeatureExtractor

HUMAN_FEATURE_LABELS: dict[str, str] = {
    "event_count": "total events in session",
    "unique_template_count": "unique event templates",
    "unique_component_count": "distinct log components",
    "unique_pid_count": "distinct process/thread IDs",
    "duration_seconds": "session duration (s)",
    "events_per_second": "event rate (events/s)",
    "mean_inter_event_seconds": "avg gap between events (s)",
    "max_inter_event_seconds": "max gap between events (s)",
    "mean_message_length": "avg message length",
    "max_message_length": "max message length",
    "std_message_length": "message length variance",
    "mean_token_count": "avg tokens per message",
    "mean_numeric_token_count": "avg numeric tokens",
    "warn_count": "WARNING event count",
    "error_count": "ERROR/CRITICAL event count",
    "warn_ratio": "WARNING event ratio",
    "error_ratio": "ERROR/CRITICAL event ratio",
    "fault_keyword_count": "fault keyword occurrences",
    "fault_keyword_ratio": "fault keyword ratio",
    "template_entropy": "event template entropy",
    "rare_template_ratio": "rare/unseen template ratio",
    "unseen_template_count": "unseen templates (vs train)",
    "mean_template_rarity": "avg template rarity (-log p)",
}


def _friendly_feature_name(raw_name: str) -> str:
    if raw_name in HUMAN_FEATURE_LABELS:
        return HUMAN_FEATURE_LABELS[raw_name]
    if raw_name.startswith("tpl_tfidf:"):
        token = raw_name.split(":", 1)[1]
        return f"template pattern '{token}'"
    if raw_name.startswith("txt_tfidf:"):
        token = raw_name.split(":", 1)[1]
        return f"log term '{token}'"
    return raw_name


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
        random_state: int = 42,
        suspicious_quantile: float = 0.94,
        anomaly_quantile: float = 0.97,
    ) -> None:
        self.name = "isolation_forest"
        self.is_supervised = False
        self.n_estimators = n_estimators
        self.random_state = random_state
        self.suspicious_quantile = suspicious_quantile
        self.anomaly_quantile = anomaly_quantile

        self.model = IsolationForest(
            n_estimators=n_estimators,
            contamination="auto",
            random_state=random_state,
            n_jobs=-1,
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
        """Explain an anomaly score via single-feature perturbation against training medians.

        Candidate features (most-deviated numeric features + strongest active TF-IDF terms)
        are individually replaced with their training baseline value and re-scored by the
        trained Isolation Forest. Positive score_impact indicates that the feature pushed
        this session toward a more anomalous score.
        """
        if self._scaled_medians is None:
            self._scaled_medians = feature_extractor.get_scaled_medians()

        feature_names = feature_extractor.feature_names_
        num_count = len(NUMERIC_FEATURE_NAMES)

        # Select top candidate deviated numeric features and active TF-IDF features.
        num_deviations = np.abs(x_row[:num_count] - self._scaled_medians[:num_count])
        top_num_idx = np.argsort(num_deviations)[::-1][:10].tolist()

        candidate_indices = [idx for idx in top_num_idx if num_deviations[idx] > 1e-6]
        if x_row.shape[0] > num_count:
            tfidf_vals = x_row[num_count:]
            top_tfidf_local = np.argsort(tfidf_vals)[::-1][:6]
            for local_idx in top_tfidf_local:
                if tfidf_vals[local_idx] > 0.05:
                    candidate_indices.append(num_count + int(local_idx))

        if not candidate_indices:
            return []

        perturbed_batch = np.tile(x_row, (len(candidate_indices), 1))
        for row_i, feat_i in enumerate(candidate_indices):
            perturbed_batch[row_i, feat_i] = self._scaled_medians[feat_i]

        perturbed_scores = self.score_samples(perturbed_batch)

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

        # Prefer features whose perturbation reduced the anomaly score; fall back to largest |z|.
        positive = [d for d in drivers if d["score_impact"] > 0]
        if positive:
            positive.sort(key=lambda d: d["score_impact"], reverse=True)
            return positive[:top_k]

        drivers.sort(
            key=lambda d: abs(d.get("z_score", d.get("tfidf_weight", 0.0))),
            reverse=True,
        )
        return drivers[:top_k]


class SupervisedBaselineDetector(BaseAnomalyDetector):
    """Supervised baseline detector (Logistic Regression or Random Forest) when labels exist."""

    def __init__(
        self,
        algorithm: str = "logistic_regression",
        random_state: int = 42,
        suspicious_threshold: float = 0.30,
        anomaly_threshold: float = 0.50,
    ) -> None:
        if algorithm not in {"logistic_regression", "random_forest"}:
            raise ValueError(
                f"Unsupported supervised algorithm '{algorithm}'. "
                "Use 'logistic_regression' or 'random_forest'."
            )
        self.name = f"supervised_{algorithm}"
        self.algorithm = algorithm
        self.is_supervised = True
        self.random_state = random_state
        self.suspicious_threshold_ = float(suspicious_threshold)
        self.anomaly_threshold_ = float(anomaly_threshold)
        self.train_score_mean_: float = 0.0
        self.train_score_std_: float = 1.0

        if algorithm == "logistic_regression":
            self.model: Any = LogisticRegression(
                class_weight="balanced",
                max_iter=1000,
                random_state=random_state,
            )
        else:
            self.model = RandomForestClassifier(
                n_estimators=200,
                class_weight="balanced",
                random_state=random_state,
                n_jobs=-1,
            )

    def fit(self, X: np.ndarray, y: np.ndarray | None = None) -> SupervisedBaselineDetector:
        if y is None:
            raise ValueError("SupervisedBaselineDetector requires binary labels y during fit().")
        unique_classes = np.unique(y)
        if len(unique_classes) < 2:
            raise ValueError(
                f"Supervised training requires both Normal (0) and Anomaly (1) examples; "
                f"found classes {unique_classes.tolist()}."
            )
        self.model.fit(X, y)
        train_scores = self.score_samples(X)
        self.train_score_mean_ = float(np.mean(train_scores))
        self.train_score_std_ = float(max(np.std(train_scores), 1e-6))
        return self

    def score_samples(self, X: np.ndarray) -> np.ndarray:
        """Return uncalibrated positive-class model score in [0, 1]."""
        if X.shape[0] == 0:
            return np.empty(0, dtype=np.float64)
        return self.model.predict_proba(X)[:, 1].astype(np.float64)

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
        """Explain supervised predictions via linear contributions or feature importances."""
        feature_names = feature_extractor.feature_names_
        num_count = len(NUMERIC_FEATURE_NAMES)

        if self.algorithm == "logistic_regression":
            contributions = self.model.coef_[0] * x_row
        else:
            contributions = self.model.feature_importances_ * np.abs(x_row)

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

    @classmethod
    def fit_from_sessions(
        cls,
        train_sessions_df: pd.DataFrame,
        detector: BaseAnomalyDetector,
        tfidf_template_max_features: int = 80,
        tfidf_text_max_features: int = 50,
        rare_template_threshold: float = 0.01,
        extra_metadata: dict[str, Any] | None = None,
    ) -> DetectionEngine:
        """Fit feature extractor and detector strictly on training sessions."""
        extractor = LogFeatureExtractor(
            tfidf_template_max_features=tfidf_template_max_features,
            tfidf_text_max_features=tfidf_text_max_features,
            rare_template_threshold=rare_template_threshold,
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
