"""Unit tests for bugsentinel.feature_engineering."""

from __future__ import annotations

import numpy as np
from scipy import sparse

from bugsentinel.feature_engineering import NUMERIC_FEATURE_NAMES, LogFeatureExtractor


def test_feature_extractor_fit_transform_shapes_and_no_nans(synthetic_sessions_df):
    train_df = synthetic_sessions_df.iloc[:25].copy()
    test_df = synthetic_sessions_df.iloc[25:].copy()

    extractor = LogFeatureExtractor(
        tfidf_template_max_features=30,
        tfidf_text_max_features=20,
        feature_mode="v1_baseline",
    )
    X_train, raw_train = extractor.fit_transform(train_df)
    X_test, raw_test = extractor.transform(test_df)

    assert X_train.shape[0] == len(train_df)
    assert X_test.shape[0] == len(test_df)
    assert X_train.shape[1] == X_test.shape[1] == len(extractor.feature_names_)
    assert raw_train.shape[1] == raw_test.shape[1] == len(NUMERIC_FEATURE_NAMES)
    assert np.isfinite(X_train).all()
    assert np.isfinite(X_test).all()


def test_unseen_template_counted_without_leakage(synthetic_sessions_df):
    train_df = synthetic_sessions_df.iloc[:20].copy()
    test_df = synthetic_sessions_df.iloc[20:22].copy()
    test_df.loc[test_df.index[0], "template_id_sequence"] = "E_TOTALLY_UNSEEN E5"

    extractor = LogFeatureExtractor(feature_mode="v1_baseline")
    extractor.fit(train_df)
    _, raw_test = extractor.transform(test_df)

    unseen_idx = NUMERIC_FEATURE_NAMES.index("unseen_template_count")
    assert raw_test[0, unseen_idx] == 1.0


def test_v2_enhanced_features_counts_bigrams_and_sparse(synthetic_sessions_df):
    train_df = synthetic_sessions_df.iloc[:25].copy()
    test_df = synthetic_sessions_df.iloc[25:].copy()
    test_df.loc[test_df.index[0], "template_id_sequence"] = "E_NEW_1 E_NEW_2"

    ext_v1 = LogFeatureExtractor(feature_mode="v1_baseline").fit(train_df)
    ext_v2 = LogFeatureExtractor(feature_mode="v2_enhanced").fit(train_df)

    assert len(ext_v2.feature_names_) > len(ext_v1.feature_names_)
    assert any(name.startswith("tpl_count:") for name in ext_v2.feature_names_)
    assert any(name.startswith("tpl_ratio:") for name in ext_v2.feature_names_)
    assert "unseen_bigram_count" in ext_v2.numeric_feature_names_

    X_sparse, raw_test = ext_v2.transform(test_df, return_sparse=True)
    assert sparse.issparse(X_sparse)
    assert X_sparse.shape == (len(test_df), len(ext_v2.feature_names_))

    unseen_bg_idx = ext_v2.numeric_feature_names_.index("unseen_bigram_count")
    assert raw_test[0, unseen_bg_idx] == 1.0
