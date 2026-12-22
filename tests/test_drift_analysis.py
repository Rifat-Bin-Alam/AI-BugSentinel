"""Unit tests for bugsentinel.drift_analysis."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from bugsentinel.drift_analysis import (
    analyze_temporal_drift,
    compute_psi,
    export_drift_report,
    plot_temporal_drift,
)


def test_compute_psi_detects_shift():
    rng = np.random.default_rng(42)
    base = rng.normal(loc=19.0, scale=1.0, size=500)
    same = rng.normal(loc=19.0, scale=1.0, size=500)
    shifted = rng.normal(loc=13.0, scale=1.0, size=500)

    assert compute_psi(base, same) < 0.10
    assert compute_psi(base, shifted) > 0.25


def test_analyze_export_and_plot_drift(synthetic_sessions_df: pd.DataFrame, tmp_path: Path):
    train_df = synthetic_sessions_df.iloc[:24].copy()
    val_df = synthetic_sessions_df.iloc[24:32].copy()
    test_df = synthetic_sessions_df.iloc[32:].copy()
    # Inject artificial shift in test_df event_count.
    test_df["event_count"] = test_df["event_count"] + 15

    report = analyze_temporal_drift(train_df, val_df, test_df)
    assert len(report["phases"]) == 3
    assert len(report["top_drifted_features"]) > 0

    j_path, m_path = export_drift_report(report, tmp_path / "drift.json", tmp_path / "drift.md")
    p_path = plot_temporal_drift(report, tmp_path / "drift.png")
    assert j_path.exists() and m_path.exists() and p_path.exists()
