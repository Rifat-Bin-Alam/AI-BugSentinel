"""Leak-free feature extraction combining behavioral metrics and TF-IDF representations."""

from __future__ import annotations

import math
from collections import Counter

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import StandardScaler

BASE_NUMERIC_FEATURES: list[str] = [
    "event_count",
    "unique_template_count",
    "unique_component_count",
    "unique_pid_count",
    "duration_seconds",
    "events_per_second",
    "mean_inter_event_seconds",
    "max_inter_event_seconds",
    "mean_message_length",
    "max_message_length",
    "std_message_length",
    "mean_token_count",
    "mean_numeric_token_count",
    "warn_count",
    "error_count",
    "warn_ratio",
    "error_ratio",
    "fault_keyword_count",
    "fault_keyword_ratio",
    "template_entropy",
]

RARITY_FEATURES: list[str] = [
    "rare_template_ratio",
    "unseen_template_count",
    "mean_template_rarity",
]

NUMERIC_FEATURE_NAMES: list[str] = BASE_NUMERIC_FEATURES + RARITY_FEATURES


class LogFeatureExtractor:
    """Transform session DataFrames into ML feature matrices without test leakage.

    All statistics (template frequencies, scaler mean/std, TF-IDF vocabularies and IDF
    weights) are learned strictly during ``fit()`` on the training split.
    """

    def __init__(
        self,
        tfidf_template_max_features: int = 80,
        tfidf_text_max_features: int = 50,
        rare_template_threshold: float = 0.01,
    ) -> None:
        self.tfidf_template_max_features = tfidf_template_max_features
        self.tfidf_text_max_features = tfidf_text_max_features
        self.rare_template_threshold = rare_template_threshold

        self.scaler_ = StandardScaler()
        self.template_vectorizer_: TfidfVectorizer | None = None
        self.text_vectorizer_: TfidfVectorizer | None = None

        self.template_freq_: dict[str, float] = {}
        self.min_train_prob_: float = 1e-6
        self.feature_names_: list[str] = []
        self.numeric_train_mean_: np.ndarray = np.array([])
        self.numeric_train_std_: np.ndarray = np.array([])
        self.numeric_train_median_: np.ndarray = np.array([])
        self.is_fitted_: bool = False

    def _compute_rarity_features(self, sequences: list[str]) -> np.ndarray:
        """Compute training-relative template rarity statistics for each session."""
        rows: list[list[float]] = []
        for seq in sequences:
            tokens = [tok for tok in seq.split() if tok]
            if not tokens:
                rows.append([0.0, 0.0, 0.0])
                continue

            rare_count = 0
            unseen_count = 0
            rarities: list[float] = []
            for tok in tokens:
                prob = self.template_freq_.get(tok, 0.0)
                if prob == 0.0:
                    unseen_count += 1
                    rare_count += 1
                    rarities.append(-math.log(self.min_train_prob_))
                else:
                    if prob < self.rare_template_threshold:
                        rare_count += 1
                    rarities.append(-math.log(max(prob, self.min_train_prob_)))

            rows.append(
                [
                    float(rare_count / len(tokens)),
                    float(unseen_count),
                    float(np.mean(rarities)),
                ]
            )
        return np.asarray(rows, dtype=np.float64)

    def _extract_raw_numeric(self, sessions_df: pd.DataFrame) -> np.ndarray:
        """Assemble unscaled numeric features (base behavioral + training-relative rarity)."""
        base_cols = []
        for col in BASE_NUMERIC_FEATURES:
            if col in sessions_df.columns:
                values = pd.to_numeric(sessions_df[col], errors="coerce").fillna(0.0).to_numpy()
            else:
                values = np.zeros(len(sessions_df), dtype=np.float64)
            base_cols.append(values.astype(np.float64))

        base_matrix = np.column_stack(base_cols) if base_cols else np.empty((len(sessions_df), 0))
        sequences = (
            sessions_df["template_id_sequence"].fillna("").astype(str).tolist()
            if "template_id_sequence" in sessions_df.columns
            else [""] * len(sessions_df)
        )
        rarity_matrix = self._compute_rarity_features(sequences)
        combined = np.hstack([base_matrix, rarity_matrix])
        return np.nan_to_num(combined, nan=0.0, posinf=0.0, neginf=0.0)

    def fit(self, sessions_df: pd.DataFrame) -> LogFeatureExtractor:
        """Fit all feature transformers strictly on training sessions."""
        if sessions_df.empty:
            raise ValueError("Cannot fit LogFeatureExtractor on an empty DataFrame.")

        sequences = (
            sessions_df["template_id_sequence"].fillna("").astype(str).tolist()
            if "template_id_sequence" in sessions_df.columns
            else [""] * len(sessions_df)
        )
        corpus_texts = (
            sessions_df["template_text_corpus"].fillna("").astype(str).tolist()
            if "template_text_corpus" in sessions_df.columns
            else [""] * len(sessions_df)
        )

        # Learn training-only template frequencies.
        counter: Counter[str] = Counter()
        for seq in sequences:
            counter.update(tok for tok in seq.split() if tok)
        total_events = max(sum(counter.values()), 1)
        self.template_freq_ = {tpl: count / total_events for tpl, count in counter.items()}
        self.min_train_prob_ = 1.0 / (total_events + 1.0)

        # Fit StandardScaler on numeric behavioral + rarity features.
        raw_numeric = self._extract_raw_numeric(sessions_df)
        self.numeric_train_mean_ = np.mean(raw_numeric, axis=0)
        self.numeric_train_std_ = np.std(raw_numeric, axis=0)
        self.numeric_train_median_ = np.median(raw_numeric, axis=0)
        self.scaler_.fit(raw_numeric)

        # Fit TF-IDF on event template ID sequences (unigrams + bigrams).
        tpl_feature_names: list[str] = []
        if any(seq.strip() for seq in sequences) and self.tfidf_template_max_features > 0:
            self.template_vectorizer_ = TfidfVectorizer(
                ngram_range=(1, 2),
                max_features=self.tfidf_template_max_features,
                sublinear_tf=True,
                token_pattern=r"(?u)\b\w+\b",
                lowercase=False,
            )
            try:
                self.template_vectorizer_.fit(sequences)
                tpl_feature_names = [
                    f"tpl_tfidf:{name}" for name in self.template_vectorizer_.get_feature_names_out()
                ]
            except ValueError:
                self.template_vectorizer_ = None

        # Fit TF-IDF on normalized template text corpus.
        text_feature_names: list[str] = []
        if any(txt.strip() for txt in corpus_texts) and self.tfidf_text_max_features > 0:
            self.text_vectorizer_ = TfidfVectorizer(
                ngram_range=(1, 2),
                max_features=self.tfidf_text_max_features,
                sublinear_tf=True,
                token_pattern=r"(?u)\b[a-zA-Z_]{2,}\b",
                lowercase=True,
            )
            try:
                self.text_vectorizer_.fit(corpus_texts)
                text_feature_names = [
                    f"txt_tfidf:{name}" for name in self.text_vectorizer_.get_feature_names_out()
                ]
            except ValueError:
                self.text_vectorizer_ = None

        self.feature_names_ = list(NUMERIC_FEATURE_NAMES) + tpl_feature_names + text_feature_names
        self.is_fitted_ = True
        return self

    def transform(self, sessions_df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        """Transform sessions into (scaled_feature_matrix, raw_numeric_matrix)."""
        if not self.is_fitted_:
            raise RuntimeError("LogFeatureExtractor must be fitted before calling transform().")

        if sessions_df.empty:
            return (
                np.empty((0, len(self.feature_names_)), dtype=np.float64),
                np.empty((0, len(NUMERIC_FEATURE_NAMES)), dtype=np.float64),
            )

        raw_numeric = self._extract_raw_numeric(sessions_df)
        scaled_numeric = self.scaler_.transform(raw_numeric)
        blocks: list[np.ndarray] = [scaled_numeric]

        sequences = (
            sessions_df["template_id_sequence"].fillna("").astype(str).tolist()
            if "template_id_sequence" in sessions_df.columns
            else [""] * len(sessions_df)
        )
        corpus_texts = (
            sessions_df["template_text_corpus"].fillna("").astype(str).tolist()
            if "template_text_corpus" in sessions_df.columns
            else [""] * len(sessions_df)
        )

        if self.template_vectorizer_ is not None:
            blocks.append(self.template_vectorizer_.transform(sequences).toarray())
        if self.text_vectorizer_ is not None:
            blocks.append(self.text_vectorizer_.transform(corpus_texts).toarray())

        matrix = np.hstack(blocks).astype(np.float64)
        matrix = np.nan_to_num(matrix, nan=0.0, posinf=0.0, neginf=0.0)
        return matrix, raw_numeric

    def fit_transform(self, sessions_df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        """Fit on training sessions and return the transformed matrices."""
        self.fit(sessions_df)
        return self.transform(sessions_df)

    def get_scaled_medians(self) -> np.ndarray:
        """Return training median values in scaled feature space (0 for TF-IDF terms)."""
        if not self.is_fitted_:
            raise RuntimeError("LogFeatureExtractor is not fitted.")
        scaled_median_num = self.scaler_.transform(self.numeric_train_median_.reshape(1, -1))[0]
        full = np.zeros(len(self.feature_names_), dtype=np.float64)
        full[: len(NUMERIC_FEATURE_NAMES)] = scaled_median_num
        return full
