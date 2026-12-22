# System Architecture — BugSentinel AI (Phase 1)

Phase 1 delivers a modular, testable, CLI-driven anomaly detection engine designed so Phase 2 (desktop UI) and Phase 3 (LLM-assisted root cause analysis & packaging) can build directly on top of the `bugsentinel` Python package without rewriting core logic.

## Pipeline Overview

```mermaid
flowchart LR
    A["Raw Log File\n(.log)"] --> B["LogParser\n(log_parser.py)"]
    T["LogHub Templates\n(optional CSV)"] --> B
    B --> C["Session Builder\n(preprocessing.py)"]
    L["Ground-Truth Labels\n(optional CSV)"] --> C
    C --> D["Chronological Split\n(train / test)"]
    D --> E["LogFeatureExtractor\n(fit on train only)"]
    E --> F["DetectionEngine\n(IsolationForest / LogisticRegression)"]
    F --> G["Model Bundle\n(.joblib)"]
    G --> H["Evaluation\n(metrics + plots)"]
    G --> I["Inference & Explanations\n(CSV / JSON exports)"]
```

## Module Responsibilities

| Module | Path | Responsibility |
| :--- | :--- | :--- |
| Config | `src/bugsentinel/config.py` | Loads JSON config (`config/default_config.json`) into typed dataclasses with `pathlib.Path` resolution relative to repo root. |
| Data Loader | `src/bugsentinel/data_loader.py` | Reads raw log lines, validates official `anomaly_label.csv` schemas, compiles LogHub wildcard templates, loads/saves session CSVs. |
| Log Parser | `src/bugsentinel/log_parser.py` | Parses LogHub HDFS format (with generic application log fallbacks), extracts `block_id`, assigns template IDs, counts tokens and fault keywords. |
| Preprocessing | `src/bugsentinel/preprocessing.py` | Aggregates events into block sessions (or time-window fallback), optional prefix tail trimming, left-joins original labels, performs chronological train/test splits. |
| Feature Engineering | `src/bugsentinel/feature_engineering.py` | Fits `StandardScaler`, training-only template rarity stats, and TF-IDF vectorizers strictly on training data. |
| Detection Engine | `src/bugsentinel/detection_engine.py` | Defines `BaseAnomalyDetector`, `IsolationForestDetector`, `SupervisedBaselineDetector`, perturbation/linear ML explanations, and `DetectionEngine` persistence (`joblib`). |
| Evaluation | `src/bugsentinel/evaluation.py` | Computes accuracy, precision, recall, F1, ROC-AUC, PR-AUC, confusion matrix, FPR/FNR, and generates Matplotlib diagnostic charts. |
| Reporting | `src/bugsentinel/reporting.py` | Exports predictions to CSV and JSON (with metadata & disclaimers) and writes evaluation reports in JSON and Markdown. |
| CLI | `src/bugsentinel/cli.py` | Exposes `prepare`, `train`, `evaluate`, and `detect` subcommands used by both `python -m bugsentinel` and wrapper scripts in `scripts/`. |

## Extensibility Points for Future Phases

- **New detectors:** Subclass `BaseAnomalyDetector` (e.g., Local Outlier Factor, One-Class SVM, or sequence autoencoder) and plug into `DetectionEngine`.
- **Desktop UI (Phase 2):** Import `DetectionEngine.load(...)`, `LogParser`, and `build_sessions(...)` directly from `bugsentinel` and consume the structured `predict_sessions()` dictionaries.
- **Root Cause Intelligence (Phase 3):** Pass the structured `top_features`, `explanation`, and `sample_messages` fields from `predictions.json` into a downstream LLM explainer.
