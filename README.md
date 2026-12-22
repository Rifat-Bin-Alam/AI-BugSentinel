# BugSentinel AI

**Intelligent Software Anomaly Detection & Root Cause Analysis**  
*AI-powered debugging intelligence for developers.*

> **Project Status:** Phase 1 Complete — **Core AI Detection Engine**  
> Desktop UI (Phase 2) and LLM-powered Root Cause Analysis / Windows packaging (Phase 3) are intentionally deferred to later phases.

---

## Overview

Software systems generate thousands to millions of log lines per hour. Manually scanning raw logs to spot subtle failures, rare event sequences, or silent degradations is slow and error-prone.

**BugSentinel AI (Phase 1)** is a clean, beginner-friendly, reproducible machine learning engine that:

- Reads real-world raw log files (LogHub HDFS format + generic application log fallbacks).
- Parses unstructured log lines into structured events and extracts normalized templates.
- Groups events into behavioral sessions (by HDFS `BlockId`, or chronological time windows when block IDs are absent).
- Extracts **leak-free behavioral + TF-IDF features** fit strictly on training data.
- Detects anomalies using **Scikit-learn Isolation Forest** (unsupervised primary engine) and includes a **Logistic Regression** supervised baseline for comparison.
- Outputs clear 3-tier classifications (`Normal`, `Suspicious`, `Anomaly`), uncalibrated anomaly scores, confidence indicators, and severity estimates.
- Explains *why* a session was flagged using **ML-based perturbation attribution** (measuring how each deviated feature shifts the model's score).
- Evaluates performance against ground-truth labels with Accuracy, Precision, Recall, F1, ROC-AUC, PR-AUC, Confusion Matrix, and diagnostic Matplotlib plots.
- Exports detection results to **CSV** and **JSON**.

---

## Problem Statement

Developers often rely on brittle regex rules (`grep ERROR`) to triage logs. Static rules miss novel failure patterns, silent hangs, abnormal event frequencies, and rare template sequences that never explicitly say `ERROR`. BugSentinel AI replaces rule-only scanning with a real, modular machine learning pipeline trained on real distributed-system logs.

---

## Dataset Source

BugSentinel AI uses the publicly available **LogHub `HDFS_v1`** dataset:

- **Source Repository:** https://github.com/logpai/loghub
- **Zenodo Archive:** https://zenodo.org/records/8196385/files/HDFS_v1.zip?download=1
- **Citations:** Xu et al., *Detecting Large-Scale System Problems by Mining Console Logs* (SOSP 2009); Zhu et al., *Loghub: A Large Collection of System Log Datasets for AI-driven Log Analytics* (ISSRE 2023).

A small verbatim sample (`data/sample/`, `15,000` raw lines, `1,396` blocks: `1,363` Normal / `33` Anomaly, `~2.03 MiB`) is included in the repository for quick local testing. Full documentation and checksum instructions are in [data/README.md](data/README.md).

Raw datasets (`data/raw/`), processed splits (`data/processed/`), and trained model binaries (`models/`) are gitignored so the repository stays lightweight.

---

## System Architecture

```mermaid
flowchart LR
    A["Raw Logs\n(.log)"] --> B["LogParser\n(structured events)"]
    B --> C["Session Aggregation\n(BlockId / time window)"]
    C --> D["Chronological Split\n(70% train / 30% test)"]
    D --> E["LogFeatureExtractor\n(behavioral + rarity + TF-IDF)"]
    E --> F["DetectionEngine\n(IsolationForest / Baseline)"]
    F --> G["Model Evaluation\n(metrics + plots)"]
    F --> H["Inference & Explanations\n(CSV / JSON export)"]
```

See [docs/architecture.md](docs/architecture.md), [docs/feature_engineering.md](docs/feature_engineering.md), and [docs/evaluation_methodology.md](docs/evaluation_methodology.md) for details.

### Project Structure

```text
BugSentinel/
├── config/
│   └── default_config.json         # Configurable paths, features, and model settings
├── data/
│   ├── README.md                   # Dataset provenance, schema, and download guide
│   └── sample/                     # Verbatim 15k-line HDFS_v1 sample + labels + templates
├── docs/
│   ├── architecture.md
│   ├── feature_engineering.md
│   ├── evaluation_methodology.md
│   └── images/                     # Actual evaluation charts from the 250k-line run
├── scripts/
│   ├── download_dataset.py         # Zenodo HTTP-Range subset/full downloader
│   ├── prepare_dataset.py          # Parsing, sessionization, chronological split
│   ├── train_model.py              # Train Isolation Forest & supervised baseline
│   ├── evaluate_model.py           # Evaluate on held-out test split + generate plots
│   └── detect_anomalies.py         # Run inference on any log file & export CSV/JSON
├── src/bugsentinel/
│   ├── config.py
│   ├── data_loader.py
│   ├── log_parser.py
│   ├── preprocessing.py
│   ├── feature_engineering.py
│   ├── detection_engine.py
│   ├── evaluation.py
│   ├── reporting.py
│   ├── cli.py
│   └── __main__.py
├── tests/                          # Pytest unit and end-to-end tests
├── pyproject.toml
├── requirements.txt
└── LICENSE                         # MIT License
```

---

## Installation

**Requirements:** Python 3.11+ (verified on Python 3.13.14 on Windows).

```bash
git clone https://github.com/Rifat-Bin-Alam/AI-BugSentinel.git
cd AI-BugSentinel

python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install --upgrade pip
pip install -r requirements.txt
pip install -e .
```

---

## Quick Demo (Exact Terminal Commands)

### 1. Download the Reproducible LogHub `HDFS_v1` Subset (250,000 lines)

```bash
python scripts/download_dataset.py --mode subset --max-lines 250000 --also-create-sample --sample-lines 15000
```

### 2. Prepare Structured Sessions & Chronological Train/Test Splits

```bash
python scripts/prepare_dataset.py \
  --log-file data/raw/hdfs_v1/HDFS_subset.log \
  --labels-file data/raw/hdfs_v1/anomaly_label.csv \
  --templates-file data/raw/hdfs_v1/HDFS.log_templates.csv \
  --output-dir data/processed \
  --test-size 0.30 \
  --trim-tail-seconds 120
```

### 3. Train Detection Models

```bash
python scripts/train_model.py --model all
```

### 4. Evaluate on the Held-Out Test Split

```bash
python scripts/evaluate_model.py --model all
```

### 5. Run Anomaly Detection & Export CSV/JSON

```bash
python scripts/detect_anomalies.py \
  --log-file data/sample/hdfs_sample.log \
  --labels-file data/sample/hdfs_sample_labels.csv \
  --templates-file data/sample/hdfs_templates.csv \
  --output-dir outputs/demo \
  --top-k 8
```

*(You can also run the same workflow using `python -m bugsentinel prepare|train|evaluate|detect ...` or using only the committed `data/sample/` files without downloading the 250k subset.)*

### 6. Run Tests

```bash
pytest -v
```

---

## Actual Evaluation Results

Full benchmarking methodology, root-cause analysis of Phase 1 prefix truncation, leakage checks, hardware utilization, and threshold trade-offs are documented in [docs/MODEL_EVALUATION.md](docs/MODEL_EVALUATION.md).

### Phase 1 Baseline (Truncated 250k-Line Prefix, `5,490` Test Blocks)

| Model | Precision | Recall | F1 | ROC-AUC | PR-AUC | TN | FP | FN | TP |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `isolation_forest` (unsupervised) | 0.9845 | 0.4686 | 0.6350 | 0.7556 | 0.5751 | 5217 | 2 | 144 | 127 |
| `supervised_logistic_regression` | 0.2568 | 0.5535 | 0.3509 | 0.7789 | 0.5699 | 4785 | 434 | 121 | 150 |

*(Inspection revealed `130 / 271` test anomalies had identical normal 13-event prefixes inside the first 250k lines because their actual failures happened hours later.)*

### Optimized Complete-Lifecycle Benchmark (`50,000` Blocks: `30k` Train / `10k` Val / `10k` Test)

Chronological split with zero entity overlap, zero missing values, and validation-only threshold tuning:

| Model | Type | Precision | Recall | F1 | ROC-AUC | PR-AUC | TN | FP | FN | TP | Train (s) | Infer (s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `isolation_forest_v1_baseline` | Unsup | 1.0000 | 0.5474 | 0.7075 | 0.9153 | **0.8621** | 9631 | 0 | 167 | 202 | 0.83 | 0.140 |
| `isolation_forest_v2_tuned` | Unsup | 0.8076 | **0.7507** | **0.7781** | **0.9269** | 0.8277 | 9565 | 66 | 92 | 277 | 2.00 | 0.258 |
| `local_outlier_factor_v2` | Unsup | 0.0357 | 0.2791 | 0.0633 | 0.3563 | 0.0426 | 6851 | 2780 | 266 | 103 | 6.25 | 1.059 |
| `logistic_regression_v2` *(best)* | Sup | **1.0000** | **1.0000** | **1.0000** | **1.0000** | **1.0000** | 9631 | 0 | 0 | 369 | **0.26** | **0.004** |
| `random_forest_v2` | Sup | 1.0000 | 0.9973 | 0.9986 | 1.0000 | 1.0000 | 9631 | 0 | 1 | 368 | 1.22 | 0.071 |
| `extra_trees_v2` | Sup | 1.0000 | 0.9973 | 0.9986 | 1.0000 | 1.0000 | 9631 | 0 | 1 | 368 | 1.29 | 0.072 |
| `hist_gradient_boosting_v2` | Sup | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 9631 | 0 | 0 | 369 | 2.98 | 0.028 |
| `lightgbm_cpu_v2` | Sup | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 9631 | 0 | 0 | 369 | 1.44 | 0.024 |
| `xgboost_cpu_v2` | Sup | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 9631 | 0 | 0 | 369 | 2.24 | 0.011 |
| `xgboost_gpu_v2` *(RTX 3060 CUDA)* | Sup | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 9631 | 0 | 0 | 369 | 1.08 | 0.031 |

> **Important:** `HDFS_v1` labels were generated by handcrafted rules over complete block lifecycles, which explains why supervised models achieve `1.0000` once truncation is removed. For unlabeled/zero-label log sources, `isolation_forest` remains the primary unsupervised engine. Anomaly scores are **uncalibrated model outputs**, not calibrated probabilities.

### Optional GPU & Gradient Boosting Benchmark Commands

```bash
# Optional boosting + CUDA libraries (CPU-only machines work without these)
pip install -r requirements-optional.txt

# Extract complete lifecycles for 50,000 HDFS blocks
python scripts/download_dataset.py --mode complete-blocks --num-blocks 50000

# Prepare chronological 60/20/20 Train/Val/Test split
python scripts/prepare_dataset.py \
  --log-file data/raw/hdfs_v1/HDFS_complete_50k_blocks.log \
  --labels-file data/raw/hdfs_v1/anomaly_label.csv \
  --templates-file data/raw/hdfs_v1/HDFS.log_templates.csv \
  --output-dir data/processed_complete \
  --val-size 0.20 --test-size 0.20 --trim-tail-seconds 0

# Run full 10-model benchmark with validation-only threshold tuning & hardware profiling
python scripts/benchmark_models.py --data-dir data/processed_complete --threshold-strategy max_f1
```

### Diagnostic Plots

![Benchmark Model Comparison](docs/images/benchmark_model_comparison.png)

![Precision-Recall Curves](docs/images/pr_curves_comparison.png)

![Isolation Forest Threshold Trade-Off](docs/images/threshold_tradeoff_isolation_forest.png)

---

## Known Limitations

- **Truncated / in-flight sessions:** Running a model trained on completed blocks directly on a short prefix slice (such as `data/sample/hdfs_sample.log` with `trim_tail_seconds=0`) flags many normal in-progress blocks as short anomalies (`393` false positives in the 15k-line prefix demo because blocks at the end of the file had only 2–4 events). Streaming inference in later phases should track session completion state or timeout windows.
- **Conservative recall on Isolation Forest:** The 97th-percentile threshold achieves very high precision (`0.9845`, only 2 FPs) but misses `144` of `271` anomalies (`FNR = 0.5314`).
- **Uncalibrated scores:** Anomaly scores and confidence tiers indicate relative distance from the training decision boundary, not true failure probabilities.
- **Single benchmark domain:** Phase 1 models are trained and evaluated on a `250,000`-line prefix of LogHub `HDFS_v1` (out of 11.17M total lines). Generalization to unrelated log formats (Kubernetes, web servers, Windows Event Logs) requires retraining on domain-specific logs.

---

## 3-Phase Roadmap

- **Phase 1 — Core AI Detection Engine (Complete):** Structured log parsing, leak-free feature engineering, Isolation Forest + supervised baseline, evaluation pipeline, ML-based explanations, CSV/JSON exports, pytest suite, and CLI demo.
- **Phase 2 — Desktop Application & Interactive Triage (Planned):** Local desktop UI for drag-and-drop log analysis, interactive score threshold tuning, filtering, and visual session inspection.
- **Phase 3 — LLM Root Cause Analysis & Windows Packaging (Planned):** Optional LLM-assisted root cause summaries, remediation suggestions, and packaged Windows executable distribution.

---

## License

This project is licensed under the **MIT License** — see [LICENSE](LICENSE).

---

## Developer

**Rifat Bin Alam**  
- Portfolio: https://rifat-bin-alam.vercel.app/  
- GitHub: https://github.com/Rifat-Bin-Alam
