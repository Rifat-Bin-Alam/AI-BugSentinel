# BugSentinel AI

**Intelligent Software Anomaly Detection & Root Cause Analysis**  
*AI-powered debugging intelligence for developers.*

> **Project Status:** **Part 1 (Core ML Engine) & Part 2 (Windows Desktop Application) Complete**  
> Windows installer / PyInstaller release packaging (Part 3) is intentionally deferred to the final phase.

---

## Desktop Application (Part 2)

BugSentinel AI now ships with a modern **Windows desktop application** built with **Python + PySide6 (Qt)** and dark frosted-glass aesthetics — powered directly by the validated `random_forest_v2` production engine through [`BugSentinelEngine`](src/bugsentinel/api.py) with **zero retraining or dummy models**.

### Desktop Features

- **Frosted-Glass Dark Developer UI:** Deep navy/obsidian translucent panels, refined cyan/violet/blue accents, collapsible animated navigation sidebar, custom vector logo, native Windows dark title bar, and live theme customization.
- **Dashboard:** Real-time KPIs and Matplotlib charts (session distribution, severity breakdown, scan activity timeline) derived strictly from local SQLite scan history, attractive empty state, recent anomaly alerts, and a clearly labeled *Historical HDFS_v1 Holdout Benchmark* card.
- **Scan Logs:** Drag-and-drop single/batch `.log`/`.txt` files or folders, file previews, operating-point selector, background `QThread` worker (`pause` / `resume` / `cancel`), live progress, and safe malformed/empty-file handling.
- **Detection Results & Explanation Inspector:** Sortable/filterable results table with search, prediction/severity filters, uncalibrated anomaly score bar, contributing ML features, observed log events, clearly labeled **Root-Cause Hypotheses**, investigation steps, optional external AI summary (disabled by default; works 100% offline), and CSV/JSON export.
- **Simulation Lab:** Deterministic synthetic HDFS scenario generator (9 scenarios including *Missing Lifecycle*, *Repeated Failures*, *Rare Anomalies*, *Mixed Workload*, and *Synthetic Concept Drift*), clearly marked **`SYNTHETIC DATA ONLY`**, evaluated through the real production engine with live confusion matrix, score distribution, and precision/recall/F1/FPR metrics.
- **Model Insights:** Live metadata from `production_engine.joblib`, real top feature importances, full-timeline model comparison chart, temporal drift overview, hardware specs, and honest HDFS-specific generalization caveats.
- **Detection History & Settings:** Local SQLite persistence (zero external uploads), reopen/export/delete/clear with confirmation, live theme switching, model switcher, masked optional AI API configuration, and a polished About page.

### Desktop Screenshots

![BugSentinel AI Dashboard](docs/screenshots/01_dashboard.png)

![Scan Logs Workflow](docs/screenshots/02_scan_logs.png)

![Detection Results & AI Explanation Inspector](docs/screenshots/03_detection_results.png)

![Simulation Lab (Synthetic Data Only)](docs/screenshots/04_simulation_lab.png)

![Model Insights & Drift Analysis](docs/screenshots/05_model_insights.png)

![About BugSentinel AI](docs/screenshots/06_about.png)

### Running the Desktop Application

```powershell
# Activate virtual environment
.venv\Scripts\Activate.ps1

# Install desktop dependencies (PySide6-Essentials)
pip install -r requirements-desktop.txt

# Launch BugSentinel AI Desktop
python desktop/main.py
```

*(Note: Ensure `models/production_engine.joblib` exists from the Part 1 benchmark run, or select any saved `.joblib` model in Settings.)*

### Desktop Architecture

```text
desktop/
├── main.py                         # High-DPI launcher & logging bootstrap
├── assets/benchmarks/              # Reference Part 1 benchmark CSV & drift JSON
└── app/
    ├── paths.py                    # PyInstaller-safe resource/data paths
    ├── theme.py                    # Dark frosted-glass palette, QSS, DWM dark title bar
    ├── navigation.py               # Collapsible sidebar & custom vector emblem
    ├── main_window.py              # Gradient backdrop, top bar, 8-page shell, toast
    ├── widgets/                    # GlassCard, MetricCard, StatusBadge, ChartCanvas, LogDropZone
    ├── pages/                      # Dashboard, Scan, Results, Simulation, Insights, History, Settings, About
    ├── services/                   # DetectionService, ExplanationService, SimulationService, HistoryService, SettingsService
    └── workers/                    # ScanWorker & SimulationWorker (QThread)
```

---

## Core ML Engine Overview (Part 1)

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

### Full 38.7-Hour Timeline Robustness Benchmark (`71,883` Blocks: `43.1k` Train / `14.4k` Val / `14.4k` Later-Time Holdout)

