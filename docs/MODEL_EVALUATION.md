# Model Evaluation & Hardware Benchmarking — BugSentinel AI

This document reports the full ML optimization study conducted on BugSentinel AI using reproducible, leak-free experiments on real **LogHub `HDFS_v1`** data and local hardware profiling.

> **Baseline Preservation:** All original Phase 1 artifacts (`isolation_forest_engine.joblib`, `supervised_baseline_engine.joblib`, `evaluation_metrics.json`, `dataset_summary.json`) are backed up untouched in `models/baseline_v1/` (gitignored).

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

GPU acceleration (`xgboost_gpu`) is optional and automatically falls back to CPU histogram mode (`device="cpu"`) if CUDA is unavailable.

---

## 2. Root-Cause Analysis of Original Phase 1 Baseline

Original Phase 1 metrics (first `250,000` raw lines of `HDFS.log`, `18,298` blocks after 120s tail trim, 70/30 chronological split):

| Model (Phase 1, 250k Prefix) | Accuracy | Precision | Recall | F1 | ROC-AUC | PR-AUC | TN | FP | FN | TP |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `isolation_forest` (unsupervised) | 0.9734 | 0.9845 | 0.4686 | 0.6350 | 0.7556 | 0.5751 | 5217 | 2 | 144 | 127 |
| `supervised_logistic_regression` | 0.8989 | 0.2568 | 0.5535 | 0.3509 | 0.7789 | 0.5699 | 4785 | 434 | 121 | 150 |

### Why Recall Hit a `46.86%` Ceiling

In LogHub `HDFS_v1`, `anomaly_label.csv` assigns each `BlockId` a label covering its **entire 38.7-hour lifecycle** across all `11,175,629` raw lines. The Phase 1 prefix only included the first `250,000` lines (~33 minutes). Inspecting the `271` test-set anomalies revealed:

- **`130 / 271` (`48.0%`)** of test anomalies had the **exact same 13-event normal sequence** (`E5 E22 E5 E5 E11 E9 E11 E9 E11 E9 E26 E26 E26`), `fault_keyword_count = 0`, and `warn_count = 0` inside those first 250k lines — their actual failures occurred hours later!
- On the **`141` untruncated anomalies** actually visible inside the 250k prefix, Phase 1 Isolation Forest had already flagged **`126` Anomaly + `8` Suspicious (`134 / 141`)**, missing only `7`.

---

## 3. Complete-Lifecycle Dataset & Leakage Audit

To eliminate right-censoring while keeping local development fast, `scripts/download_dataset.py --mode complete-blocks --num-blocks 50000` streams directly from `HDFS_v1.zip`:

1. **Pass 1:** Collects the first `50,000` unique `BlockId`s chronologically (encountered within the first `789,951` lines).
2. **Pass 2:** Scans **all `11,175,629` lines** of `HDFS.log` and extracts **every raw log line** belonging to those `50,000` blocks (`1,115,355` lines total; all completed before line `4,000,000`).

### Verification & Anti-Leakage Checks

| Check | Result |
| :--- | :--- |
| Parsed lines / total lines | `1,115,355 / 1,115,355` (`0` skipped) |
| Unique blocks (`entity_id`) | `50,000` (`0` duplicates) |
| Missing values across all splits | `0` |
| Train / Val / Test split (chronological) | `30,000` (60%) / `10,000` (20%) / `10,000` (20%) |
| Entity ID overlap (`Train∩Val`, `Val∩Test`, `Train∩Test`) | `0` / `0` / `0` |
| Strict timestamp ordering | `Train max <= Val min` (`2008-11-09 21:25:24`), `Val max <= Test min` (`2008-11-09 23:31:10`) |
| Train labels (`Normal` / `Anomaly`) | `28,583` / `1,417` (`4.72%` anomaly rate) |
| Val labels (`Normal` / `Anomaly`) | `9,555` / `445` (`4.45%` anomaly rate) |
| Test labels (`Normal` / `Anomaly`) | `9,631` / `369` (`3.69%` anomaly rate) |
| Test anomalies sharing exact normal template sequence | **`0`** (down from `130 / 271` in Phase 1!) |
| Forbidden / label-derived features in model | `[]` |

---

## 4. Feature Engineering (`v1_baseline` vs. `v2_enhanced`)

All transformers (`StandardScaler`, unigram/bigram frequency maps, `CountVectorizer`, and `TfidfVectorizer`) are fit **strictly on the training split** (`30,000` sessions).

- **`v1_baseline` (`153` features):** 20 behavioral metrics + 3 unigram rarity features + 130 TF-IDF features (template ID unigrams/bigrams + masked text).
- **`v2_enhanced` (`249` features):**
  - All 20 Phase 1 behavioral metrics + **11 new session metrics**: `unique_template_ratio`, `level_diversity`, `peak_events_per_10s`, `min_message_length`, `message_length_range`, `repeated_fault_count`, `consecutive_repeat_count`, `consecutive_repeat_ratio`, `dominant_template_ratio`, `component_entropy`, `dominant_component_ratio`.
  - **5 new training-relative rarity features**: `first_template_rarity`, `last_template_rarity`, `mean_bigram_rarity`, `unseen_bigram_count`, `unseen_bigram_ratio`.
  - **Exact event template counts & per-session ratios** (`tpl_count:<E*>`, `tpl_ratio:<E*>`) via sparse `CountVectorizer`.
  - **Expanded sparse TF-IDF** (`100` template unigram/bigram + `60` text unigram/bigram features).

