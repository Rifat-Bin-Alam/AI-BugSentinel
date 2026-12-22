"""Full-timeline reproducible benchmark suite with validation-only selection & drift audit."""

from __future__ import annotations

import argparse
import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from bugsentinel.data_loader import load_ground_truth_labels, load_sessions_csv
from bugsentinel.detection_engine import (
    DetectionEngine,
    IsolationForestDetector,
    SupervisedBaselineDetector,
)
from bugsentinel.drift_analysis import (
    analyze_temporal_drift,
    export_drift_report,
    plot_temporal_drift,
)
from bugsentinel.evaluation import (
    evaluate_predictions,
    plot_confusion_matrix,
    plot_model_comparison,
    plot_pr_curves,
    plot_threshold_tradeoff,
)
from bugsentinel.feature_engineering import LogFeatureExtractor
from bugsentinel.hardware import ResourceMonitor, detect_hardware_profile
from bugsentinel.log_parser import LogParser
from bugsentinel.preprocessing import attach_ground_truth_labels, build_sessions
from bugsentinel.threshold_tuning import select_multi_operating_points


def _build_model_specs(hw_profile: dict[str, Any], random_state: int = 42) -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = [
        {
            "run_name": "isolation_forest_v1_baseline",
            "factory": lambda: IsolationForestDetector(
                n_estimators=200,
                random_state=random_state,
                suspicious_quantile=0.94,
                anomaly_quantile=0.97,
                n_jobs=-1,
            ),
            "feature_mode": "v1_baseline",
            "tune_threshold": False,
            "monitor_gpu": False,
            "note": "Baseline unsupervised Isolation Forest (153 features, untuned 97th-pct train threshold)",
        },
        {
            "run_name": "isolation_forest_v2_tuned",
            "factory": lambda: IsolationForestDetector(
                n_estimators=300,
                random_state=random_state,
                suspicious_quantile=0.94,
                anomaly_quantile=0.97,
                n_jobs=-1,
            ),
            "feature_mode": "v2_enhanced",
            "tune_threshold": True,
            "monitor_gpu": False,
            "note": "Enhanced features + validation-tuned operating points",
        },
        {
            "run_name": "logistic_regression_v2",
            "factory": lambda: SupervisedBaselineDetector(
                algorithm="logistic_regression", random_state=random_state
            ),
            "feature_mode": "v2_enhanced",
            "tune_threshold": True,
            "monitor_gpu": False,
            "note": "Class-weighted linear baseline + validation-tuned operating points",
        },
        {
            "run_name": "random_forest_v2",
            "factory": lambda: SupervisedBaselineDetector(
                algorithm="random_forest", random_state=random_state
            ),
            "feature_mode": "v2_enhanced",
            "tune_threshold": True,
            "monitor_gpu": False,
            "note": "300 trees, balanced_subsample, n_jobs=-1",
        },
        {
            "run_name": "extra_trees_v2",
            "factory": lambda: SupervisedBaselineDetector(
                algorithm="extra_trees", random_state=random_state
            ),
            "feature_mode": "v2_enhanced",
            "tune_threshold": True,
            "monitor_gpu": False,
            "note": "300 randomized trees, balanced_subsample, n_jobs=-1",
        },
        {
            "run_name": "hist_gradient_boosting_v2",
            "factory": lambda: SupervisedBaselineDetector(
                algorithm="hist_gradient_boosting", random_state=random_state
            ),
            "feature_mode": "v2_enhanced",
            "tune_threshold": True,
            "monitor_gpu": False,
            "note": "Scikit-learn HistGradientBoosting, class_weight=balanced",
        },
    ]

    if hw_profile["libraries"].get("lightgbm"):
        specs.append(
            {
                "run_name": "lightgbm_cpu_v2",
                "factory": lambda: SupervisedBaselineDetector(
                    algorithm="lightgbm", random_state=random_state
                ),
                "feature_mode": "v2_enhanced",
                "tune_threshold": True,
                "monitor_gpu": False,
                "note": "LightGBM histogram GBDT, class_weight=balanced, n_jobs=-1",
            }
        )

    if hw_profile["libraries"].get("xgboost"):
        specs.append(
            {
                "run_name": "xgboost_cpu_v2",
                "factory": lambda: SupervisedBaselineDetector(
                    algorithm="xgboost_cpu", random_state=random_state
                ),
                "feature_mode": "v2_enhanced",
                "tune_threshold": True,
                "monitor_gpu": False,
                "note": "XGBoost hist CPU, scale_pos_weight, n_jobs=-1",
            }
        )
        if hw_profile["libraries"].get("xgboost_cuda"):
            specs.append(
                {
                    "run_name": "xgboost_gpu_v2",
                    "factory": lambda: SupervisedBaselineDetector(
                        algorithm="xgboost_gpu", random_state=random_state
                    ),
                    "feature_mode": "v2_enhanced",
                    "tune_threshold": True,
                    "monitor_gpu": True,
                    "note": "XGBoost hist CUDA (RTX 3060), scale_pos_weight",
                }
            )

    return specs


