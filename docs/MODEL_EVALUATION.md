# Model Evaluation, Drift Analysis & Robustness Report — BugSentinel AI

This report documents the full evolutionary validation of BugSentinel AI — from the initial Phase 1 baseline, through the temporal drift audit that exposed concept drift on a 50k-block prefix, to the final **full 38.7-hour `HDFS_v1` timeline benchmark** with strict validation-only selection, independent later-time holdout testing, and a desktop-ready inference API.

> **Artifact Preservation:**
> - Phase 1 baseline: `models/baseline_v1/` (untouched)
> - Selected production model (full timeline, validation-ranked): `models/production_engine.joblib` (`random_forest_v2`)
> - Best unsupervised model (full timeline, validation-ranked): `models/isolation_forest_v2_engine.joblib` (`isolation_forest_v1_baseline`)
> - Versioned experiment snapshots: `models/experiments/<run_id>/`

---

## 1. Hardware & Software Environment

| Component | Detected Specification |
| :--- | :--- |
| OS | Windows 11 |
| Python | 3.13.14 (`.venv`) |
| CPU | AMD Ryzen 5 5600X (6 physical cores / 12 logical threads) |
| RAM | 15.92 GiB DDR4 |
| GPU | NVIDIA GeForce RTX 3060 (12,288 MiB VRAM, Driver 621.01) |
| Storage | NVMe SSD |
| Core ML | `scikit-learn 1.10.0`, `numpy 2.5.5`, `pandas 3.1.2`, `scipy 1.18.1` |
| Optional Boosting / GPU | `xgboost 3.5.0` (**CUDA verified**), `lightgbm 4.7.0`, `psutil 7.2.2` |

---

## 2. Historical Progression (Why Full-Timeline Training Mattered)

| Stage | Dataset Window | Model | Prec | Rec | F1 | ROC-AUC | PR-AUC | FP | FN |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Phase 1 Baseline | First 250k lines (right-censored) | `isolation_forest` | 0.9845 | 0.4686 | 0.6350 | 0.7556 | 0.5751 | 2 | 144 |
| 50k Complete Audit | First 50k blocks → **30h-later holdout** | `logistic_regression_v2` | 0.0151 | 1.0000 | 0.0298 | 0.9801 | 0.2772 | 4892 | 0 |
| 50k Complete Audit | First 50k blocks → **30h-later holdout** | `xgboost_gpu_v2` | 0.3348 | 1.0000 | 0.5017 | 0.9970 | 0.9182 | 149 | 0 |
| **Final Full-Timeline** | **Full 38.7h (Deciles 0–5 → 8–9 holdout)** | **`random_forest_v2`** | **1.0000** | **0.9903** | **0.9951** | **1.0000** | **1.0000** | **0** | **2** |
| **Final Full-Timeline** | **Full 38.7h (Deciles 0–5 → 8–9 holdout)** | **`xgboost_gpu_v2` (CUDA)** | **0.9577** | **0.9903** | **0.9737** | **1.0000** | **0.9993** | **9** | **2** |

### Why Earlier Models Drifted
1. **Right-censoring (Phase 1):** `130 / 271` (`48.0%`) of Phase 1 test anomalies had identical normal 13-event prefixes inside the first 250k lines.
2. **Lifecycle concept drift (50k audit):** The first 50k blocks only spanned early hours where ~100% of normal blocks completed deletion (`E21`, `~19.3` events/block). Thirty hours later (near the end of the 38.7h trace), most normal blocks had **not been deleted yet** (`~13.3` events/block), causing `logistic_regression_v2` to emit `4,892` false positives.
3. **Missing anomaly types:** The first 50k blocks contained only `12 / 26` official HDFS anomaly `Type` codes.

---

## 3. Full-Timeline Dataset & Validation Strategy

`scripts/download_dataset.py --mode full-timeline --stride 8` applies a purely unbiased chronological stride (`every 8th block`) across all `575,061` blocks in `HDFS_v1`:

