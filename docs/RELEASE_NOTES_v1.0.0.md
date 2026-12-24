# BugSentinel AI v1.0.0 — Web Application & Portfolio Release

**Release Date:** 2026-12-24  
**Developer:** Rifat Bin Alam  
**Portfolio:** https://rifat-bin-alam.vercel.app/  
**Repository:** https://github.com/Rifat-Bin-Alam/AI-BugSentinel  
**License:** MIT  

## Highlights

BugSentinel AI **v1.0.0** delivers a complete, tested, local-first **full-stack web application** built on top of the validated Part 1 `random_forest_v2` anomaly detection engine (`v2.0-20261222_070543`, 255 features):

- **8 Interactive Pages:** Dashboard, Log Scanner, Detection Results (+ Detail Drawer), Simulation Lab (11 deterministic scenarios), Model Insights (+ full-timeline Model Comparison table & drift charts), Scan History, Settings, and About.
- **Zero Retraining / Real Inference:** All predictions, scores, and feature attributions come directly from the validated Python `BugSentinelEngine`.
- **Privacy & Security First:** 100% local processing via SQLite WAL; bounded 50 MiB uploads, CSV formula-injection neutralization, security headers, path sanitization, masked optional API key storage, and disabled-by-default external AI settings.
- **One-Command Windows Launch:** `scripts/start_bugsentinel.ps1` (or `.bat`) launches backend + frontend, verifies model health, and opens `http://localhost:5173`.
- **Deployment-Ready:** Includes multi-stage `Dockerfile`, `.dockerignore`, `.env.example`, `render.yaml`, and single-process static SPA serving (`BUGSENTINEL_SERVE_FRONTEND=1`).

## Reported HDFS_v1 Benchmark (Untouched Late-Time Holdout, 14,377 Blocks)

| Model | Val PR-AUC | Precision | Recall | F1 | PR-AUC | FP / FN |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`random_forest_v2` (prod)** | `1.0000` | `100.00%` | `99.03%` | `99.51%` | `1.0000` | `0 / 2` |
| `isolation_forest_v1_baseline` | `0.5329` | `11.43%` | `75.73%` | `19.86%` | `0.7029` | `1209 / 50` |

> *These benchmark results apply exclusively to LogHub `HDFS_v1` (labels from handcrafted rules) and do not establish universal accuracy on unrelated software log formats.*

## Known Limitations

- Trained on LogHub `HDFS_v1`; unrelated log formats (Kubernetes, web servers, Windows Event Logs) require retraining.
- Anomaly scores are uncalibrated ranking values, not probabilities.
- Truncated / in-flight log prefixes generate false positives because training sessions represent completed block lifecycles.
- Perturbation attribution scales with flagged anomaly count (~43s on CPU for the 15k-line prefix sample with 397 flagged blocks).
- Public cloud hosting is documented and containerized, not currently deployed on a live external URL.