def _eval_at_threshold(
    entity_ids: pd.Series,
    y_true_labels: pd.Series,
    scores: np.ndarray,
    susp_thr: float,
    anom_thr: float,
    label: str,
) -> dict[str, Any]:
    pred_tier = np.where(
        scores >= anom_thr,
        "Anomaly",
        np.where(scores >= susp_thr, "Suspicious", "Normal"),
    )
    binary_pred = np.where(scores >= anom_thr, "Anomaly", "Normal")
    preds_df = pd.DataFrame(
        {
            "entity_id": entity_ids.to_numpy(),
            "ground_truth_label": y_true_labels.to_numpy(),
            "predicted_label": pred_tier,
            "binary_prediction": binary_pred,
            "anomaly_score": scores,
        }
    )
    return evaluate_predictions(
        preds_df,
        model_name=label,
        thresholds={
            "suspicious_threshold": susp_thr,
            "anomaly_threshold": anom_thr,
        },
    )


def _save_benchmark_markdown(
    results: list[dict[str, Any]],
    hw_profile: dict[str, Any],
    dataset_info: dict[str, Any],
    best_model_name: str,
    best_unsup_name: str,
    output_md: Path,
) -> None:
    lines = [
        "# BugSentinel AI — Full-Timeline Robustness Benchmark Report",
        "",
        f"Generated: `{datetime.now(timezone.utc).isoformat()}`",
        "",
        f"**Dataset:** Full 38.7h `HDFS_v1` timeline (`{dataset_info['train_sessions']:,}` train / "
        f"`{dataset_info['val_sessions']:,}` val / `{dataset_info['test_sessions']:,}` independent holdout; "
        f"holdout anomalies: `{dataset_info['test_anomalies']:,}`)",
        "",
        f"**Hardware:** `{hw_profile.get('cpu_physical_cores')}C/{hw_profile.get('cpu_logical_threads')}T` CPU, "
        f"`{hw_profile.get('ram_total_gb')} GiB` RAM, "
        f"GPU: `{(hw_profile.get('gpu') or {}).get('name', 'None')}`",
        "",
        f"**Validation-Selected Production Model:** `{best_model_name}`  ",
        f"**Validation-Selected Best Unsupervised Model:** `{best_unsup_name}`",
        "",
        "> Model ranking and all threshold operating points were selected **strictly on Validation (`Deciles 6–7`)**. "
        "The independent later-time Holdout (`Deciles 8–9`) remained completely untouched.",
        "",
        "| Model | Type | Val PR-AUC | Val F1 | Holdout Prec | Holdout Rec | Holdout F1 | Holdout ROC | Holdout PR-AUC | TN | FP | FN | TP | FPR | Train (s) | Infer (s) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in results:
        vm = r["validation_balanced_metrics"]
        tm = r["test_metrics"]
        cm = tm["confusion_matrix"]
        kind = "Sup" if r["is_supervised"] else "Unsup"
        lines.append(
            f"| `{r['run_name']}` | {kind} | "
            f"{vm['pr_auc']:.4f} | {vm['f1_score']:.4f} | "
            f"{tm['precision']:.4f} | {tm['recall']:.4f} | {tm['f1_score']:.4f} | "
            f"{tm['roc_auc']:.4f} | {tm['pr_auc']:.4f} | "
            f"{cm['tn']} | {cm['fp']} | {cm['fn']} | {cm['tp']} | "
            f"{tm['false_positive_rate']:.4f} | "
            f"{r['train_resources']['wall_time_sec']:.2f} | "
            f"{r['inference_resources']['wall_time_sec']:.3f} |"
        )
    output_md.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark BugSentinel AI across full HDFS timeline.")
    parser.add_argument("--data-dir", default="data/processed_full_timeline")
    parser.add_argument("--block-metadata", default="data/raw/hdfs_v1/block_metadata.csv")
    parser.add_argument("--rare-log", default="data/raw/hdfs_v1/rare_unseen_blocks.log")
    parser.add_argument("--rare-labels", default="data/raw/hdfs_v1/anomaly_label.csv")
    parser.add_argument("--templates-file", default="data/raw/hdfs_v1/HDFS.log_templates.csv")
    parser.add_argument("--reports-dir", default="reports/full_timeline")
    parser.add_argument("--drift-dir", default="reports/drift")
    parser.add_argument("--models-dir", default="models")
    parser.add_argument("--docs-images-dir", default="docs/images")
    parser.add_argument("--random-state", type=int, default=42)
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    reports_dir = Path(args.reports_dir)
    drift_dir = Path(args.drift_dir)
    models_dir = Path(args.models_dir)
    docs_images_dir = Path(args.docs_images_dir)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    exp_models_dir = models_dir / "experiments" / run_id

    for p in (reports_dir, drift_dir, exp_models_dir, docs_images_dir):
        p.mkdir(parents=True, exist_ok=True)

    hw_profile = detect_hardware_profile(probe_cuda=True)
    print("Hardware:", json.dumps(hw_profile, indent=2))

    train_df = load_sessions_csv(data_dir / "block_sessions_train.csv")
    val_df = load_sessions_csv(data_dir / "block_sessions_val.csv")
    test_df = load_sessions_csv(data_dir / "block_sessions_test.csv")

    meta_path = Path(args.block_metadata)
    block_meta_df = pd.read_csv(meta_path) if meta_path.exists() else None

    y_train = (train_df["ground_truth_label"] == "Anomaly").astype(int).to_numpy()
    y_val = (val_df["ground_truth_label"] == "Anomaly").astype(int).to_numpy()
    y_test = (test_df["ground_truth_label"] == "Anomaly").astype(int).to_numpy()

    dataset_info = {
        "dataset_version": "LogHub HDFS_v1 full 38.7h timeline (stride=8)",
        "data_dir": str(data_dir.resolve()),
        "train_sessions": int(len(train_df)),
        "val_sessions": int(len(val_df)),
        "test_sessions": int(len(test_df)),
        "train_anomalies": int(y_train.sum()),
        "val_anomalies": int(y_val.sum()),
        "test_anomalies": int(y_test.sum()),
    }
    print(f"\nDataset loaded: {dataset_info}")

    # Run quantitative temporal drift analysis.
    drift_report = analyze_temporal_drift(train_df, val_df, test_df, block_meta_df=block_meta_df)
    export_drift_report(
        drift_report,
        output_json=drift_dir / "drift_analysis_report.json",
        output_md=drift_dir / "drift_analysis_report.md",
    )
    plot_temporal_drift(drift_report, docs_images_dir / "drift_analysis_phases.png")
    print(f"Drift analysis saved to {drift_dir}")

    # Attach decile metadata ONLY for per-phase reporting on holdout (never passed to features!).
    test_deciles = None
    if block_meta_df is not None and "decile" in block_meta_df.columns:
        dec_map = block_meta_df.drop_duplicates("entity_id").set_index("entity_id")["decile"]
        test_deciles = test_df["entity_id"].map(dec_map)

    # Pre-fit feature extractors once per mode strictly on train_df.
    extractors: dict[str, LogFeatureExtractor] = {}
    matrices: dict[str, dict[str, tuple[np.ndarray, np.ndarray]]] = {}
    for mode, tpl_max, txt_max in [("v1_baseline", 80, 50), ("v2_enhanced", 100, 60)]:
        t0 = time.perf_counter()
        ext = LogFeatureExtractor(
            tfidf_template_max_features=tpl_max,
            tfidf_text_max_features=txt_max,
            rare_template_threshold=0.01,
            feature_mode=mode,
        )
        X_tr, raw_tr = ext.fit_transform(train_df)
        X_va, raw_va = ext.transform(val_df)
        X_te, raw_te = ext.transform(test_df)
        extractors[mode] = ext
        matrices[mode] = {
            "train": (X_tr, raw_tr),
            "val": (X_va, raw_va),
            "test": (X_te, raw_te),
        }
        print(f"Features '{mode}': {len(ext.feature_names_)} cols ({time.perf_counter() - t0:.2f}s)")

    specs = _build_model_specs(hw_profile, random_state=args.random_state)
    all_results: list[dict[str, Any]] = []
    eval_map_for_plot: dict[str, dict[str, Any]] = {}
    test_scores_for_pr: dict[str, np.ndarray] = {}
    engines_by_name: dict[str, DetectionEngine] = {}

    for spec in specs:
        run_name = spec["run_name"]
        mode = spec["feature_mode"]
        ext = extractors[mode]
        X_tr, _ = matrices[mode]["train"]
        X_va, _ = matrices[mode]["val"]
        X_te, _ = matrices[mode]["test"]

        detector = spec["factory"]()
        print(f"\n--- {run_name} ({mode}, feats={len(ext.feature_names_)}) ---")

        with ResourceMonitor(monitor_gpu=spec["monitor_gpu"]) as train_mon:
            detector.fit(X_tr, y_train if detector.is_supervised else None)

        # Validation scoring + STRICT validation-only operating point selection.
        val_scores = detector.score_samples(X_va)
        val_pr_auc = float(average_precision_score(y_val, val_scores))
        val_roc_auc = float(roc_auc_score(y_val, val_scores))

        if spec["tune_threshold"]:
            multi_pts = select_multi_operating_points(y_val, val_scores)
            operating_points = multi_pts["operating_points"]
            chosen_pt = operating_points["balanced_f1"]
            detector.set_thresholds(
                suspicious_threshold=chosen_pt["suspicious_threshold"],
                anomaly_threshold=chosen_pt["anomaly_threshold"],
            )
            if run_name == "isolation_forest_v2_tuned":
                plot_threshold_tradeoff(
                    multi_pts["sweep_df"],
                    selected_threshold=chosen_pt["anomaly_threshold"],
                    model_name=run_name,
                    output_path=docs_images_dir / "full_timeline_threshold_tradeoff_iforest.png",
                )
        else:
            raw_thr = detector.get_thresholds()
            base_val = _eval_at_threshold(
                val_df["entity_id"],
                val_df["ground_truth_label"],
                val_scores,
                raw_thr["suspicious_threshold"],
                raw_thr["anomaly_threshold"],
                run_name,
            )
            operating_points = {
                "balanced_f1": {
                    "description": "Untuned training-quantile threshold (baseline)",
                    "anomaly_threshold": round(float(raw_thr["anomaly_threshold"]), 6),
                    "suspicious_threshold": round(float(raw_thr["suspicious_threshold"]), 6),
                    "validation_metrics": {
                        "precision": base_val["precision"],
                        "recall": base_val["recall"],
                        "f1_score": base_val["f1_score"],
                        "fpr": base_val["false_positive_rate"],
                        "fnr": base_val["false_negative_rate"],
                    },
                }
            }

        val_bal = operating_points["balanced_f1"]["validation_metrics"]
        val_summary = {
            "pr_auc": round(val_pr_auc, 4),
            "roc_auc": round(val_roc_auc, 4),
            **val_bal,
        }

        # Untouched independent later-time holdout inference.
        with ResourceMonitor(monitor_gpu=spec["monitor_gpu"]) as inf_mon:
            test_scores = detector.score_samples(X_te)

        # Evaluate at balanced_f1 (primary) and all other frozen operating points.
        holdout_by_op: dict[str, dict[str, Any]] = {}
        for op_name, op_info in operating_points.items():
            holdout_by_op[op_name] = _eval_at_threshold(
                test_df["entity_id"],
                test_df["ground_truth_label"],
                test_scores,
                float(op_info["suspicious_threshold"]),
                float(op_info["anomaly_threshold"]),
                f"{run_name}:{op_name}",
            )
        test_metrics = holdout_by_op["balanced_f1"]

        # Per-phase holdout breakdown (Decile 8 Severe Drift vs Decile 9 Late Mixed).
        phase_metrics: dict[str, dict[str, Any]] = {}
        if test_deciles is not None and test_deciles.notna().any():
            bf_thr = operating_points["balanced_f1"]
            for dec_val in sorted(test_deciles.dropna().astype(int).unique()):
                mask = (test_deciles == dec_val).to_numpy()
                if mask.sum() > 0 and test_df.loc[mask, "ground_truth_label"].nunique() == 2:
                    phase_metrics[f"decile_{dec_val}"] = _eval_at_threshold(
                        test_df.loc[mask, "entity_id"],
                        test_df.loc[mask, "ground_truth_label"],
                        test_scores[mask],
                        float(bf_thr["suspicious_threshold"]),
                        float(bf_thr["anomaly_threshold"]),
                        f"{run_name}:decile_{dec_val}",
                    )

        actual_device = getattr(detector, "actual_device_", "cpu")
        engine = DetectionEngine(
            feature_extractor=ext,
            detector=detector,
            metadata={
                "model_version": f"v2.0-{run_id}",
                "run_id": run_id,
                "run_name": run_name,
                "model_name": detector.name,
                "is_supervised": detector.is_supervised,
                "dataset_version": dataset_info["dataset_version"],
                "feature_mode": mode,
                "feature_count": int(len(ext.feature_names_)),
                "device": actual_device,
                "default_operating_point": "balanced_f1",
                "operating_points": operating_points,
                "thresholds": detector.get_thresholds(),
                "validation_metrics": val_summary,
                "holdout_metrics": test_metrics,
                "holdout_by_operating_point": holdout_by_op,
                "holdout_by_phase": phase_metrics,
                "hardware": hw_profile,
                "score_note": "Anomaly scores are uncalibrated model scores, not probabilities.",
            },
        )
        model_path = exp_models_dir / f"{run_name}.joblib"
        engine.save(model_path)

        sessions_per_sec = round(len(test_df) / max(inf_mon.wall_time_sec, 1e-6), 1)
        rec = {
            "run_name": run_name,
            "model_name": detector.name,
            "is_supervised": bool(detector.is_supervised),
            "feature_mode": mode,
            "feature_count": int(len(ext.feature_names_)),
            "device": actual_device,
            "note": spec["note"],
            "model_path": str(model_path),
            "train_resources": train_mon.to_dict(),
            "inference_resources": {**inf_mon.to_dict(), "sessions_per_sec": sessions_per_sec},
            "validation_balanced_metrics": val_summary,
            "operating_points": operating_points,
            "test_metrics": test_metrics,
            "holdout_by_operating_point": holdout_by_op,
            "holdout_by_phase": phase_metrics,
        }
        all_results.append(rec)
        eval_map_for_plot[run_name] = test_metrics
        test_scores_for_pr[run_name] = test_scores
        engines_by_name[run_name] = engine

        cm = test_metrics["confusion_matrix"]
        print(
            f"  [{actual_device}] VAL(PR={val_summary['pr_auc']:.4f}, F1={val_summary['f1_score']:.4f}) | "
            f"HOLDOUT(Prec={test_metrics['precision']:.4f}, Rec={test_metrics['recall']:.4f}, "
            f"F1={test_metrics['f1_score']:.4f}, ROC={test_metrics['roc_auc']:.4f}, "
            f"PR={test_metrics['pr_auc']:.4f}, FP={cm['fp']}, FN={cm['fn']}) | "
            f"Train={train_mon.wall_time_sec:.2f}s Infer={inf_mon.wall_time_sec:.3f}s"
        )

    # STRICT VALIDATION-ONLY MODEL SELECTION (never uses holdout test metrics!).
    ranked_overall = sorted(
        all_results,
        key=lambda r: (
            r["validation_balanced_metrics"]["pr_auc"],
            r["validation_balanced_metrics"]["f1_score"],
            r["validation_balanced_metrics"]["recall"],
            -r["inference_resources"]["wall_time_sec"],
        ),
        reverse=True,
    )
    ranked_unsup = [r for r in ranked_overall if not r["is_supervised"]]
    best_overall = ranked_overall[0]
    best_unsup = ranked_unsup[0]

    # Zero-shot rare unseen anomaly stress test (if rare file exists).
    rare_stress: dict[str, Any] = {}
    rare_log_path = Path(args.rare_log)
    if rare_log_path.exists() and rare_log_path.stat().st_size > 0:
        parser_obj = LogParser.from_templates_file(args.templates_file)
        rare_ev, _ = parser_obj.parse_file(rare_log_path)
        if not rare_ev.empty:
            rare_sessions = build_sessions(rare_ev, trim_tail_seconds=0)
            labels_df = load_ground_truth_labels(args.rare_labels)
            rare_sessions = attach_ground_truth_labels(rare_sessions, labels_df)
            for key, chosen in [
                ("production_model", best_overall),
                ("best_unsupervised", best_unsup),
            ]:
                eng = engines_by_name[chosen["run_name"]]
                preds = eng.predict_dataframe(rare_sessions)
                caught = int((preds["binary_prediction"] == "Anomaly").sum())
                susp = int((preds["predicted_label"] == "Suspicious").sum())
                total = int(len(preds))
                rare_stress[key] = {
                    "run_name": chosen["run_name"],
                    "total_rare_unseen_anomalies": total,
                    "caught_as_anomaly": caught,
                    "flagged_as_suspicious": susp,
                    "missed_as_normal": int(total - caught - susp),
                    "zero_shot_recall": round(float(caught / max(total, 1)), 4),
                    "zero_shot_flagged_recall": round(float((caught + susp) / max(total, 1)), 4),
                }
            print("\nZero-shot unseen rare anomaly stress test:", json.dumps(rare_stress, indent=2))

    # Promote winning models while leaving models/baseline_v1/ untouched.
    shutil.copy2(best_overall["model_path"], models_dir / "production_engine.joblib")
    shutil.copy2(best_overall["model_path"], models_dir / "best_engine.joblib")
    shutil.copy2(best_unsup["model_path"], models_dir / "isolation_forest_v2_engine.joblib")

    # Export CSV, JSON, Markdown, and diagnostic plots.
    rows = []
    for r in all_results:
        vm = r["validation_balanced_metrics"]
        tm = r["test_metrics"]
        cm = tm["confusion_matrix"]
        rows.append(
            {
                "run_name": r["run_name"],
                "type": "supervised" if r["is_supervised"] else "unsupervised",
                "feature_mode": r["feature_mode"],
                "feature_count": r["feature_count"],
                "device": r["device"],
                "val_pr_auc": vm["pr_auc"],
                "val_roc_auc": vm["roc_auc"],
                "val_precision": vm["precision"],
                "val_recall": vm["recall"],
                "val_f1": vm["f1_score"],
                "holdout_threshold": tm["thresholds"]["anomaly_threshold"],
                "holdout_precision": tm["precision"],
                "holdout_recall": tm["recall"],
                "holdout_f1": tm["f1_score"],
                "holdout_roc_auc": tm["roc_auc"],
                "holdout_pr_auc": tm["pr_auc"],
                "tn": cm["tn"],
                "fp": cm["fp"],
                "fn": cm["fn"],
                "tp": cm["tp"],
                "fpr": tm["false_positive_rate"],
                "fnr": tm["false_negative_rate"],
                "train_sec": r["train_resources"]["wall_time_sec"],
                "infer_sec": r["inference_resources"]["wall_time_sec"],
                "sessions_per_sec": r["inference_resources"]["sessions_per_sec"],
                "peak_ram_mb": r["train_resources"]["peak_ram_mb"],
                "peak_gpu_util_pct": r["train_resources"]["peak_gpu_util_percent"],
                "peak_vram_mb": r["train_resources"]["peak_vram_mb"],
            }
        )
    pd.DataFrame(rows).to_csv(reports_dir / "benchmark_summary.csv", index=False)

    full_payload = {
        "run_id": run_id,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "selection_policy": "STRICT validation-only (val_pr_auc, val_f1, val_recall, -infer_sec)",
        "hardware": hw_profile,
        "dataset": dataset_info,
        "best_overall_model": best_overall["run_name"],
        "best_unsupervised_model": best_unsup["run_name"],
        "zero_shot_rare_stress_test": rare_stress,
        "results": all_results,
    }
    (reports_dir / "benchmark_results.json").write_text(
        json.dumps(full_payload, indent=2), encoding="utf-8"
    )
    _save_benchmark_markdown(
        results=all_results,
        hw_profile=hw_profile,
        dataset_info=dataset_info,
        best_model_name=best_overall["run_name"],
        best_unsup_name=best_unsup["run_name"],
        output_md=reports_dir / "benchmark_report.md",
    )

    plot_model_comparison(eval_map_for_plot, docs_images_dir / "full_timeline_model_comparison.png")
    plot_pr_curves(test_scores_for_pr, y_test, docs_images_dir / "full_timeline_pr_curves.png")
    plot_confusion_matrix(
        best_overall["test_metrics"],
        docs_images_dir / "confusion_matrix_production_holdout.png",
    )

    print(f"\n=== FULL-TIMELINE BENCHMARK COMPLETE (run_id={run_id}) ===")
    print(f"Selected Production Model (VAL-ranked): {best_overall['run_name']} -> models/production_engine.joblib")
    print(f"Selected Unsupervised Model (VAL-ranked): {best_unsup['run_name']} -> models/isolation_forest_v2_engine.joblib")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
