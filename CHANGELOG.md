# Changelog

All notable changes to **BugSentinel AI** are documented in this file.

## [1.0.0] — 2026-12-24

### Added (Part 3: Final Web Application, Testing, Deployment & Release)
- **Settings Page & Persistent Backend Config** (`GET/PUT /api/settings`, `POST /api/settings/reset`): Configure default operating point, results page size, max line cap, history preferences, reduced motion, local SQLite storage controls, and optional masked external AI settings (disabled by default; core detection works 100% offline).
- **Async Scan Cancellation** (`POST /api/scans/jobs/{job_id}/cancel`): Cancel queued or running scan jobs cleanly without saving partial results to history.
- **Simulation Lab Expansion (11 Scenarios):** Added `boundary_cases` and `malformed_logs` deterministic web scenarios alongside the 9 core HDFS scenarios, plus direct **Inspect Results** and **CSV/JSON** export actions.
- **Dedicated Model Comparison Table:** Added full 38.7h `HDFS_v1` timeline holdout benchmark table on **Model Insights** highlighting `random_forest_v2`.
- **Scan History Search & JSON Export:** Added search filtering (`?search=...`) and one-click JSON export alongside CSV export.
- **Accessibility & Responsive Polish:** Added slide-over mobile navigation drawer, keyboard support (`Enter`/`Space` on drop zone & result rows, `Escape` closing drawers/modals), ARIA labels/roles, and clickable `Backend Offline` retry pill.
- **One-Click Windows Launcher:** Added `scripts/start_bugsentinel.ps1` and `scripts/start_bugsentinel.bat` that start backend + frontend, wait for model readiness, and open the browser automatically.
- **Deployment Readiness:** Added multi-stage `Dockerfile`, `.dockerignore`, `.env.example`, `render.yaml`, optional single-process SPA serving (`BUGSENTINEL_SERVE_FRONTEND=1`), and [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).
- **Frontend Unit Tests:** Added Vitest + React Testing Library suite (`frontend/src/__tests__/app.test.tsx`).
- **Performance Profiling Script:** Added `scripts/profile_web_performance.py` measuring real model load time, RAM RSS, scan durations, bit-identity verification, and concurrent API latency.

### Security & Hardening
- Bounded upload reads (`MAX_UPLOAD_BYTES + 1`) preventing unbounded RAM allocation, plus client-side 50 MiB file size validation.
- CSV formula-injection neutralization (`'`, prefixing leading `=`, `+`, `@`, `\t`, `\r`, or unsafe `-` text values).
- Security HTTP headers middleware (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`).
- Local filesystem path stripping on API error strings, `/api/model/info`, and JSON exports.
- SQLite WAL mode with busy timeout (`15s`) and masked API key handling (never returned in plaintext).
- Configurable CORS origins via `BUGSENTINEL_CORS_ORIGINS`.

### Fixed
- Fixed `ApiError.isOffline` detection so non-JSON HTTP `5xx` responses from Vite's dev proxy correctly surface the **Backend Offline** banner and Retry button.
- Suppressed noisy `sklearn.utils.parallel.delayed` `UserWarning`s inside `WebDetectionService` (verified bit-identical scores and labels).
- Split vendor chunks in Vite (`recharts`, `motion`, `icons`), reducing the main application chunk from `802 kB` to `93.09 kB` (`22.04 kB` gzip).
- Untracked `frontend/tsconfig.tsbuildinfo` and updated `.gitignore`.

### Preserved (Unchanged)
- Part 1 ML engine (`src/bugsentinel/`), `models/production_engine.joblib` (`random_forest_v2`, `v2.0-20261222_070543`, 255 features), thresholds, evaluation methodology, Part 2 desktop app (`desktop/`), and MIT `LICENSE`.

## [0.3.0] — 2026-12-23
- Initial React + TypeScript + FastAPI web dashboard conversion (`67ee8ca`).

## [0.2.0] — 2026-12-22
- PySide6 Windows desktop application (`be626a7`).
- Full 38.7h `HDFS_v1` timeline benchmark, temporal drift analysis, `BugSentinelEngine` API, and `random_forest_v2` promotion (`1f1f210`).
- Multi-model benchmarking & hardware optimization (`04094d8`).

## [0.1.0] — 2026-12-22
- Initial Phase 1 core AI anomaly detection engine (`01bc4ff`).
