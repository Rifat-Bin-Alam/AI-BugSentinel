# Evaluation Methodology — BugSentinel AI

## 1. Chronological Split (No Future Leakage)

Sessions are sorted by `(first_timestamp, entity_id)` and split into:
- **Train (70%):** `12,808` block sessions (`12,260` Normal, `548` Anomaly)
- **Test (30%):** `5,490` block sessions (`5,219` Normal, `271` Anomaly)

Random shuffling is intentionally avoided so future operational patterns cannot leak into training.

## 2. Unsupervised Score Mapping & Threshold Selection

Scikit-learn's `IsolationForest.decision_function(X)` returns higher values for normal points and lower values for outliers. BugSentinel negates it:

```python
anomaly_score = -model.decision_function(X)
```

Higher `anomaly_score` means a stronger anomaly signal. Thresholds are derived **strictly from the training score distribution** (no peeking at test labels):

- `suspicious_threshold`: 94th percentile of training scores (`0.098700`)
- `anomaly_threshold`: 97th percentile of training scores (`0.138983`)

Prediction tier mapping:
- `score < suspicious_threshold` -> **`Normal`**
- `suspicious_threshold <= score < anomaly_threshold` -> **`Suspicious`** (held for triage)
- `score >= anomaly_threshold` -> **`Anomaly`** (positive binary prediction)

## 3. Scores Are NOT Calibrated Probabilities

Neither the Isolation Forest score nor the heuristic `confidence_indicator` (`Low`, `Medium`, `High`, derived from distance to threshold in units of training score standard deviation) is a calibrated probability. Even for the supervised `LogisticRegression` baseline (`class_weight="balanced"`), raw `predict_proba` outputs are treated as uncalibrated ranking scores because class weighting shifts the score distribution.

## 4. Why Accuracy Alone Is Misleading

In the held-out test split, only `271 / 5,490` (`4.94%`) of blocks are anomalies. A trivial model that always predicts `Normal` would still achieve `95.06%` accuracy while missing **100%** of real failures. Therefore BugSentinel evaluates:

- **Precision:** Of blocks flagged as `Anomaly`, how many were truly anomalous? (Cost of alert fatigue / false positives.)
- **Recall:** Of all true anomalies, how many were caught? (Cost of missed incidents / false negatives.)
- **F1 Score:** Harmonic mean balancing precision and recall.
- **ROC-AUC & PR-AUC:** Threshold-independent ranking quality (PR-AUC is especially informative under class imbalance).
- **Confusion Matrix & FPR/FNR:** Exact breakdown of `TN`, `FP`, `FN`, `TP`.
- **Flagged (Suspicious + Anomaly) Metrics:** Shows the precision/recall shift if engineers also review borderline `Suspicious` alerts.

## 5. Actual Results Summary (LogHub HDFS_v1, 250k Prefix)

| Model | Accuracy | Precision | Recall | F1 | ROC-AUC | PR-AUC | TN | FP | FN | TP |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `isolation_forest` | 0.9734 | 0.9845 | 0.4686 | 0.6350 | 0.7556 | 0.5751 | 5217 | 2 | 144 | 127 |
| `supervised_logistic_regression` | 0.8989 | 0.2568 | 0.5535 | 0.3509 | 0.7789 | 0.5699 | 4785 | 434 | 121 | 150 |

**Interpretation:**
- `isolation_forest` achieved **98.45% precision** with only **2 false positives** out of 5,219 normal blocks (`FPR = 0.0004`), making it very trustworthy when it fires. However, its conservative 97th-percentile threshold missed 144 of 271 anomalies (`FNR = 0.5314`). Including `Suspicious` alerts improved recall to `0.4982` (`F1 = 0.6538`) while keeping precision at `0.9507`.
- `supervised_logistic_regression` achieved slightly higher recall (`0.5535`) and ROC-AUC (`0.7789`), but `class_weight="balanced"` generated **434 false positives** (`FPR = 0.0832`), demonstrating the classic precision-recall tradeoff in imbalanced log detection.
