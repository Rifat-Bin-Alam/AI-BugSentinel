# BugSentinel AI

**Intelligent Software Anomaly Detection & Root Cause Analysis**  
*AI-powered debugging intelligence for developers.*

> **Release:** **`v1.0.0`** — Complete Local-First Web Application, Validated ML Detection Engine & Portfolio Release  
> Powered by the validated `random_forest_v2` production model (`v2.0-20261222_070543`, 255 features) trained on the full 38.7-hour LogHub `HDFS_v1` timeline.

---

## Project Overview

BugSentinel AI is an end-to-end machine learning log anomaly detection platform that replaces brittle `grep ERROR` triage rules with structured behavioral analysis, chronological temporal validation, concept drift auditing, and evidence-grounded explanations — served through a modern **React + TypeScript + FastAPI** web dashboard running **100% locally** on Windows.

- **Real ML Engine (Zero Dummy Models):** Directly wraps the validated scikit-learn `random_forest_v2` production engine through [`BugSentinelEngine`](src/bugsentinel/api.py) with no retraining or JavaScript rewrites.
- **Honest Evaluation & Data Separation:** Clearly separates (1) **Historical `HDFS_v1` Benchmark Results**, (2) **Synthetic Simulation Lab Runs**, and (3) **Actual User-Uploaded Scans**.
- **Privacy First:** Log parsing, ML inference, and scan history remain strictly local on `localhost` via SQLite WAL. No paid cloud service or AI API key is required.

---

## Web Application Features (`v1.0.0`)

- **Dashboard:** Live workspace KPIs, session distribution donut, severity breakdown, scan activity timeline, recent scans/alerts, and a clearly labeled *Offline HDFS_v1 Holdout Benchmark* reference card. Graceful `Backend Offline` banner + Retry controls when the API is unreachable.
- **Log Scanner:** Drag-and-drop or browse `.log` / `.txt` files (UTF-8, max 50 MiB, client + bounded server validation), one-click **Scan Bundled HDFS Sample**, operating-point selector (`balanced_f1`, `high_recall`, `high_precision`), max-line cap, background thread-pool execution with live progress polling, and **Cancel Scan** support.
- **Detection Results & Detail Drawer:** Server-side paginated (`25` / `50` / `100` rows), searchable, sortable, and filterable table showing uncalibrated model scores (`Model Score (Uncal.)`). Click or press `Enter` on any row to open the slide-over **Detail Drawer** (`Escape` to close) with ML feature attribution, z-scores, labeled **Root-Cause Hypotheses (Not Confirmed)**, investigation steps, and observed log events, plus CSV/JSON export.
- **Simulation Lab (`SYNTHETIC ONLY`):** 11 deterministic synthetic scenarios (including *Mixed Normal & Anomalous Activity*, *Missing Lifecycle*, *Repeated Failures*, *Rare Anomalies*, *Synthetic Concept Drift*, *Boundary & Edge-Case Sessions*, and *Malformed & Generic Fallback Logs*) evaluated through the real production engine with confusion matrix, uncalibrated score histogram, precision/recall/F1/FPR metrics, generated-log preview, **Inspect Results**, and CSV/JSON export.
- **Model Insights & Model Comparison:** Live metadata from `models/production_engine.joblib`, validation-tuned operating points, 4-stage feature pipeline overview, real estimator feature importances, full-timeline holdout comparison chart & table, `E21` lifecycle completion shift drift chart, top PSI drifted features, host hardware summary, and honest limitations.
- **Scan History:** Local SQLite WAL persistence with distinct `Real Log` / `Synthetic` badges, search bar, synthetic filter toggle, reopen results, CSV & JSON export, per-row delete, and clear-all confirmation dialog.
- **Settings:** Persistent defaults (operating point, page size, max lines, auto-save, reduced motion), local database size & cleanup controls, and optional masked external AI explanation configuration (explicit opt-in, disabled by default).
- **About:** Project summary, tech stack, model & dataset details, honest limitations, and developer links.

---

## Web Application Screenshots

*All screenshots captured directly from the live `v1.0.0` web application running against the real `random_forest_v2` backend at `1440×900`.*

| View | Screenshot |
| :--- | :--- |
| **Dashboard** | ![BugSentinel AI Dashboard](docs/images/web_01_dashboard.png) |
| **Log Scanner** | ![BugSentinel AI Log Scanner](docs/images/web_02_log_scanner.png) |
| **Detection Results** | ![BugSentinel AI Detection Results](docs/images/web_03_detection_results.png) |
| **Detection Detail & Explanation** | ![BugSentinel AI Detection Detail Drawer](docs/images/web_04_detection_detail.png) |
| **Simulation Lab (Synthetic)** | ![BugSentinel AI Simulation Lab](docs/images/web_05_simulation_lab.png) |
| **Model Insights** | ![BugSentinel AI Model Insights](docs/images/web_06_model_insights.png) |
| **Model Comparison** | ![BugSentinel AI Model Comparison](docs/images/web_07_model_comparison.png) |
| **Scan History** | ![BugSentinel AI Scan History](docs/images/web_08_scan_history.png) |
| **Settings** | ![BugSentinel AI Settings](docs/images/web_09_settings.png) |
| **About** | ![BugSentinel AI About](docs/images/web_10_about.png) |

