"""Temporal drift analysis across workload phases and feature distributions."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

DEFAULT_DRIFT_FEATURES: list[str] = [
    "event_count",
    "unique_template_count",
    "unique_template_ratio",
    "unique_component_count",
    "unique_pid_count",
    "duration_seconds",
    "events_per_second",
    "peak_events_per_10s",
    "mean_inter_event_seconds",
    "max_inter_event_seconds",
    "mean_message_length",
    "std_message_length",
    "message_length_range",
    "mean_token_count",
    "mean_numeric_token_count",
    "warn_ratio",
    "error_ratio",
    "fault_keyword_ratio",
    "consecutive_repeat_ratio",
    "dominant_template_ratio",
    "component_entropy",
    "template_entropy",
]

_E21_RE = re.compile(r"\bE21\b")
_E23_RE = re.compile(r"\bE23\b")


def compute_psi(expected: np.ndarray, actual: np.ndarray, bins: int = 10) -> float:
    """Compute Population Stability Index (PSI) between expected (train) and actual (test).

    Rough interpretation:
    - PSI < 0.10: negligible drift
    - 0.10 <= PSI < 0.25: moderate drift
    - PSI >= 0.25: substantial / severe drift
    """
    exp = np.asarray(expected, dtype=np.float64)
    act = np.asarray(actual, dtype=np.float64)
    exp = exp[np.isfinite(exp)]
    act = act[np.isfinite(act)]
    if len(exp) == 0 or len(act) == 0:
        return 0.0

    quantiles = np.linspace(0.0, 1.0, bins + 1)
    edges = np.unique(np.quantile(exp, quantiles))
    if len(edges) < 2:
        return 0.0

    edges[0] = -np.inf
    edges[-1] = np.inf
    exp_counts, _ = np.histogram(exp, bins=edges)
    act_counts, _ = np.histogram(act, bins=edges)

    eps = 1e-6
    exp_pct = np.clip(exp_counts / max(len(exp), 1), eps, 1.0)
    act_pct = np.clip(act_counts / max(len(act), 1), eps, 1.0)
    return float(np.sum((act_pct - exp_pct) * np.log(act_pct / exp_pct)))


def _summarize_phase(df: pd.DataFrame, name: str) -> dict[str, Any]:
    if df.empty:
        return {"phase": name, "sessions": 0}
    has_gt = "ground_truth_label" in df.columns
    normal_df = df[df["ground_truth_label"] == "Normal"] if has_gt else df
    anom_df = df[df["ground_truth_label"] == "Anomaly"] if has_gt else pd.DataFrame()

    seq_norm = normal_df["template_id_sequence"].fillna("").astype(str)
    e21_rate = float(seq_norm.str.contains(_E21_RE).mean()) if len(seq_norm) else 0.0
    e23_rate = float(seq_norm.str.contains(_E23_RE).mean()) if len(seq_norm) else 0.0

    types: list[str] = []
    if "anomaly_type" in anom_df.columns and not anom_df.empty:
        types = sorted(
            {
                str(v).strip()
                for v in anom_df["anomaly_type"].dropna().tolist()
                if str(v).strip() != ""
            }
        )

    return {
        "phase": name,
        "sessions": int(len(df)),
        "normal_count": int(len(normal_df)),
        "anomaly_count": int(len(anom_df)),
        "anomaly_rate": round(float(len(anom_df) / max(len(df), 1)), 4),
        "normal_has_E21_rate": round(e21_rate, 4),
        "normal_has_E23_rate": round(e23_rate, 4),
        "normal_median_event_count": (
            round(float(normal_df["event_count"].median()), 2) if len(normal_df) else 0.0
        ),
        "normal_mean_event_count": (
            round(float(normal_df["event_count"].mean()), 2) if len(normal_df) else 0.0
        ),
        "anomaly_median_event_count": (
            round(float(anom_df["event_count"].median()), 2) if len(anom_df) else 0.0
        ),
        "normal_mean_duration_s": (
            round(float(normal_df["duration_seconds"].mean()), 2) if len(normal_df) else 0.0
        ),
        "time_start": str(df["first_timestamp"].min()) if "first_timestamp" in df else None,
        "time_end": str(df["last_timestamp"].max()) if "last_timestamp" in df else None,
        "unique_anomaly_types": types,
    }


def analyze_temporal_drift(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    block_meta_df: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Quantify lifecycle, anomaly-type, and feature-distribution drift across splits."""
    tr = train_df.copy()
    va = val_df.copy()
    te = test_df.copy()

    if block_meta_df is not None and not block_meta_df.empty:
        meta_cols = [c for c in ("entity_id", "decile", "anomaly_type") if c in block_meta_df.columns]
        meta_clean = block_meta_df[meta_cols].drop_duplicates(subset=["entity_id"])
        tr = tr.merge(meta_clean, on="entity_id", how="left")
        va = va.merge(meta_clean, on="entity_id", how="left")
        te = te.merge(meta_clean, on="entity_id", how="left")

    phases: list[dict[str, Any]] = [
        _summarize_phase(tr, "Train (Early+Trans)"),
        _summarize_phase(va, "Val (Mixed)"),
        _summarize_phase(te, "Holdout (Late)"),
    ]
    if "decile" in te.columns and te["decile"].notna().any():
        for dec_val in sorted(te["decile"].dropna().astype(int).unique()):
            sub = te[te["decile"].astype("Int64") == dec_val]
            phases.append(_summarize_phase(sub, f"Holdout Decile {dec_val}"))

    train_types = set(phases[0].get("unique_anomaly_types", []))
    holdout_types = set(phases[2].get("unique_anomaly_types", []))
    unseen_holdout_types = sorted(holdout_types - train_types)

    feature_shifts: list[dict[str, Any]] = []
    for col in DEFAULT_DRIFT_FEATURES:
        if col not in tr.columns or col not in te.columns:
            continue
        tr_vals = pd.to_numeric(tr[col], errors="coerce").dropna().to_numpy(dtype=np.float64)
        te_vals = pd.to_numeric(te[col], errors="coerce").dropna().to_numpy(dtype=np.float64)
        if len(tr_vals) == 0 or len(te_vals) == 0:
            continue
        psi = compute_psi(tr_vals, te_vals)
        tr_mean = float(np.mean(tr_vals))
        tr_std = float(np.std(tr_vals))
        te_mean = float(np.mean(te_vals))
        smd = (te_mean - tr_mean) / tr_std if tr_std > 1e-9 else 0.0
        severity = "Severe" if psi >= 0.25 else ("Moderate" if psi >= 0.10 else "Low")
        feature_shifts.append(
            {
                "feature": col,
                "psi": round(psi, 4),
                "severity": severity,
                "train_mean": round(tr_mean, 4),
                "holdout_mean": round(te_mean, 4),
                "std_mean_diff": round(float(smd), 3),
            }
        )

    feature_shifts.sort(key=lambda item: item["psi"], reverse=True)

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "phases": phases,
        "anomaly_type_shift": {
            "train_types_count": len(train_types),
            "holdout_types_count": len(holdout_types),
            "train_types": sorted(train_types),
            "holdout_types": sorted(holdout_types),
            "unseen_in_train": unseen_holdout_types,
        },
        "feature_shifts": feature_shifts,
        "top_drifted_features": feature_shifts[:12],
    }


