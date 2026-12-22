"""Command-line interface for BugSentinel AI (Phase 1)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from bugsentinel.config import load_config
from bugsentinel.data_loader import (
    load_ground_truth_labels,
    load_sessions_csv,
    save_sessions_csv,
)
from bugsentinel.detection_engine import (
    DetectionEngine,
    IsolationForestDetector,
    SupervisedBaselineDetector,
)
from bugsentinel.evaluation import (
    evaluate_predictions,
    plot_confusion_matrix,
    plot_model_comparison,
    plot_score_distribution,
)
from bugsentinel.log_parser import LogParser
from bugsentinel.preprocessing import (
    attach_ground_truth_labels,
    build_sessions,
    chronological_train_test_split,
    chronological_train_val_test_split,
)
from bugsentinel.reporting import (
    export_evaluation_report,
    export_predictions_csv,
    export_predictions_json,
)


def _cmd_prepare(args: argparse.Namespace) -> int:
    cfg = load_config()
    templates_path = Path(args.templates_file) if args.templates_file else None
    if templates_path is not None and not templates_path.exists():
        print(f"[WARN] Templates file not found ({templates_path}); using regex normalization.")
        templates_path = None

    parser = LogParser.from_templates_file(templates_path)
    events_df, parse_stats = parser.parse_file(args.log_file, max_lines=args.max_lines)
    if events_df.empty:
        raise ValueError(f"No valid log events could be parsed from {args.log_file}")

    sessions_df = build_sessions(
        events_df,
        fallback_window_seconds=cfg.features.fallback_window_seconds,
        trim_tail_seconds=args.trim_tail_seconds,
    )
    if sessions_df.empty:
        raise ValueError("Parsed log events produced zero sessions after aggregation.")

    if args.labels_file:
        labels_df = load_ground_truth_labels(args.labels_file)
        sessions_df = attach_ground_truth_labels(sessions_df, labels_df)

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    def _label_counts(df):
        if "ground_truth_label" not in df.columns:
            return {"Normal": 0, "Anomaly": 0, "Unlabeled": int(len(df))}
        vc = df["ground_truth_label"].fillna("Unlabeled").value_counts().to_dict()
        return {
            "Normal": int(vc.get("Normal", 0)),
            "Anomaly": int(vc.get("Anomaly", 0)),
            "Unlabeled": int(vc.get("Unlabeled", 0)),
        }

    val_df = None
    if args.val_size and args.val_size > 0:
        train_df, val_df, test_df = chronological_train_val_test_split(
            sessions_df, val_size=args.val_size, test_size=args.test_size
        )
        train_path = save_sessions_csv(train_df, output_dir / "block_sessions_train.csv")
        val_path = save_sessions_csv(val_df, output_dir / "block_sessions_val.csv")
        test_path = save_sessions_csv(test_df, output_dir / "block_sessions_test.csv")
    else:
        train_df, test_df = chronological_train_test_split(sessions_df, test_size=args.test_size)
        train_path = save_sessions_csv(train_df, output_dir / "block_sessions_train.csv")
        val_path = None
        test_path = save_sessions_csv(test_df, output_dir / "block_sessions_test.csv")

    norm_seqs = set(
        sessions_df.loc[
            sessions_df.get("ground_truth_label", sessions_df["entity_id"]) == "Normal",
            "template_id_sequence",
        ]
    ) if "ground_truth_label" in sessions_df.columns else set()
    test_anom_seqs = (
        test_df.loc[test_df["ground_truth_label"] == "Anomaly", "template_id_sequence"]
        if "ground_truth_label" in test_df.columns
        else []
    )
    overlap_count = int(sum(1 for s in test_anom_seqs if s in norm_seqs))

    summary = {
        "source_log_file": str(Path(args.log_file).resolve()),
        "labels_file": str(Path(args.labels_file).resolve()) if args.labels_file else None,
        "templates_file": str(templates_path.resolve()) if templates_path else None,
        "parse_stats": parse_stats,
        "session_mode": str(sessions_df["session_mode"].iloc[0]),
        "total_sessions": int(len(sessions_df)),
        "duplicate_entity_ids": int(sessions_df["entity_id"].duplicated().sum()),
        "missing_values_total": int(sessions_df.isna().sum().sum()),
        "trim_tail_seconds": int(args.trim_tail_seconds),
        "val_size": float(args.val_size),
        "test_size": float(args.test_size),
        "train_sessions": int(len(train_df)),
        "val_sessions": int(len(val_df)) if val_df is not None else 0,
        "test_sessions": int(len(test_df)),
        "train_labels": _label_counts(train_df),
        "val_labels": _label_counts(val_df) if val_df is not None else None,
        "test_labels": _label_counts(test_df),
        "test_anomalies_identical_to_normal_sequence": overlap_count,
        "train_time_range": [
            str(train_df["first_timestamp"].min()),
            str(train_df["last_timestamp"].max()),
        ],
        "val_time_range": (
            [str(val_df["first_timestamp"].min()), str(val_df["last_timestamp"].max())]
            if val_df is not None
            else None
        ),
        "test_time_range": [
            str(test_df["first_timestamp"].min()),
            str(test_df["last_timestamp"].max()),
        ],
    }

    summary_path = output_dir / "dataset_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"Parsed {parse_stats['total_lines']:,} lines -> {len(events_df):,} structured events")
    print(f"Built {len(sessions_df):,} sessions (mode={summary['session_mode']})")
    print(f"Train split: {len(train_df):,} sessions -> {train_path}")
    print(f"  Labels: {summary['train_labels']}")
    if val_df is not None:
        print(f"Val split:   {len(val_df):,} sessions -> {val_path}")
        print(f"  Labels: {summary['val_labels']}")
    print(f"Test split:  {len(test_df):,} sessions -> {test_path}")
    print(f"  Labels: {summary['test_labels']}")
    print(f"Test anomalies matching a normal sequence: {overlap_count}")
    print(f"Summary saved to: {summary_path}")
    return 0


def _cmd_train(args: argparse.Namespace) -> int:
    cfg = load_config()
    train_df = load_sessions_csv(args.train_csv)
    models_dir = Path(args.models_dir)
    models_dir.mkdir(parents=True, exist_ok=True)

    targets = ["isolation_forest", "supervised"] if args.model == "all" else [args.model]

    for target in targets:
        if target == "isolation_forest":
            detector = IsolationForestDetector(
                n_estimators=cfg.model.isolation_forest_n_estimators,
                random_state=cfg.model.random_state,
                suspicious_quantile=cfg.model.suspicious_quantile,
                anomaly_quantile=cfg.model.anomaly_quantile,
            )
            save_path = models_dir / "isolation_forest_engine.joblib"
        else:
            has_labels = (
                "ground_truth_label" in train_df.columns
                and train_df["ground_truth_label"].isin(["Normal", "Anomaly"]).sum() >= 2
                and train_df["ground_truth_label"].dropna().nunique() >= 2
            )
            if not has_labels:
                print("[SKIP] Supervised baseline requires both Normal and Anomaly labels in train CSV.")
                continue
            detector = SupervisedBaselineDetector(
                algorithm=cfg.model.supervised_model,
                random_state=cfg.model.random_state,
            )
            save_path = models_dir / "supervised_baseline_engine.joblib"

        engine = DetectionEngine.fit_from_sessions(
            train_sessions_df=train_df,
            detector=detector,
            tfidf_template_max_features=cfg.features.tfidf_template_max_features,
            tfidf_text_max_features=cfg.features.tfidf_text_max_features,
            rare_template_threshold=cfg.features.rare_template_threshold,
            extra_metadata={"train_csv": str(Path(args.train_csv).resolve())},
        )
        engine.save(save_path)
        print(
            f"Trained {detector.name} on {len(train_df):,} sessions "
            f"({len(engine.feature_extractor.feature_names_)} features) -> {save_path}"
        )
        print(f"  Thresholds: {detector.get_thresholds()}")
    return 0


def _cmd_evaluate(args: argparse.Namespace) -> int:
    test_df = load_sessions_csv(args.test_csv)
    models_dir = Path(args.models_dir)
    reports_dir = Path(args.reports_dir)
    reports_dir.mkdir(parents=True, exist_ok=True)

    candidates: list[tuple[str, Path]] = []
    if args.model in ("all", "isolation_forest"):
        candidates.append(("isolation_forest", models_dir / "isolation_forest_engine.joblib"))
    if args.model in ("all", "supervised"):
        candidates.append(("supervised_baseline", models_dir / "supervised_baseline_engine.joblib"))

    eval_results: dict[str, dict] = {}
    for key, model_path in candidates:
        if not model_path.exists():
            print(f"[SKIP] Model artifact not found: {model_path}")
            continue
        engine = DetectionEngine.load(model_path)
        preds_df = engine.predict_dataframe(test_df, explain_all=False)
        thresholds = engine.detector.get_thresholds()
        result = evaluate_predictions(preds_df, model_name=engine.detector.name, thresholds=thresholds)
        eval_results[engine.detector.name] = result

        plot_confusion_matrix(result, reports_dir / f"confusion_matrix_{key}.png")
        plot_score_distribution(
            preds_df,
            thresholds=thresholds,
            model_name=engine.detector.name,
            output_path=reports_dir / f"anomaly_score_distribution_{key}.png",
        )
        export_predictions_csv(preds_df, reports_dir / f"test_predictions_{key}.csv")

        cm = result["confusion_matrix"]
        print(f"\n=== {engine.detector.name} ===")
        print(
            f"Accuracy={result['accuracy']:.4f} | Precision={result['precision']:.4f} | "
            f"Recall={result['recall']:.4f} | F1={result['f1_score']:.4f} | "
            f"ROC-AUC={result['roc_auc']} | PR-AUC={result['pr_auc']}"
        )
        print(
            f"Confusion Matrix: TN={cm['tn']}, FP={cm['fp']}, FN={cm['fn']}, TP={cm['tp']} "
            f"(FPR={result['false_positive_rate']:.4f}, FNR={result['false_negative_rate']:.4f})"
        )
        print(f"Tiers: {result['prediction_tier_counts']}")

    if not eval_results:
        raise FileNotFoundError(f"No trained models found in {models_dir} for selection '{args.model}'.")

    json_path, md_path = export_evaluation_report(
        eval_results,
        output_json=reports_dir / "evaluation_metrics.json",
        output_md=reports_dir / "evaluation_report.md",
    )
    if len(eval_results) >= 1:
        plot_model_comparison(eval_results, reports_dir / "model_comparison.png")

    print(f"\nSaved evaluation report:\n  JSON: {json_path}\n  MD:   {md_path}")
    return 0


def _cmd_detect(args: argparse.Namespace) -> int:
    cfg = load_config()
    engine = DetectionEngine.load(args.model_path)

    templates_path = Path(args.templates_file) if args.templates_file else None
    if templates_path is not None and not templates_path.exists():
        templates_path = None

    parser = LogParser.from_templates_file(templates_path)
    events_df, parse_stats = parser.parse_file(args.log_file, max_lines=args.max_lines)
    if events_df.empty:
        raise ValueError(f"No valid log events found in {args.log_file}")

    sessions_df = build_sessions(
        events_df,
        fallback_window_seconds=cfg.features.fallback_window_seconds,
        trim_tail_seconds=0,
    )
    if args.labels_file:
        labels_df = load_ground_truth_labels(args.labels_file)
        sessions_df = attach_ground_truth_labels(sessions_df, labels_df)

    preds_df = engine.predict_dataframe(sessions_df, explain_all=args.explain_all)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    metadata = {
        "input_log_file": str(Path(args.log_file).resolve()),
        "model_path": str(Path(args.model_path).resolve()),
        "model_name": engine.detector.name,
        "thresholds": engine.detector.get_thresholds(),
        "parse_stats": parse_stats,
        "score_note": "Anomaly scores are uncalibrated model scores, not probabilities.",
    }
    csv_path = export_predictions_csv(preds_df, output_dir / "predictions.csv")
    json_path = export_predictions_json(preds_df, metadata, output_dir / "predictions.json")

    tier_counts = preds_df["predicted_label"].value_counts().to_dict()
    print(f"Analyzed {len(events_df):,} events across {len(preds_df):,} sessions ({engine.detector.name})")
    print(
        f"Summary: Normal={tier_counts.get('Normal', 0)}, "
        f"Suspicious={tier_counts.get('Suspicious', 0)}, "
        f"Anomaly={tier_counts.get('Anomaly', 0)}"
    )

    top_flagged = preds_df.sort_values(by="anomaly_score", ascending=False).head(args.top_k)
    print(f"\nTop {len(top_flagged)} highest-scoring sessions:")
    for _, row in top_flagged.iterrows():
        gt = f" [gt={row['ground_truth_label']}]" if row.get("ground_truth_label") else ""
        print(
            f"  - {row['entity_id']}: {row['predicted_label']} "
            f"(score={row['anomaly_score']:.4f}, conf={row['confidence_indicator']}, "
            f"sev={row['severity_estimate']}){gt}"
        )
        print(f"      {row['explanation']}")

    print(f"\nExported results:\n  CSV:  {csv_path}\n  JSON: {json_path}")
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    cfg = load_config()
    parser = argparse.ArgumentParser(
        prog="bugsentinel",
        description="BugSentinel AI — Core Software Log Anomaly Detection Engine (Phase 1)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="Parse raw logs and build train/test session CSVs")
    p_prep.add_argument("--log-file", required=True, help="Path to raw log file")
    p_prep.add_argument("--labels-file", default=None, help="Optional ground-truth labels CSV")
    p_prep.add_argument("--templates-file", default=None, help="Optional LogHub templates CSV")
    p_prep.add_argument("--output-dir", default=str(cfg.paths.processed_dir))
    p_prep.add_argument("--val-size", type=float, default=0.0)
    p_prep.add_argument("--test-size", type=float, default=cfg.dataset.test_size)
    p_prep.add_argument("--trim-tail-seconds", type=int, default=cfg.dataset.trim_tail_seconds)
    p_prep.add_argument("--max-lines", type=int, default=None)
    p_prep.set_defaults(func=_cmd_prepare)

    p_train = sub.add_parser("train", help="Train anomaly detection model(s)")
    p_train.add_argument(
        "--train-csv", default=str(cfg.paths.processed_dir / "block_sessions_train.csv")
    )
    p_train.add_argument("--models-dir", default=str(cfg.paths.models_dir))
    p_train.add_argument(
        "--model",
        choices=["all", "isolation_forest", "supervised"],
        default="all",
    )
    p_train.set_defaults(func=_cmd_train)

    p_eval = sub.add_parser("evaluate", help="Evaluate trained model(s) on labeled test split")
    p_eval.add_argument(
        "--test-csv", default=str(cfg.paths.processed_dir / "block_sessions_test.csv")
    )
    p_eval.add_argument("--models-dir", default=str(cfg.paths.models_dir))
    p_eval.add_argument("--reports-dir", default=str(cfg.paths.reports_dir))
    p_eval.add_argument(
        "--model",
        choices=["all", "isolation_forest", "supervised"],
        default="all",
    )
    p_eval.set_defaults(func=_cmd_evaluate)

    p_det = sub.add_parser("detect", help="Run anomaly detection on a raw log file")
    p_det.add_argument("--log-file", required=True, help="Path to raw log file to analyze")
    p_det.add_argument(
        "--model-path",
        default=str(cfg.paths.models_dir / "isolation_forest_engine.joblib"),
    )
    p_det.add_argument("--labels-file", default=None, help="Optional labels CSV for comparison")
    p_det.add_argument("--templates-file", default=None, help="Optional LogHub templates CSV")
    p_det.add_argument("--output-dir", default="outputs/demo")
    p_det.add_argument("--max-lines", type=int, default=None)
    p_det.add_argument("--top-k", type=int, default=10)
    p_det.add_argument("--explain-all", action="store_true")
    p_det.set_defaults(func=_cmd_detect)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))