Model selection and all 3 operating-point thresholds (`high_recall`, `balanced_f1`, `high_precision`) were chosen **strictly on Validation (Deciles 6–7)**. Holdout (**Deciles 8–9**, severe `E21` deletion-rate drift from `93.3%` down to `15.1%` in Decile 8) remained completely untouched:

| Model | Type | Val PR-AUC | Holdout Prec | Holdout Rec | Holdout F1 | Holdout PR-AUC | TN | FP | FN | TP | Train (s) | Infer (s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`random_forest_v2`** *(production)* | Sup | **1.0000** | **1.0000** | 0.9903 | **0.9951** | **1.0000** | 14171 | **0** | 2 | 204 | 2.07 | 0.073 |
| `extra_trees_v2` | Sup | 1.0000 | 1.0000 | 0.9854 | 0.9927 | 1.0000 | 14171 | 0 | 3 | 203 | 2.68 | 0.086 |
| `hist_gradient_boosting_v2` | Sup | 1.0000 | 1.0000 | 0.9854 | 0.9927 | 0.9985 | 14171 | 0 | 3 | 203 | 1.45 | 0.011 |
| `lightgbm_cpu_v2` | Sup | 1.0000 | 0.9763 | **1.0000** | 0.9880 | 1.0000 | 14166 | 5 | **0** | **206** | 2.99 | 0.029 |
| `xgboost_gpu_v2` *(RTX 3060 CUDA)* | Sup | 1.0000 | 0.9577 | 0.9903 | 0.9737 | 0.9993 | 14162 | 9 | 2 | 204 | 1.37 | 0.047 |
| `xgboost_cpu_v2` | Sup | 1.0000 | 0.9577 | 0.9903 | 0.9737 | 0.9993 | 14162 | 9 | 2 | 204 | 3.09 | 0.015 |
| `logistic_regression_v2` | Sup | 1.0000 | 0.9621 | 0.9854 | 0.9736 | 0.9991 | 14163 | 8 | 3 | 203 | **0.56** | **0.005** |
| `isolation_forest_v2_tuned` | Unsup | 0.5308 | 0.1453 | 0.7913 | 0.2455 | 0.7198 | 13212 | 959 | 43 | 163 | 3.03 | 0.541 |
| `isolation_forest_v1_baseline` | Unsup | 0.5329 | 0.1143 | 0.7573 | 0.1986 | 0.7029 | 12962 | 1209 | 50 | 156 | 1.04 | 0.221 |

- **Zero-shot ultra-rare unseen anomaly types (`11, 17, 23, 24, 28, 30`):** `random_forest_v2` caught **`11 / 12` (`91.67%`)**; `isolation_forest_v1_baseline` flagged **`11 / 12` (`91.67%`)** across `Anomaly + Suspicious`.
- **Desktop Integration API:**

```python
from bugsentinel import BugSentinelEngine

engine = BugSentinelEngine.load("models/production_engine.joblib")
metadata = engine.get_model_metadata()
result = engine.predict_log_file("data/sample/hdfs_sample.log", operating_point="balanced_f1")
```

> **Important:** Anomaly scores and confidence indicators are **uncalibrated model outputs**, not calibrated probabilities. Full temporal drift analysis and limitations are in [docs/MODEL_EVALUATION.md](docs/MODEL_EVALUATION.md).

### Full-Timeline Benchmark & Drift Commands

```bash
# Optional boosting + CUDA libraries (CPU-only machines work without these)
pip install -r requirements-optional.txt

# Extract full 38.7h HDFS_v1 timeline (chronological stride=8) + rare unseen stress blocks
python scripts/download_dataset.py --mode full-timeline --stride 8

# Prepare chronological 60/20/20 Train/Val/Test split
python scripts/prepare_dataset.py \
  --log-file data/raw/hdfs_v1/HDFS_full_timeline_stride8.log \
  --labels-file data/raw/hdfs_v1/anomaly_label.csv \
  --templates-file data/raw/hdfs_v1/HDFS.log_templates.csv \
  --output-dir data/processed_full_timeline \
  --val-size 0.20 --test-size 0.20 --trim-tail-seconds 0

# Run validation-ranked benchmark, drift audit, and rare-type zero-shot test
python scripts/benchmark_models.py --data-dir data/processed_full_timeline
```

### Diagnostic Plots

![Temporal Drift Analysis](docs/images/drift_analysis_phases.png)

![Full-Timeline Model Comparison](docs/images/full_timeline_model_comparison.png)

![Full-Timeline Precision-Recall Curves](docs/images/full_timeline_pr_curves.png)

![Production Model Holdout Confusion Matrix](docs/images/confusion_matrix_production_holdout.png)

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