---

## Architecture & Technology Stack

```mermaid
flowchart LR
    UI["React 18 + TypeScript\nVite 6 + Tailwind CSS\nFramer Motion + Recharts"] -->|"REST /api proxy"| API["FastAPI + Uvicorn\nbackend/main.py"]
    API --> SVC["WebDetectionService\n(thread-safe lock)"]
    API --> JOBS["ScanJobManager\n(ThreadPoolExecutor + cancel)"]
    API --> DB["WebHistoryStore\n(SQLite WAL: scans + settings)"]
    SVC --> ML["BugSentinelEngine\nrandom_forest_v2 (CPU)\nmodels/production_engine.joblib"]
    SVC --> EXP["ExplanationService &\n11 Simulation Scenarios"]
```

- **Frontend (`frontend/`):** React 18, TypeScript, Vite 6 (code-split vendor chunks), Tailwind CSS 3, Framer Motion, Recharts, Lucide React, Vitest + React Testing Library.
- **Backend (`backend/`):** Python 3.11+ (verified on 3.13.14), FastAPI, Uvicorn, Pydantic v2, SQLite WAL, reusing `src/bugsentinel/api.py` and `desktop/app/services/`.
- **ML Engine (`src/bugsentinel/`):** scikit-learn (`RandomForestClassifier`, `IsolationForest`, `HistGradientBoostingClassifier`, `LogisticRegression`), pandas, NumPy, SciPy, joblib, Matplotlib, psutil.

### Project Structure

```text
BugSentinel/
├── backend/                        # FastAPI REST API, async job manager, SQLite WAL store
│   ├── main.py                     # Routes, lifespan loader, security headers, optional SPA mount
│   ├── jobs.py                     # Bounded ThreadPoolExecutor with cancellation support
│   ├── schemas.py                  # Pydantic v2 schemas (app version 1.0.0)
│   ├── services.py                 # Thread-safe ML wrapper, validation, CSV formula escaping
│   ├── storage.py                  # SQLite history, pagination/filtering, masked settings
│   └── web_simulations.py          # Extra boundary & malformed-log web scenarios
├── frontend/                       # React + TypeScript + Vite + Tailwind CSS dashboard
│   ├── vite.config.ts              # /api proxy + manualChunks code splitting
│   ├── vitest.config.ts            # jsdom test runner config
│   └── src/
│       ├── api/                    # Typed client + offline proxy detection
│       ├── components/             # Sidebar (mobile drawer), TopBar, DetailDrawer, UI primitives
│       ├── pages/                  # Dashboard, Scanner, Results, Simulation, Insights, History, Settings, About
│       └── __tests__/              # Vitest + React Testing Library unit tests
├── src/bugsentinel/                # Part 1 core ML engine (preserved untouched)
├── desktop/                        # Part 2 PySide6 desktop app (preserved intact)
├── scripts/                        # Dataset, training, profiling & Windows startup scripts
├── data/sample/                    # Verbatim 15k-line HDFS_v1 sample + labels + templates
├── docs/                           # Architecture, evaluation, deployment, release notes, images
├── tests/                          # Pytest suites (Part 1 ML + Desktop + Backend API)
├── Dockerfile                      # Multi-stage Node 22 + Python 3.11 deployment container
├── render.yaml                     # Optional Render Docker blueprint
├── .env.example                    # Example environment configuration
├── CHANGELOG.md
└── LICENSE                         # MIT License
```

---

## Installation & Local Windows Startup

**Prerequisites:** Python 3.11+, Node.js 18+/22+, and `models/production_engine.joblib` (generated via the Part 1 training/benchmark script below if not already present locally).

```powershell
# 1. Clone repository
git clone https://github.com/Rifat-Bin-Alam/AI-BugSentinel.git
cd AI-BugSentinel

# 2. Set up Python virtual environment & backend dependencies
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt -r requirements-web.txt
pip install -e .

# 3. Install frontend dependencies
cd frontend
npm install
cd ..
```

### Launch on Windows 11

```powershell
# Recommended — One-command launcher (starts backend + frontend, waits for model, opens browser)
.\scripts\start_bugsentinel.ps1
# (or double-click scripts\start_bugsentinel.bat)
```

