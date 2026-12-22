"""Leak-free feature extraction supporting v1 baseline and v2 enhanced log features."""

from __future__ import annotations

import math
from collections import Counter

import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.feature_extraction.text import CountVectorizer, TfidfVectorizer
from sklearn.preprocessing import StandardScaler

BASE_NUMERIC_FEATURES_V1: list[str] = [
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

EXTRA_BEHAVIORAL_FEATURES_V2: list[str] = [
    "unique_template_ratio",
    "level_diversity",
    "peak_events_per_10s",
    "min_message_length",
    "message_length_range",
    "repeated_fault_count",
    "consecutive_repeat_count",
    "consecutive_repeat_ratio",
    "dominant_template_ratio",
    "component_entropy",
    "dominant_component_ratio",
]

RARITY_FEATURES_V1: list[str] = [
    "rare_template_ratio",
    "unseen_template_count",
    "mean_template_rarity",
]

EXTRA_RARITY_FEATURES_V2: list[str] = [
    "first_template_rarity",
    "last_template_rarity",
    "mean_bigram_rarity",
    "unseen_bigram_count",
    "unseen_bigram_ratio",
]

# Kept for backwards compatibility with Phase 1 tests/imports.
BASE_NUMERIC_FEATURES = BASE_NUMERIC_FEATURES_V1
RARITY_FEATURES = RARITY_FEATURES_V1
NUMERIC_FEATURE_NAMES: list[str] = BASE_NUMERIC_FEATURES_V1 + RARITY_FEATURES_V1


class LogFeatureExtractor:
    """Transform session DataFrames into ML feature matrices without test leakage.

    Supports two reproducible configurations:
    - ``v1_baseline``: original Phase 1 features (20 behavioral + 3 rarity + TF-IDF).
    - ``v2_enhanced``: 31 behavioral + 8 unigram/bigram/boundary rarity + exact
      event template counts & ratios + TF-IDF unigram/bigram matrices.
    """

    def __init__(
        self,
        tfidf_template_max_features: int = 80,
        tfidf_text_max_features: int = 50,
        rare_template_threshold: float = 0.01,
        feature_mode: str = "v1_baseline",
    ) -> None:
        if feature_mode not in {"v1_baseline", "v2_enhanced"}:
            raise ValueError(
                f"Unsupported feature_mode '{feature_mode}'. Use 'v1_baseline' or 'v2_enhanced'."
            )
        self.tfidf_template_max_features = tfidf_template_max_features
        self.tfidf_text_max_features = tfidf_text_max_features
        self.rare_template_threshold = rare_template_threshold
        self.feature_mode = feature_mode

        self.scaler_ = StandardScaler()
        self.count_vectorizer_: CountVectorizer | None = None
        self.template_vectorizer_: TfidfVectorizer | None = None
        self.text_vectorizer_: TfidfVectorizer | None = None

        self.template_freq_: dict[str, float] = {}
        self.bigram_freq_: dict[str, float] = {}
        self.min_train_prob_: float = 1e-6
        self.min_train_bigram_prob_: float = 1e-6
        self.base_feature_names_: list[str] = []
        self.numeric_feature_names_: list[str] = []
        self.feature_names_: list[str] = []
        self.numeric_train_mean_: np.ndarray = np.array([])
        self.numeric_train_std_: np.ndarray = np.array([])
        self.numeric_train_median_: np.ndarray = np.array([])
        self.is_fitted_: bool = False

    def _compute_rarity_features(self, sequences: list[str]) -> np.ndarray:
        """Compute training-relative template unigram (and v2 bigram/boundary) rarity features."""
        is_v2 = self.feature_mode == "v2_enhanced"
        rows: list[list[float]] = []

        for seq in sequences:
            tokens = [tok for tok in seq.split() if tok]
            if not tokens:
                rows.append([0.0] * (8 if is_v2 else 3))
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

            base_vals = [
                float(rare_count / len(tokens)),
                float(unseen_count),
                float(np.mean(rarities)),
            ]
            if not is_v2:
                rows.append(base_vals)
                continue

            first_rarity = rarities[0]
            last_rarity = rarities[-1]
            if len(tokens) >= 2:
                unseen_bigrams = 0
                bg_rarities: list[float] = []
                for i in range(len(tokens) - 1):
                    bg = f"{tokens[i]}_{tokens[i + 1]}"
                    bg_prob = self.bigram_freq_.get(bg, 0.0)
                    if bg_prob == 0.0:
                        unseen_bigrams += 1
                        bg_rarities.append(-math.log(self.min_train_bigram_prob_))
                    else:
                        bg_rarities.append(-math.log(max(bg_prob, self.min_train_bigram_prob_)))
                mean_bg_rarity = float(np.mean(bg_rarities))
                unseen_bg_ratio = float(unseen_bigrams / len(bg_rarities))
            else:
                unseen_bigrams = 0
                mean_bg_rarity = 0.0
                unseen_bg_ratio = 0.0

            rows.append(
                base_vals
                + [
                    float(first_rarity),
                    float(last_rarity),
                    mean_bg_rarity,
                    float(unseen_bigrams),
                    unseen_bg_ratio,
                ]
            )
        return np.asarray(rows, dtype=np.float64)

    def _extract_raw_numeric(self, sessions_df: pd.DataFrame) -> np.ndarray:
        """Assemble unscaled numeric features (behavioral + training-relative rarity)."""
        base_cols = []
        for col in self.base_feature_names_:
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

        is_v2 = self.feature_mode == "v2_enhanced"
        self.base_feature_names_ = (
            list(BASE_NUMERIC_FEATURES_V1) + list(EXTRA_BEHAVIORAL_FEATURES_V2)
            if is_v2
            else list(BASE_NUMERIC_FEATURES_V1)
        )
        rarity_names = (
            list(RARITY_FEATURES_V1) + list(EXTRA_RARITY_FEATURES_V2)
            if is_v2
            else list(RARITY_FEATURES_V1)
        )
        self.numeric_feature_names_ = self.base_feature_names_ + rarity_names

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

        # Learn training-only template unigram & bigram frequencies.
        counter: Counter[str] = Counter()
        bg_counter: Counter[str] = Counter()
        for seq in sequences:
            toks = [tok for tok in seq.split() if tok]
            counter.update(toks)
            if is_v2 and len(toks) >= 2:
                bg_counter.update(f"{toks[i]}_{toks[i + 1]}" for i in range(len(toks) - 1))
        total_events = max(sum(counter.values()), 1)
        self.template_freq_ = {tpl: count / total_events for tpl, count in counter.items()}
        self.min_train_prob_ = 1.0 / (total_events + 1.0)
        total_bigrams = max(sum(bg_counter.values()), 1)
        self.bigram_freq_ = {bg: count / total_bigrams for bg, count in bg_counter.items()}
        self.min_train_bigram_prob_ = 1.0 / (total_bigrams + 1.0)

        # Fit StandardScaler on numeric behavioral + rarity features.
        raw_numeric = self._extract_raw_numeric(sessions_df)
        self.numeric_train_mean_ = np.mean(raw_numeric, axis=0)
        self.numeric_train_std_ = np.std(raw_numeric, axis=0)
        self.numeric_train_median_ = np.median(raw_numeric, axis=0)
        self.scaler_.fit(raw_numeric)

        # v2: exact template event occurrence counts + per-session ratios.
        count_feature_names: list[str] = []
        if is_v2 and any(seq.strip() for seq in sequences):
            self.count_vectorizer_ = CountVectorizer(
                token_pattern=r"(?u)\b\w+\b",
                lowercase=False,
            )
            try:
                self.count_vectorizer_.fit(sequences)
                vocab_names = list(self.count_vectorizer_.get_feature_names_out())
                count_feature_names = [f"tpl_count:{name}" for name in vocab_names] + [
                    f"tpl_ratio:{name}" for name in vocab_names
                ]
            except ValueError:
                self.count_vectorizer_ = None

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
                    f"tpl_tfidf:{name}"
                    for name in self.template_vectorizer_.get_feature_names_out()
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

        self.feature_names_ = (
            list(self.numeric_feature_names_)
            + count_feature_names
            + tpl_feature_names
            + text_feature_names
        )
        self.is_fitted_ = True
        return self

    def transform(
        self,
        sessions_df: pd.DataFrame,
        return_sparse: bool = False,
    ) -> tuple[np.ndarray | sparse.csr_matrix, np.ndarray]:
        """Transform sessions into (feature_matrix, raw_numeric_matrix)."""
        if not self.is_fitted_:
            raise RuntimeError("LogFeatureExtractor must be fitted before calling transform().")

        num_cols = len(self.numeric_feature_names_)
        if sessions_df.empty:
            empty_mat: np.ndarray | sparse.csr_matrix = (
                sparse.csr_matrix((0, len(self.feature_names_)), dtype=np.float32)
                if return_sparse
                else np.empty((0, len(self.feature_names_)), dtype=np.float64)
            )
            return empty_mat, np.empty((0, num_cols), dtype=np.float64)

        raw_numeric = self._extract_raw_numeric(sessions_df)
        scaled_numeric = self.scaler_.transform(raw_numeric)
        sparse_blocks: list[sparse.spmatrix] = [
            sparse.csr_matrix(scaled_numeric.astype(np.float32))
        ]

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

        if self.count_vectorizer_ is not None:
            counts_mat = self.count_vectorizer_.transform(sequences).astype(np.float32)
            row_sums = np.asarray(counts_mat.sum(axis=1)).ravel()
            inv_sums = np.where(row_sums > 0, 1.0 / np.maximum(row_sums, 1.0), 0.0).astype(
                np.float32
            )
            ratios_mat = sparse.diags(inv_sums) @ counts_mat
            sparse_blocks.append(counts_mat)
            sparse_blocks.append(ratios_mat)

        if self.template_vectorizer_ is not None:
            sparse_blocks.append(self.template_vectorizer_.transform(sequences).astype(np.float32))
        if self.text_vectorizer_ is not None:
            sparse_blocks.append(self.text_vectorizer_.transform(corpus_texts).astype(np.float32))

        combined_sparse = sparse.hstack(sparse_blocks, format="csr").astype(np.float32)
        if return_sparse:
            return combined_sparse, raw_numeric

        dense = combined_sparse.toarray().astype(np.float64)
        dense = np.nan_to_num(dense, nan=0.0, posinf=0.0, neginf=0.0)
        return dense, raw_numeric

    def fit_transform(
        self,
        sessions_df: pd.DataFrame,
        return_sparse: bool = False,
    ) -> tuple[np.ndarray | sparse.csr_matrix, np.ndarray]:
        """Fit on training sessions and return the transformed matrices."""
        self.fit(sessions_df)
        return self.transform(sessions_df, return_sparse=return_sparse)

    def get_scaled_medians(self) -> np.ndarray:
        """Return training median values in scaled feature space (0 for counts/TF-IDF)."""
        if not self.is_fitted_:
            raise RuntimeError("LogFeatureExtractor is not fitted.")
        scaled_median_num = self.scaler_.transform(self.numeric_train_median_.reshape(1, -1))[0]
        full = np.zeros(len(self.feature_names_), dtype=np.float64)
        full[: len(self.numeric_feature_names_)] = scaled_median_num
        return full