Sparse CSR `float32` matrices are assembled internally to reduce RAM overhead.

---

## 5. Validation-Only Threshold Tuning

Decision thresholds were tuned **strictly on the validation split (`10,000` blocks)** via `src/bugsentinel/threshold_tuning.py` (`strategy="max_f1"`). The test set remained untouched.

Representative operating points on validation for **`isolation_forest_v2_tuned`**:

| Max FPR Cap | Threshold | Val Precision | Val Recall | Val F1 | Val FPR | Val FP | Val FN |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `0.1%` | `0.1342` | `0.9506` | `0.3461` | `0.5074` | `0.0008` | `8` | `291` |
| `0.5%` | `0.1196` | `0.8051` | `0.3528` | `0.4906` | `0.0040` | `38` | `288` |
| `1.0%` | `0.0994` | `0.7093` | `0.4989` | `0.5858` | `0.0095` | `91` | `223` |
| `2.0%` *(max-F1)* | **`0.0915`** | **`0.6398`** | **`0.6427`** | **`0.6413`** | **`0.0168`** | **`161`** | **`159`** |
| `5.0%` | `0.0855` | `0.4699` | `0.7371` | `0.5739` | `0.0387` | `370` | `117` |

![Isolation Forest Validation Threshold Trade-Off](images/threshold_tradeoff_isolation_forest.png)

---

## 6. Actual Benchmark Results (Untouched Test Set, `10,000` Blocks)

Run ID: `20261222_064807` (source: `reports/benchmarks/benchmark_summary.csv`).

| Model | Type | Feats | Thr | Precision | Recall | F1 | ROC-AUC | PR-AUC | TN | FP | FN | TP | FPR | FNR | Train (s) | Infer (s) | Peak RAM (MB) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `isolation_forest_v1_baseline` | Unsup | 153 | 0.1225 | 1.0000 | 0.5474 | 0.7075 | 0.9153 | **0.8621** | 9631 | 0 | 167 | 202 | 0.0000 | 0.4526 | 0.83 | 0.140 | 633 |
| `isolation_forest_v2_tuned` | Unsup | 249 | 0.0915 | 0.8076 | **0.7507** | **0.7781** | **0.9269** | 0.8277 | 9565 | 66 | 92 | 277 | 0.0069 | 0.2493 | 2.00 | 0.258 | 647 |
| `local_outlier_factor_v2` | Unsup | 249 | 1.6810 | 0.0357 | 0.2791 | 0.0633 | 0.3563 | 0.0426 | 6851 | 2780 | 266 | 103 | 0.2887 | 0.7209 | 6.25 | 1.059 | 645 |
| `logistic_regression_v2` | Sup | 249 | 0.5043 | **1.0000** | **1.0000** | **1.0000** | **1.0000** | **1.0000** | 9631 | 0 | 0 | 369 | 0.0000 | 0.0000 | **0.26** | **0.004** | **629** |
| `random_forest_v2` | Sup | 249 | 0.3233 | 1.0000 | 0.9973 | 0.9986 | 1.0000 | 1.0000 | 9631 | 0 | 1 | 368 | 0.0000 | 0.0027 | 1.22 | 0.071 | 676 |
| `extra_trees_v2` | Sup | 249 | 0.5267 | 1.0000 | 0.9973 | 0.9986 | 1.0000 | 1.0000 | 9631 | 0 | 1 | 368 | 0.0000 | 0.0027 | 1.29 | 0.072 | 675 |
| `hist_gradient_boosting_v2` | Sup | 249 | 0.0028 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 9631 | 0 | 0 | 369 | 0.0000 | 0.0000 | 2.98 | 0.028 | 718 |
| `lightgbm_cpu_v2` | Sup | 249 | 0.0007 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 9631 | 0 | 0 | 369 | 0.0000 | 0.0000 | 1.44 | 0.024 | 674 |
| `xgboost_cpu_v2` | Sup | 249 | 0.2972 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 9631 | 0 | 0 | 369 | 0.0000 | 0.0000 | 2.24 | 0.011 | 709 |
| `xgboost_gpu_v2` (CUDA) | Sup | 249 | 0.4100 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 9631 | 0 | 0 | 369 | 0.0000 | 0.0000 | 1.08 | 0.031 | 740 |

![Model Evaluation Comparison](images/benchmark_model_comparison.png)

![Precision-Recall Curves](images/pr_curves_comparison.png)

### Key Scientific Observations