**Manual / individual scripts:**

```powershell
# Terminal 1 — FastAPI backend (http://127.0.0.1:8000)
.\scripts\start_backend.ps1

# Terminal 2 — React/Vite dashboard (http://localhost:5173)
.\scripts\start_frontend.ps1

# Optional — Verify backend & production model health
.\scripts\check_health.ps1
```

Open **http://localhost:5173** in your browser. See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for single-process production mode (`BUGSENTINEL_SERVE_FRONTEND=1`), Docker, and optional cloud hosting instructions.

---

## 10-Step Demonstration Workflow (Recruiters & Reviewers)

1. Launch BugSentinel AI with `.\scripts\start_bugsentinel.ps1`.
2. Open the **Dashboard** and confirm the green `random_forest_v2` pill in the top bar.
3. Navigate to **Log Scanner**.
4. Upload a supported `.log`/`.txt` HDFS file — or click **Scan Bundled HDFS Sample** (`hdfs_sample.log`, 15,000 lines / 1,396 blocks).
5. Watch live background job progress (or test **Cancel Scan**).
6. Inspect predictions, severity filters, and uncalibrated scores in **Detection Results**.
7. Click any session row (or press `Enter`) to inspect ML feature attribution and root-cause hypotheses in the **Detail Drawer** (`Escape` to close).
8. Review **Model Insights** and the full-timeline **Model Comparison** chart & table, plus **Simulation Lab** (`SYNTHETIC ONLY`).
9. Export detection results via **Export CSV** or **Export JSON**.
10. Open **Scan History** to search, reopen, export, or manage saved local scans.

---

## REST API Overview

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Backend liveness, version (`1.0.0`), and loaded model status |
| `GET` | `/api/model/info` | Sanitized model metadata, feature importances, benchmarks, drift summary |
| `GET` | `/api/dashboard/summary` | Live scan totals (excludes synthetic by default) + offline holdout reference |
| `GET` / `PUT` | `/api/settings` | Read/update persisted local preferences (API keys masked, never plaintext) |
| `POST` | `/api/settings/reset` | Restore safe local defaults and clear any stored API key |
| `POST` | `/api/scans/upload` | Validate & scan uploaded `.log`/`.txt` file (bounded 50 MiB read) |
| `POST` | `/api/scans/sample` | Scan bundled `data/sample/hdfs_sample.log` (sync or async job mode) |
| `GET` / `POST` | `/api/scans/jobs/{job_id}` · `/cancel` | Poll background scan status or cancel cleanly without saving history |
| `GET` | `/api/history` | List/search local scan history (`?include_synthetic=&search=`) |
| `GET` | `/api/history/{scan_id}/results` | Server-side paginated, filtered, sorted detection records |
| `GET` | `/api/history/{scan_id}/results/{entity_id}` | Detailed record, ML feature attribution, and root-cause hypotheses |
| `GET` | `/api/history/{scan_id}/export?format=csv\|json` | Download results (CSV neutralized against formula injection) |
| `DELETE` | `/api/history/{scan_id}` / `/api/history` | Delete one scan or clear all local history |
| `GET` / `POST` | `/api/simulation/scenarios` · `/run` | List and run 11 deterministic synthetic scenarios against the real model |

---

## Dataset, Feature Engineering & Honest Benchmark Results

