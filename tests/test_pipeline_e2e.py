"""End-to-end CLI pipeline test on a small temporary HDFS log fixture."""

from __future__ import annotations

import json
from pathlib import Path

from bugsentinel.cli import main as cli_main


def test_end_to_end_cli_pipeline(
    sample_hdfs_log_file: Path,
    sample_templates_file: Path,
    sample_labels_file: Path,
    tmp_path: Path,
):
    processed_dir = tmp_path / "processed"
    models_dir = tmp_path / "models"
    reports_dir = tmp_path / "reports"
    outputs_dir = tmp_path / "outputs"

    rc = cli_main(
        [
            "prepare",
            "--log-file",
            str(sample_hdfs_log_file),
            "--labels-file",
            str(sample_labels_file),
            "--templates-file",
            str(sample_templates_file),
            "--output-dir",
            str(processed_dir),
            "--test-size",
            "0.5",
            "--trim-tail-seconds",
            "0",
        ]
    )
    assert rc == 0
    assert (processed_dir / "block_sessions_train.csv").exists()
    assert (processed_dir / "block_sessions_test.csv").exists()

    rc = cli_main(
        [
            "train",
            "--train-csv",
            str(processed_dir / "block_sessions_train.csv"),
            "--models-dir",
            str(models_dir),
            "--model",
            "isolation_forest",
        ]
    )
    assert rc == 0
    assert (models_dir / "isolation_forest_engine.joblib").exists()

    rc = cli_main(
        [
            "evaluate",
            "--test-csv",
            str(processed_dir / "block_sessions_test.csv"),
            "--models-dir",
            str(models_dir),
            "--reports-dir",
            str(reports_dir),
            "--model",
            "isolation_forest",
        ]
    )
    assert rc == 0
    assert (reports_dir / "evaluation_metrics.json").exists()
    assert (reports_dir / "confusion_matrix_isolation_forest.png").exists()

    rc = cli_main(
        [
            "detect",
            "--log-file",
            str(sample_hdfs_log_file),
            "--model-path",
            str(models_dir / "isolation_forest_engine.joblib"),
            "--templates-file",
            str(sample_templates_file),
            "--output-dir",
            str(outputs_dir),
        ]
    )
    assert rc == 0
    assert (outputs_dir / "predictions.csv").exists()
    payload = json.loads((outputs_dir / "predictions.json").read_text(encoding="utf-8"))
    assert payload["summary"]["total_sessions"] == 4