def plot_temporal_drift(drift_report: dict[str, Any], output_path: Path | str) -> Path:
    """Create a 2-panel diagnostic figure summarizing lifecycle & PSI feature drift."""
    phases = drift_report["phases"]
    labels = [p["phase"] for p in phases]
    e21_pct = [p.get("normal_has_E21_rate", 0.0) * 100.0 for p in phases]
    med_events = [p.get("normal_median_event_count", 0.0) for p in phases]

    top_feats = drift_report["top_drifted_features"][:10][::-1]
    feat_names = [f["feature"] for f in top_feats]
    psi_vals = [f["psi"] for f in top_feats]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 4.9))

    x = np.arange(len(labels))
    bars = ax1.bar(x, e21_pct, color="#2E86AB", alpha=0.88, width=0.55, label="Normal E21 deleted (%)")
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, rotation=18, ha="right", fontsize=8.5)
    ax1.set_ylabel("Normal Blocks with E21 Delete (%)", color="#2E86AB")
    ax1.set_ylim(0, 118)
    ax1.grid(axis="y", alpha=0.25)
    for bar, val in zip(bars, e21_pct):
        ax1.text(
            bar.get_x() + bar.get_width() / 2.0,
            val + 2.0,
            f"{val:.1f}%",
            ha="center",
            va="bottom",
            fontsize=8,
        )

    ax1b = ax1.twinx()
    ax1b.plot(
        x,
        med_events,
        color="#D1495B",
        marker="o",
        linewidth=2.0,
        label="Normal median event count",
    )
    ax1b.set_ylabel("Normal Median Event Count", color="#D1495B")
    ax1b.tick_params(axis="y", labelcolor="#D1495B")
    ax1b.set_ylim(0, max(med_events + [25]) * 1.2)
    ax1.set_title("Lifecycle Completion Shift Across Phases")

    colors = [
        "#D1495B" if v >= 0.25 else ("#F18F01" if v >= 0.10 else "#2A9D8F") for v in psi_vals
    ]
    ax2.barh(feat_names, psi_vals, color=colors)
    ax2.axvline(0.10, color="#F18F01", linestyle="--", linewidth=1.2, label="Moderate (0.10)")
    ax2.axvline(0.25, color="#D1495B", linestyle="--", linewidth=1.2, label="Severe (0.25)")
    ax2.set_xlabel("Population Stability Index (PSI: Train vs. Holdout)")
    ax2.set_title("Top Drifted Features (PSI)")
    ax2.legend(loc="lower right", fontsize=8)
    ax2.grid(axis="x", alpha=0.25)

    fig.tight_layout()
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def export_drift_report(
    drift_report: dict[str, Any],
    output_json: Path | str,
    output_md: Path | str,
) -> tuple[Path, Path]:
    """Persist drift analysis as JSON and readable Markdown."""
    json_path = Path(output_json)
    md_path = Path(output_md)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.parent.mkdir(parents=True, exist_ok=True)

    json_path.write_text(json.dumps(drift_report, indent=2), encoding="utf-8")

    lines = [
        "# BugSentinel AI — Temporal Drift Analysis Report",
        "",
        f"Generated: `{drift_report['generated_at_utc']}`",
        "",
        "## Workload Phases & Lifecycle Shift",
        "",
        "| Phase | Sessions | Normal | Anomaly | Fail % | Normal E21 % | Normal Med Events | Anom Med Events | Normal Mean Dur (s) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for p in drift_report["phases"]:
        lines.append(
            f"| {p['phase']} | {p['sessions']:,} | {p.get('normal_count', 0):,} | "
            f"{p.get('anomaly_count', 0):,} | {p.get('anomaly_rate', 0)*100:.2f}% | "
            f"{p.get('normal_has_E21_rate', 0)*100:.1f}% | "
            f"{p.get('normal_median_event_count', 0):.1f} | "
            f"{p.get('anomaly_median_event_count', 0):.1f} | "
            f"{p.get('normal_mean_duration_s', 0):.1f} |"
        )

    ts = drift_report["anomaly_type_shift"]
    lines.extend(
        [
            "",
            "## Anomaly Type Shift",
            "",
            f"- **Train anomaly types ({ts['train_types_count']}):** `{ts['train_types']}`",
            f"- **Holdout anomaly types ({ts['holdout_types_count']}):** `{ts['holdout_types']}`",
            f"- **Unseen in Train (appeared only in Holdout):** `{ts['unseen_in_train']}`",
            "",
            "## Top Drifted Features (PSI: Train vs. Holdout)",
            "",
            "| Feature | PSI | Drift Severity | Train Mean | Holdout Mean | Std Mean Diff |",
            "| :--- | :---: | :---: | :---: | :---: | :---: |",
        ]
    )
    for f in drift_report["top_drifted_features"]:
        lines.append(
            f"| `{f['feature']}` | {f['psi']:.4f} | {f['severity']} | "
            f"{f['train_mean']:.4f} | {f['holdout_mean']:.4f} | {f['std_mean_diff']:+.3f} |"
        )

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path
