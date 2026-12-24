# BugSentinel AI — Deployment & Hosting Guide

BugSentinel AI is designed to run **100% locally** on Windows 10/11 with zero cloud costs or external API keys. This guide also documents optional single-process production serving and container deployment for portfolio demos.

---

## 1. Recommended Mode: Local Windows 11 Execution

```powershell
# One-command launcher (starts backend + frontend, waits for model load, opens browser)
.\scripts\start_bugsentinel.ps1
# or double-click scripts\start_bugsentinel.bat
```

Individual scripts remain available:
- Backend API: `.\scripts\start_backend.ps1` (`http://127.0.0.1:8000`)
- Frontend UI: `.\scripts\start_frontend.ps1` (`http://localhost:5173`)
- Health check: `.\scripts\check_health.ps1`

**Requirements:** Python 3.11+, Node.js 18+/22+, `models/production_engine.joblib`.  
*(Note: If distributing to users who do not have Python or Node.js installed, Docker or a hosted instance is recommended over manual venv setup.)*

---

## 2. Single-Process Local Production Mode (No Vite Dev Server)

FastAPI can serve the compiled React bundle (`frontend/dist/`) directly alongside `/api/*` endpoints:

```powershell
npm --prefix frontend run build
$env:BUGSENTINEL_SERVE_FRONTEND = "1"
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000** in your browser. All API routes and SPA navigation work on a single origin.

---

## 3. Measured Resource Requirements (Real Profile)

Measured on Windows 11 (AMD Ryzen 5 5600X, 16 GiB RAM, CPU-only inference for `random_forest_v2`):

| Metric | Measured Value |
| :--- | :---: |
| Production model load time | `0.156s` |
| Process RSS before / after model load | `171.6 MB` → `180.0 MB` (`+8.4 MB`) |
| Peak RSS after 45,000-line scan + simulations | `242.0 MB` |
| Concurrent `/api/health` median latency during scan | `15.46 ms` |
| `hdfs_sample.log` (15,000 lines / 1,396 sessions / 397 anomalies) | `42.99s` (includes perturbation attribution) |

**Minimum Container Recommendation:** **1 vCPU, 512 MB RAM** (1 GB RAM recommended for headroom during concurrent large uploads). **No GPU required** because `random_forest_v2` runs natively on CPU.

---

## 4. Docker Deployment

A multi-stage [Dockerfile](../Dockerfile) and [.dockerignore](../.dockerignore) are included:

```bash
# Build image (builds frontend/dist in Node 22 Alpine, runs FastAPI in Python 3.11 Slim)
docker build -t bugsentinel-ai:1.0.0 .

# Run container, mounting your trained model and persistent SQLite volume
docker run --rm -p 8000:8000 \
  -v $(pwd)/models:/app/models:ro \
  -v bugsentinel_data:/app/backend_data \
  -e BUGSENTINEL_WEB_DB=/app/backend_data/web_history.db \
  bugsentinel-ai:1.0.0
```

> **Important:** `models/production_engine.joblib` is gitignored so the repository stays lightweight. Mount it at runtime or copy it during a private CI build.

---

## 5. Optional Cloud Hosting Platforms

| Platform | Suitability | Notes |
| :--- | :---: | :--- |
| **Render** (`render.yaml` included) | **Good** | Starter Docker web service with 1 GB persistent disk at `/data` for SQLite history. Upload `production_engine.joblib` to the mounted disk or fetch from private object storage at boot. |
| **Railway / Fly.io / Small VPS** | **Good** | Straightforward Docker deployment with persistent volume and `PORT` env support. |
| **Vercel Serverless Functions** | **Not Suitable (Backend)** | Free serverless functions have tight bundle/cold-start/execution-timeout limits unsuitable for scikit-learn + joblib + 40s CPU scans with attribution. You *can* host the static `frontend/dist` on Vercel pointing `CORS`/proxy to a Dockerized FastAPI backend elsewhere. |

---

## 6. Environment Variables

See [.env.example](../.env.example):

- `BUGSENTINEL_WEB_DB` — Override SQLite database path (default: `backend_data/web_history.db`).
- `BUGSENTINEL_CORS_ORIGINS` — Comma-separated allowed browser origins.
- `BUGSENTINEL_SERVE_FRONTEND` — Set to `1` to serve `frontend/dist` from FastAPI.
- `PORT` — HTTP listen port (default: `8000`).

---

## 7. Current Public Deployment Status

BugSentinel AI is **deployment-ready** (verified build, Dockerfile, `render.yaml`, and single-process static SPA serving tested locally), and **not currently publicly deployed** on a live cloud URL because Docker/cloud credentials are not provisioned in this environment and the trained `.joblib` binary is kept out of Git.