- **Total extracted:** `71,883` unique blocks / `1,397,131` complete-lifecycle raw log lines (`0` skipped).
- **Train (60%, Deciles 0–5):** `43,129` blocks (`41,788` Normal, `1,341` Anomaly; `3.11%` fail rate; `19` official anomaly types).
- **Validation (20%, Deciles 6–7):** `14,377` blocks (`13,881` Normal, `496` Anomaly; `3.45%` fail rate). **Used strictly for model ranking and threshold selection.**
- **Independent Later-Time Holdout (20%, Deciles 8–9):** `14,377` blocks (`14,171` Normal, `206` Anomaly; `1.43%` fail rate; includes unseen anomaly type `10`). **Completely untouched during training, selection, and tuning.**
- **Zero-Shot Ultra-Rare Stress Set:** `12` blocks (`634` raw lines) covering the `6` ultra-rare official anomaly types (`11, 17, 23, 24, 28, 30`) absent from the stride sample.

**Integrity checks verified:** `0` duplicate `BlockId`s, `0` cross-split block overlap, `0` label/ID features in `X`, `0` test anomalies matching a normal sequence.

---

## 4. Quantitative Temporal Drift Analysis

Full report: `reports/drift/drift_analysis_report.md`.

| Phase | Sessions | Normal | Anomaly | Fail % | Normal `E21` Deleted % | Normal Median Events | Normal Mean Dur (s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Train (Early + Transition) | 43,129 | 41,788 | 1,341 | 3.11% | 93.3% | 19.0 | 26,098.5 |
| Val (Mixed) | 14,377 | 13,881 | 496 | 3.45% | 89.6% | 19.0 | 5,344.7 |
| **Holdout (Late, D8–D9)** | **14,377** | **14,171** | **206** | **1.43%** | **40.0%** | **13.0** | **989.7** |
| Holdout Decile 8 *(severe drift)* | 7,188 | 7,081 | 107 | 1.49% | **15.1%** | **13.0** | 636.5 |
| Holdout Decile 9 *(late mixed)* | 7,188 | 7,089 | 99 | 1.38% | 64.9% | 19.0 | 1,342.0 |

**Top drifted features (PSI, Train vs. Holdout):** `duration_seconds` (`8.5130`), `max_inter_event_seconds` (`8.4478`), `events_per_second` (`8.4347`), `mean_inter_event_seconds` (`8.4312`), `warn_ratio` (`4.0329`), `template_entropy` (`3.7629`), `mean_numeric_token_count` (`3.3788`), `unique_pid_count` (`3.2996`), `unique_template_count` (`3.2458`), `event_count` (`3.1454`).

![Temporal Drift Analysis Across Workload Phases](images/drift_analysis_phases.png)

---

## 5. Full-Timeline Model Comparison (Strict Validation-Only Selection)

Run ID: `20261222_070543` (`reports/full_timeline/benchmark_summary.csv`). Selection ranks strictly by `(val_pr_auc, val_f1, val_recall, -infer_sec)`.

| Model | Type | Val PR-AUC | Val F1 | Holdout Prec | Holdout Rec | Holdout F1 | Holdout ROC | Holdout PR-AUC | TN | FP | FN | TP | FPR | Train (s) | Infer (s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`random_forest_v2`** *(selected)* | Sup | **1.0000** | **1.0000** | **1.0000** | 0.9903 | **0.9951** | **1.0000** | **1.0000** | **14171** | **0** | 2 | 204 | **0.0000** | 2.07 | 0.073 |
| `extra_trees_v2` | Sup | 1.0000 | 1.0000 | 1.0000 | 0.9854 | 0.9927 | 1.0000 | 1.0000 | 14171 | 0 | 3 | 203 | 0.0000 | 2.68 | 0.086 |
| `hist_gradient_boosting_v2` | Sup | 1.0000 | 0.9990 | 1.0000 | 0.9854 | 0.9927 | 1.0000 | 0.9985 | 14171 | 0 | 3 | 203 | 0.0000 | 1.45 | 0.011 |
| `lightgbm_cpu_v2` | Sup | 1.0000 | 0.9990 | 0.9763 | **1.0000** | 0.9880 | 1.0000 | 1.0000 | 14166 | 5 | **0** | **206** | 0.0004 | 2.99 | 0.029 |
| `xgboost_gpu_v2` (CUDA) | Sup | 1.0000 | 0.9990 | 0.9577 | 0.9903 | 0.9737 | 1.0000 | 0.9993 | 14162 | 9 | 2 | 204 | 0.0006 | 1.37 | 0.047 |
| `xgboost_cpu_v2` | Sup | 1.0000 | 0.9990 | 0.9577 | 0.9903 | 0.9737 | 1.0000 | 0.9993 | 14162 | 9 | 2 | 204 | 0.0006 | 3.09 | 0.015 |
| `logistic_regression_v2` | Sup | 1.0000 | 0.9990 | 0.9621 | 0.9854 | 0.9736 | 1.0000 | 0.9991 | 14163 | 8 | 3 | 203 | 0.0006 | **0.56** | **0.005** |
| `isolation_forest_v2_tuned` | Unsup | 0.5308 | 0.5373 | 0.1453 | 0.7913 | 0.2455 | 0.8796 | 0.7198 | 13212 | 959 | 43 | 163 | 0.0677 | 3.03 | 0.541 |
| `isolation_forest_v1_baseline` | Unsup | **0.5329** | 0.5010 | 0.1143 | 0.7573 | 0.1986 | 0.8790 | 0.7029 | 12962 | 1209 | 50 | 156 | 0.0853 | 1.04 | 0.221 |

![Full-Timeline Model Comparison](images/full_timeline_model_comparison.png)

![Full-Timeline Precision-Recall Curves](images/full_timeline_pr_curves.png)

---

## 6. Per-Phase Holdout Breakdown & Zero-Shot Stress Test

### Per-Phase Evaluation (`balanced_f1` operating point)

| Model | Phase | Precision | Recall | F1 | PR-AUC | TN | FP | FN | TP |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`random_forest_v2`** | **Decile 8 (severe drift, 15.1% E21)** | **1.0000** | **0.9813** | **0.9906** | **1.0000** | 7081 | **0** | 2 | 105 |
| **`random_forest_v2`** | **Decile 9 (late mixed, 64.9% E21)** | **1.0000** | **1.0000** | **1.0000** | **1.0000** | 7089 | **0** | **0** | **99** |
| `xgboost_gpu_v2` | Decile 8 (severe drift) | 0.9545 | 0.9813 | 0.9677 | 0.9983 | 7076 | 5 | 2 | 105 |
| `xgboost_gpu_v2` | Decile 9 (late mixed) | 0.9612 | 1.0000 | 0.9802 | 1.0000 | 7085 | 4 | 0 | 99 |
| `lightgbm_cpu_v2` | Decile 8 (severe drift) | 0.9640 | 1.0000 | 0.9817 | 1.0000 | 7077 | 4 | 0 | 107 |
| `lightgbm_cpu_v2` | Decile 9 (late mixed) | 0.9900 | 1.0000 | 0.9950 | 1.0000 | 7088 | 1 | 0 | 99 |
| `isolation_forest_v2_tuned` | Decile 8 (severe drift) | 0.1125 | 0.8224 | 0.1980 | 0.7060 | 6387 | 694 | 19 | 88 |
| `isolation_forest_v2_tuned` | Decile 9 (late mixed) | 0.2206 | 0.7576 | 0.3417 | 0.7325 | 6824 | 265 | 24 | 75 |

### Zero-Shot Rare Unseen Anomaly Types (`11, 17, 23, 24, 28, 30` — `12` blocks, NEVER seen in Train)

| Model | Caught as `Anomaly` | Flagged `Suspicious` | Missed | Zero-Shot Recall | Flagged Recall |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`random_forest_v2`** | **11 / 12** | 0 | 1 | **91.67%** | **91.67%** |
| `isolation_forest_v1_baseline` | 8 / 12 | 3 | 1 | 66.67% | **91.67%** |

---

## 7. Threshold Operating Points (Validation-Tuned)

Because `random_forest_v2` separates Validation classes cleanly (`Val PR-AUC = 1.0000`, `Val F1 = 1.0000`), all three operating points converge at **`thr = 0.2200`**. On unsupervised **`isolation_forest_v2_tuned`**, the three operating points expose an explicit precision/recall trade-off on the Holdout:

| Operating Point | Val-Selected Threshold | Holdout Precision | Holdout Recall | Holdout F1 | Holdout FPR | Holdout FNR | FP | FN |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `high_recall` | `0.0707` | 0.1195 | **0.7961** | 0.2079 | 0.0852 | 0.2039 | 1208 | 42 |
| `balanced_f1` | `0.0747` | 0.1453 | 0.7913 | 0.2455 | 0.0677 | 0.2087 | 959 | 43 |
| `high_precision` | `0.2275` | **1.0000** | 0.5437 | **0.7044** | **0.0000** | 0.4563 | **0** | 94 |

![Isolation Forest Full-Timeline Threshold Trade-Off](images/full_timeline_threshold_tradeoff_iforest.png)

---

## 8. Hardware Utilization Summary

- **RTX 3060 CUDA (`xgboost_gpu_v2`):** **`94.0%` peak GPU utilization**, **`1,135 MB` VRAM**, trained `43,129` sessions × `255` features in **`1.37s`** (**`2.26×` faster** than `xgboost_cpu_v2` at `3.09s`). Small-batch inference (`14,377` rows) remained faster on CPU (`0.015s` vs `0.047s`) due to PCIe transfer overhead.
- **Ryzen 5 5600X (6C/12T):** `random_forest_v2` averaged `994.2%` CPU (`2.07s` train, `0.073s` infer / `195,627` sessions/sec, `799 MB` peak RAM). `logistic_regression_v2` inferred **`2.66M` sessions/sec**.
- **Peak RAM:** `728–878 MB` (<6% of 16 GB system RAM).

---

## 9. Desktop Integration API (`src/bugsentinel/api.py`)

```python
from bugsentinel import BugSentinelEngine

engine = BugSentinelEngine.load("models/production_engine.joblib")
metadata = engine.get_model_metadata()
# -> model_version, dataset_version, feature_count, operating_points, holdout_metrics

result = engine.predict_log_file(
    "data/sample/hdfs_sample.log",
    operating_point="balanced_f1",  # or "high_recall" / "high_precision"
)
# -> {"metadata": ..., "operating_point": ..., "summary": ..., "predictions": [...]}
```

---

## 10. Final Selection Rationale & Limitations

- **Selected Production Model:** **`random_forest_v2`** (`models/production_engine.joblib`, `balanced_f1` threshold `0.2200`). Ranked **#1 on Validation** (`PR-AUC = 1.0000`, `F1 = 1.0000`), achieved **`100.00%` Precision, `99.03%` Recall, `99.51%` F1, `0` False Positives** on the untouched 14,377-block later-time Holdout (even under Decile 8's 15.1% `E21` drift!), caught **`11/12` (`91.67%`)** zero-shot ultra-rare unseen anomaly types, and runs on any CPU-only Windows machine in `73 ms` per `14,377` blocks.
- **Known Limitations:**
  - Models are trained and validated on **LogHub `HDFS_v1`** only; unrelated software log formats require domain-specific retraining.
  - Official `HDFS_v1` labels reflect handcrafted rules over block traces, so real-world noisy logs will exhibit lower precision/recall than benchmark scores.
  - Unsupervised `Isolation Forest` struggles with false positives when two very different normal lifecycle states (deleted vs. non-deleted) share one global density baseline — use supervised models when labeled data exists, and reserve `high_precision` thresholds for unsupervised alerts.
  - Scores and confidence indicators remain **uncalibrated ranking signals**, not calibrated probabilities.

![Production Model Holdout Confusion Matrix](images/confusion_matrix_production_holdout.png)