**Dataset:** LogHub `HDFS_v1` (11.17M raw lines, 575,061 blocks, 38.7h trace; [logpai/loghub](https://github.com/logpai/loghub), [Zenodo](https://zenodo.org/records/8196385/files/HDFS_v1.zip?download=1)). Provenance and schema are in [data/README.md](data/README.md).

**Feature Pipeline (255 features, leak-free):**
1. Structured log parsing & template extraction (`E1`–`E29` with generic app-log fallback).
2. Per-session aggregation (31 behavioral features: duration, burst rate, message length, warnings, fault keywords, entropy).
3. Training-only rarity features (8 unigram, bigram, and boundary rarity metrics fit strictly on the training split).
4. Template occurrence counts, per-session ratios, and L2-normalized TF-IDF unigrams/bigrams.

**Chronological Validation & Drift (`71,883` stride-8 blocks):**
- Train: `43,129` blocks (earliest 60%) · Validation: `14,377` blocks (next 20%, used for model selection and all 3 operating thresholds) · Holdout: `14,377` blocks (final 20%, untouched).
- Substantial temporal drift occurred in Decile 8: normal `E21` block deletion rate dropped from `93.3%` (Train) to `15.1%` (Holdout Decile 8).

| Model | Type | Val PR-AUC | Holdout Prec | Holdout Rec | Holdout F1 | Holdout PR-AUC | FP / FN | Train (s) | Infer (s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`random_forest_v2`** *(production)* | Sup | **1.0000** | **100.00%** | 99.03% | **99.51%** | **1.0000** | **0 / 2** | 2.07 | 0.073 |
| `extra_trees_v2` | Sup | 1.0000 | 100.00% | 98.54% | 99.27% | 1.0000 | 0 / 3 | 2.68 | 0.086 |
| `hist_gradient_boosting_v2` | Sup | 1.0000 | 100.00% | 98.54% | 99.27% | 0.9985 | 0 / 3 | 1.45 | 0.011 |
| `lightgbm_cpu_v2` | Sup | 1.0000 | 97.63% | **100.00%** | 98.80% | 1.0000 | 5 / 0 | 2.99 | 0.029 |
| `xgboost_gpu_v2` *(RTX 3060 CUDA)* | Sup | 1.0000 | 95.77% | 99.03% | 97.37% | 0.9993 | 9 / 2 | 1.37 | 0.047 |
| `xgboost_cpu_v2` | Sup | 1.0000 | 95.77% | 99.03% | 97.37% | 0.9993 | 9 / 2 | 3.09 | 0.015 |
| `logistic_regression_v2` | Sup | 1.0000 | 96.21% | 98.54% | 97.36% | 0.9991 | 8 / 3 | **0.56** | **0.005** |
| `isolation_forest_v2_tuned` | Unsup | 0.5308 | 14.53% | 79.13% | 24.55% | 0.7198 | 959 / 43 | 3.03 | 0.541 |
| `isolation_forest_v1_baseline` | Unsup | 0.5329 | 11.43% | 75.73% | 19.86% | 0.7029 | 1209 / 50 | 1.04 | 0.221 |

Full benchmarking, Phase 1 baseline comparison, threshold trade-offs, and drift findings are documented in [docs/MODEL_EVALUATION.md](docs/MODEL_EVALUATION.md).

---

## Privacy & Security

- **Local by default:** Uploaded logs stay on your machine and are never transmitted to external AI APIs.
- **No code execution:** Uploaded files are decoded strictly as plain UTF-8 text (binary null-byte and `.log`/`.txt` extension checks, bounded `50 MiB` read).
- **Safe exports & headers:** CSV exports neutralize spreadsheet formulas (`=`, `+`, `@`, `\t`, `\r`, unsafe `-`); HTTP responses include `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: no-referrer`.
- **No leaked paths or secrets:** Local filesystem paths are stripped from API metadata, errors, and JSON exports; optional external AI API keys are stored locally in SQLite and returned strictly masked (`••••xxxx`).

---

## Known Limitations

- **HDFS-specific training:** Evaluation metrics apply solely to LogHub `HDFS_v1` (whose ground-truth labels derive from handcrafted rules). They do not establish universal accuracy across unrelated log formats (Kubernetes, web servers, Windows Event Logs).
- **Uncalibrated scores:** Model scores indicate relative anomaly ranking, not calibrated failure probabilities.
- **Truncated / in-flight sessions:** Short prefix slices (such as `data/sample/hdfs_sample.log`) flag incomplete normal blocks because training blocks represent completed lifecycles (`397` anomalies flagged on the 15k-line prefix demo).
- **CPU perturbation overhead:** Generating per-anomaly perturbation attribution takes ~43s for the 15k-line prefix demo (397 flagged blocks) on CPU.
- **No live public cloud URL:** Deployment configs (`Dockerfile`, `render.yaml`) are verified and ready, but the app is not currently hosted publicly.

---

## Testing & Verification Commands

```powershell
# Backend, ML engine & Desktop tests (Pytest)
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m pytest -v

# Frontend unit tests (Vitest + React Testing Library)
npm --prefix frontend test

# Frontend production build
npm --prefix frontend run build

# Performance & memory profiling
.\.venv\Scripts\python.exe scripts/profile_web_performance.py
```

---

## Future Improvements

- Multi-domain training presets (Kubernetes, Nginx, Linux Syslog) alongside HDFS.
- Streaming session-completion windows to cut false positives on in-flight logs.
- Optional user-enabled LLM root-cause summaries via the existing Settings configuration.
- Containerized public demo hosting with persistent artifact storage.

---

## License & Developer

Licensed under the **MIT License** — see [LICENSE](LICENSE).  
Release notes: [CHANGELOG.md](CHANGELOG.md) · [docs/RELEASE_NOTES_v1.0.0.md](docs/RELEASE_NOTES_v1.0.0.md) · [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)

**Rifat Bin Alam**  
- Portfolio: https://rifat-bin-alam.vercel.app/  
- GitHub: https://github.com/Rifat-Bin-Alam/AI-BugSentinel