1. **Why supervised models reach `1.0000` (no leakage):** Official `HDFS_v1` labels were generated by handcrafted rules over complete block lifecycles (Xu et al., SOSP 2009). Once right-censoring is removed, normal blocks in the test set consistently have `19–22` events (`mean=19.31, std=0.52`), while anomalies contain distinctive template/fault signatures. Top learned Logistic Regression weights confirm this: `tpl_count:E20` (`+3.56`), `rare_template_ratio` (`+2.51`), `mean_token_count` (`+2.38`), `mean_template_rarity` (`+1.97`), and `fault_keyword_ratio` (`+1.53`).
2. **Real unsupervised gain:** Fixing lifecycle truncation + validation-only threshold tuning raised **Isolation Forest** recall from **`46.86%` → `75.07%`** (`+28.21` pp over Phase 1; `+20.33` pp over complete-lifecycle untuned baseline), F1 from **`63.50%` → `77.81%`**, and ROC-AUC from **`75.56%` → `92.69%`**, while keeping false positives at only `66 / 9,631` (`FPR = 0.69%`).
3. **Feature-count insight for Isolation Forest:** Compact `v1_baseline` (`153` features) achieved higher PR-AUC (`0.8621`) than `v2_enhanced` (`249` features, `0.8277`), showing that adding many sparse count columns slightly dilutes random feature subspace splits in Isolation Forest.
4. **Why Local Outlier Factor underperformed:** LOF collapsed in 249-D standardized space (`PR-AUC = 0.0426`, `2,780` FPs), illustrating the classic curse of dimensionality for k-NN density estimators on mixed sparse/dense log features.

---

## 7. Hardware Utilization Report

- **CPU Multi-threading (`Ryzen 5 5600X`, 12 logical threads):**
  - `xgboost_cpu_v2`: `avg_cpu = 1153.3%` (full 12-thread saturation), train `2.24s`, infer `0.011s` (`910,009` sessions/sec).
  - `lightgbm_cpu_v2`: `avg_cpu = 1094.1%`, train `1.44s`, infer `0.024s` (`425,499` sessions/sec).
  - `extra_trees_v2`: `avg_cpu = 970.6%`, train `1.29s`.
  - `logistic_regression_v2`: `avg_cpu = 927.9%`, train **`0.26s`**, infer **`0.0036s`** (`2,802,848` sessions/sec).
- **GPU Acceleration (`NVIDIA RTX 3060 12GB VRAM`, CUDA):**
  - `xgboost_gpu_v2`: **`peak_gpu_util = 74.0%`**, **`peak_vram = 985 MB`**, train **`1.08s`** (**2.07× faster** than `xgboost_cpu_v2`!), infer `0.031s` (`321,572` sessions/sec).
  - On small single-batch inference (`10,000` rows), CPU beats GPU (`0.011s` vs `0.031s`) due to host-to-device PCIe transfer overhead.
- **RAM Headroom:** Peak process RAM stayed between **`629 MB` and `740 MB`** (<5% of 16 GB system RAM).

---

## 8. Limitations & Lifecycle Distribution Shift

- **Supervised perfection reflects `HDFS_v1` rule-based labels:** Real-world production logs contain noisy, novel, and unlabeled failures; supervised `1.0000` scores on `HDFS_v1` must **not** be interpreted as guaranteed zero-error detection on unseen software systems.
- **Complete vs. truncated lifecycle shift:** Evaluating `models/best_engine.joblib` (trained on complete 19–22 event blocks) directly on Phase 1's truncated 250k-line prefix test split flags all `5,219` incomplete 13-event blocks as anomalies (`FP = 5,219`). Streaming/desktop inference must account for session completion state before scoring.
- **Uncalibrated scores:** Model outputs remain uncalibrated anomaly ranking scores, not calibrated failure probabilities.

---

## 9. Final Model Selection Rationale

| Role | Selected Model | Artifact | Rationale |
| :--- | :--- | :--- | :--- |
| **Best Overall (Labeled HDFS)** | `logistic_regression_v2` (`thr=0.5043`) | `models/best_engine.joblib` | Tied best test metrics (`PR-AUC=1.0000`, `F1=1.0000`, `TP=369`, `FP=0`, `FN=0`), fastest training (`0.26s`), fastest inference (`2.8M` sessions/sec), lowest RAM (`629 MB`), exact linear feature explanations, zero GPU requirement. |
| **Best Unsupervised (Zero-Label)** | `isolation_forest_v1_baseline` (`PR-AUC=0.8621`) | `models/isolation_forest_v2_engine.joblib` | Best ranking quality among unsupervised models without requiring ground-truth labels; `isolation_forest_v2_tuned` (`thr=0.0915`) is preserved in `models/experiments/` for higher-recall (`75.07%`) deployments. |
| **Phase 1 Baseline Backup** | Phase 1 `isolation_forest` & `logistic_regression` | `models/baseline_v1/` | Preserved untouched for reproducibility and regression comparison. |

![Best Model Confusion Matrix](images/confusion_matrix_best_model.png)
