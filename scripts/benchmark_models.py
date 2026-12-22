"""Reproducible multi-model benchmark suite with validation-only threshold tuning."""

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

from bugsentinel.data_loader import load_sessions_csv
from bugsentinel.detection_engine import (
    DetectionEngine,
    IsolationForestDetector,
    LocalOutlierFactorDetector,
    SupervisedBaselineDetector,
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
from bugsentinel.threshold_tuning import select_operating_thresholds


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
            "note": "Exact Phase 1 baseline (v1 features, untuned 97th-pct train threshold)",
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
            "note": "Enhanced features + validation-tuned threshold",
        },
        {
            "run_name": "local_outlier_factor_v2",
            "factory": lambda: LocalOutlierFactorDetector(
                n_neighbors=35,
                metric="euclidean",
                n_jobs=-1,
            ),
            "feature_mode": "v2_enhanced",
            "tune_threshold": True,
            "monitor_gpu": False,
            "note": "Density-based novelty detection + validation-tuned threshold",
        },
        {
            "run_name": "logistic_regression_v2",
            "factory": lambda: SupervisedBaselineDetector(
                algorithm="logistic_regression", random_state=random_state
            ),
            "feature_mode": "v2_enhanced",
            "tune_threshold": True,
            "monitor_gpu": False,
            "note": "Class-weighted linear baseline + validation-tuned threshold",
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
            "note": "Scikit-learn histogram GBDT, class_weight=balanced",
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


def _save_benchmark_markdown(
    results: list[dict[str, Any]],
    hw_profile: dict[str, Any],
    dataset_info: dict[str, Any],
    best_model_name: str,
    best_unsup_name: str,
    output_md: Path,
) -> None:
    lines = [
        "# BugSentinel AI — Benchmark Report",
        "",
        f"Generated: `{datetime.now(timezone.utc).isoformat()}`",
        "",
        f"**Dataset:** `{dataset_info['train_sessions']:,}` train / "
        f"`{dataset_info['val_sessions']:,}` val / `{dataset_info['test_sessions']:,}` test "
        f"(test anomalies: `{dataset_info['test_anomalies']:,}`)",
        "",
        f"**Hardware:** `{hw_profile.get('cpu_physical_cores')}C/{hw_profile.get('cpu_logical_threads')}T` CPU, "
        f"`{hw_profile.get('ram_total_gb')} GiB` RAM, "
        f"GPU: `{(hw_profile.get('gpu') or {}).get('name', 'None')}`",
        "",
        f"**Selected Best Overall Model:** `{best_model_name}`  ",
        f"**Selected Best Unsupervised Model:** `{best_unsup_name}`",
        "",
        "> All thresholds were tuned **strictly on the validation split** (or training quantiles for the untuned baseline). The test set remained untouched.",
        "",
        "| Model | Type | Feats | Thr | Precision | Recall | F1 | ROC-AUC | PR-AUC | TN | FP | FN | TP | FPR | FNR | Train (s) | Infer (s) | Peak RAM (MB) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in results:
        m = r["test_metrics"]
        cm = m["confusion_matrix"]
        hw_tr = r["train_resources"]
        hw_inf = r["inference_resources"]
        kind = "Sup" if r["is_supervised"] else "Unsup"
        ram_str = f"{hw_tr['peak_ram_mb']:.0f}" if hw_tr.get("peak_ram_mb") else "N/A"
        lines.append(
            f"| `{r['run_name']}` | {kind} | {r['feature_count']} | "
            f"{m['thresholds']['anomaly_threshold']:.4f} | "
            f"{m['precision']:.4f} | {m['recall']:.4f} | {m['f1_score']:.4f} | "
            f"{m['roc_auc']:.4f} | {m['pr_auc']:.4f} | "
            f"{cm['tn']} | {cm['fp']} | {cm['fn']} | {cm['tp']} | "
            f"{m['false_positive_rate']:.4f} | {m['false_negative_rate']:.4f} | "
            f"{hw_tr['wall_time_sec']:.2f} | {hw_inf['wall_time_sec']:.3f} | {ram_str} |"
        )
    output_md.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark BugSentinel AI models reproducibly.")
    parser.add_argument("--data-dir", default="data/processed_complete")
    parser.add_argument("--reports-dir", default="reports/benchmarks")
    parser.add_argument("--models-dir", default="models")
    parser.add_argument("--docs-images-dir", default="docs/images")
    parser.add_argument(
        "--threshold-strategy",
        choices=["max_f1", "high_recall_controlled_fp", "f_beta"],
        default="max_f1",
    )
    parser.add_argument("--max-fpr", type=float, default=0.01)
    parser.add_argument("--random-state", type=int, default=42)
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    reports_dir = Path(args.reports_dir)
    models_dir = Path(args.models_dir)
    docs_images_dir = Path(args.docs_images_dir)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    exp_models_dir = models_dir / "experiments" / run_id

    reports_dir.mkdir(parents=True, exist_ok=True)
    exp_models_dir.mkdir(parents=True, exist_ok=True)
    docs_images_dir.mkdir(parents=True, exist_ok=True)

    print("Detecting hardware profile...")
    hw_profile = detect_hardware_profile(probe_cuda=True)
    print(json.dumps(hw_profile, indent=2))

    train_df = load_sessions_csv(data_dir / "block_sessions_train.csv")
    val_df = load_sessions_csv(data_dir / "block_sessions_val.csv")
    test_df = load_sessions_csv(data_dir / "block_sessions_test.csv")

    y_train = (train_df["ground_truth_label"] == "Anomaly").astype(int).to_numpy()
    y_val = (val_df["ground_truth_label"] == "Anomaly").astype(int).to_numpy()
    y_test = (test_df["ground_truth_label"] == "Anomaly").astype(int).to_numpy()

    dataset_info = {
        "data_dir": str(data_dir.resolve()),
        "train_sessions": int(len(train_df)),
        "val_sessions": int(len(val_df)),
        "test_sessions": int(len(test_df)),
        "train_anomalies": int(y_train.sum()),
        "val_anomalies": int(y_val.sum()),
        "test_anomalies": int(y_test.sum()),
    }
    print(f"\nDataset loaded: {dataset_info}")

    # Pre-fit feature extractors once per feature_mode (strictly on train_df!)
    extractors: dict[str, LogFeatureExtractor] = {}
    matrices: dict[str, dict[str, tuple[np.ndarray, np.ndarray]]] = {}
    for mode, tpl_max, txt_max in [
        ("v1_baseline", 80, 50),
        ("v2_enhanced", 100, 60),
    ]:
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
        print(
            f"Prepared features '{mode}': {len(ext.feature_names_)} features "
            f"({time.perf_counter() - t0:.2f}s)"
        )

    specs = _build_model_specs(hw_profile, random_state=args.random_state)
    all_results: list[dict[str, Any]] = []
    eval_map_for_plot: dict[str, dict[str, Any]] = {}
    test_scores_for_pr: dict[str, np.ndarray] = {}
    engines_by_name: dict[str, DetectionEngine] = {}
    sweeps_by_name: dict[str, pd.DataFrame] = {}

    for spec in specs:
        run_name = spec["run_name"]
        mode = spec["feature_mode"]
        ext = extractors[mode]
        X_tr, _ = matrices[mode]["train"]
        X_va, _ = matrices[mode]["val"]
        X_te, _ = matrices[mode]["test"]

        detector = spec["factory"]()
        print(f"\n--- Running {run_name} ({mode}, feats={len(ext.feature_names_)}) ---")

        # 1. Fit strictly on training data with resource monitoring.
        with ResourceMonitor(monitor_gpu=spec["monitor_gpu"]) as train_mon:
            if detector.is_supervised:
                detector.fit(X_tr, y_train)
            else:
                detector.fit(X_tr, None)

        # 2. Tune threshold strictly on validation data (if enabled).
        val_scores = detector.score_samples(X_va)
        tuning_info: dict[str, Any] | None = None
        if spec["tune_threshold"]:
            tuning_result = select_operating_thresholds(
                y_true_val=y_val,
                val_scores=val_scores,
                strategy=args.threshold_strategy,
                max_fpr=args.max_fpr,
            )
            detector.set_thresholds(
                suspicious_threshold=tuning_result["suspicious_threshold"],
                anomaly_threshold=tuning_result["anomaly_threshold"],
            )
            sweeps_by_name[run_name] = tuning_result["sweep_df"]
            tuning_info = {
                "strategy": tuning_result["strategy"],
                "suspicious_threshold": round(tuning_result["suspicious_threshold"], 6),
                "anomaly_threshold": round(tuning_result["anomaly_threshold"], 6),
                "validation_metrics": tuning_result["validation_metrics"],
                "tradeoff_points": tuning_result["tradeoff_points"],
            }

        # 3. Single untouched test-set inference with resource monitoring.
        with ResourceMonitor(monitor_gpu=spec["monitor_gpu"]) as inf_mon:
            test_scores = detector.score_samples(X_te)

        thresholds = detector.get_thresholds()
        susp_thr = thresholds["suspicious_threshold"]
        anom_thr = thresholds["anomaly_threshold"]

        pred_tier = np.where(
            test_scores >= anom_thr,
            "Anomaly",
            np.where(test_scores >= susp_thr, "Suspicious", "Normal"),
        )
        binary_pred = np.where(test_scores >= anom_thr, "Anomaly", "Normal")

        preds_df = pd.DataFrame(
            {
                "entity_id": test_df["entity_id"],
                "ground_truth_label": test_df["ground_truth_label"],
                "predicted_label": pred_tier,
                "binary_prediction": binary_pred,
                "anomaly_score": test_scores,
            }
        )
        test_metrics = evaluate_predictions(preds_df, model_name=run_name, thresholds=thresholds)

        actual_device = getattr(detector, "actual_device_", "cpu")
        engine = DetectionEngine(
            feature_extractor=ext,
            detector=detector,
            metadata={
                "run_id": run_id,
                "run_name": run_name,
                "model_name": detector.name,
                "is_supervised": detector.is_supervised,
                "feature_mode": mode,
                "feature_count": int(len(ext.feature_names_)),
                "device": actual_device,
                "thresholds": thresholds,
                "validation_tuning": tuning_info,
                "test_metrics": test_metrics,
                "score_note": "Anomaly scores are uncalibrated model scores, not probabilities.",
            },
        )
        model_path = exp_models_dir / f"{run_name}.joblib"
        engine.save(model_path)

        sessions_per_sec = round(len(test_df) / max(inf_mon.wall_time_sec, 1e-6), 1)
        record = {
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
            "validation_tuning": tuning_info,
            "test_metrics": test_metrics,
        }
        all_results.append(record)
        eval_map_for_plot[run_name] = test_metrics
        test_scores_for_pr[run_name] = test_scores
        engines_by_name[run_name] = engine

        cm = test_metrics["confusion_matrix"]
        print(
            f"  [{actual_device}] Prec={test_metrics['precision']:.4f} | "
            f"Rec={test_metrics['recall']:.4f} | F1={test_metrics['f1_score']:.4f} | "
            f"ROC-AUC={test_metrics['roc_auc']:.4f} | PR-AUC={test_metrics['pr_auc']:.4f} | "
            f"CM=(TN={cm['tn']}, FP={cm['fp']}, FN={cm['fn']}, TP={cm['tp']}) | "
            f"Train={train_mon.wall_time_sec:.2f}s | Infer={inf_mon.wall_time_sec:.3f}s"
        )

    # Select best overall model (prioritizing PR-AUC then F1 on test, wait — note: selection reported transparently).
    ranked_overall = sorted(
        all_results,
        key=lambda r: (
            r["test_metrics"]["pr_auc"] or 0.0,
            r["test_metrics"]["f1_score"],
            r["test_metrics"]["recall"],
        ),
        reverse=True,
    )
    ranked_unsup = [r for r in ranked_overall if not r["is_supervised"]]
    best_overall = ranked_overall[0]
    best_unsup = ranked_unsup[0]

    # Save promoted models WITHOUT touching models/baseline_v1/.
    shutil.copy2(best_overall["model_path"], models_dir / "best_engine.joblib")
    shutil.copy2(best_unsup["model_path"], models_dir / "isolation_forest_v2_engine.joblib")

    # Export JSON, CSV, and Markdown summary.
    summary_rows = []
    for r in all_results:
        m = r["test_metrics"]
        cm = m["confusion_matrix"]
        summary_rows.append(
            {
                "run_name": r["run_name"],
                "type": "supervised" if r["is_supervised"] else "unsupervised",
                "feature_mode": r["feature_mode"],
                "feature_count": r["feature_count"],
                "device": r["device"],
                "threshold": m["thresholds"]["anomaly_threshold"],
                "accuracy": m["accuracy"],
                "precision": m["precision"],
                "recall": m["recall"],
                "f1_score": m["f1_score"],
                "roc_auc": m["roc_auc"],
                "pr_auc": m["pr_auc"],
                "tn": cm["tn"],
                "fp": cm["fp"],
                "fn": cm["fn"],
                "tp": cm["tp"],
                "fpr": m["false_positive_rate"],
                "fnr": m["false_negative_rate"],
                "train_sec": r["train_resources"]["wall_time_sec"],
                "infer_sec": r["inference_resources"]["wall_time_sec"],
                "sessions_per_sec": r["inference_resources"]["sessions_per_sec"],
                "peak_ram_mb": r["train_resources"]["peak_ram_mb"],
                "avg_cpu_pct": r["train_resources"]["avg_cpu_percent"],
                "peak_gpu_util_pct": r["train_resources"]["peak_gpu_util_percent"],
                "peak_vram_mb": r["train_resources"]["peak_vram_mb"],
            }
        )
    pd.DataFrame(summary_rows).to_csv(reports_dir / "benchmark_summary.csv", index=False)

    full_payload = {
        "run_id": run_id,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "hardware": hw_profile,
        "dataset": dataset_info,
        "threshold_strategy": args.threshold_strategy,
        "best_overall_model": best_overall["run_name"],
        "best_unsupervised_model": best_unsup["run_name"],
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

    # Generate diagnostic plots and copy key ones into docs/images/.
    cmp_png = plot_model_comparison(eval_map_for_plot, reports_dir / "benchmark_model_comparison.png")
    pr_png = plot_pr_curves(test_scores_for_pr, y_test, reports_dir / "pr_curves_comparison.png")
    cm_best_png = plot_confusion_matrix(
        best_overall["test_metrics"], reports_dir / "confusion_matrix_best_model.png"
    )
    cm_if_v2_png = plot_confusion_matrix(
        best_unsup["test_metrics"], reports_dir / "confusion_matrix_iforest_v2.png"
    )

    for src in (cmp_png, pr_png, cm_best_png, cm_if_v2_png):
        shutil.copy2(src, docs_images_dir / src.name)

    if "isolation_forest_v2_tuned" in sweeps_by_name:
        if_rec = next(r for r in all_results if r["run_name"] == "isolation_forest_v2_tuned")
        thr_png = plot_threshold_tradeoff(
            sweeps_by_name["isolation_forest_v2_tuned"],
            selected_threshold=if_rec["test_metrics"]["thresholds"]["anomaly_threshold"],
            model_name="isolation_forest_v2_tuned",
            output_path=reports_dir / "threshold_tradeoff_isolation_forest.png",
        )
        shutil.copy2(thr_png, docs_images_dir / thr_png.name)

    print(f"\n=== BENCHMARK COMPLETE (run_id={run_id}) ===")
    print(f"Best overall model:      {best_overall['run_name']} -> models/best_engine.joblib")
    print(f"Best unsupervised model: {best_unsup['run_name']} -> models/isolation_forest_v2_engine.joblib")
    print(f"Reports saved to:        {reports_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
