# Dataset Documentation — LogHub HDFS_v1

## Source & Citations

BugSentinel AI uses the **LogHub `HDFS_v1`** benchmark dataset published by LogPAI and archived on Zenodo:

- **Repository:** https://github.com/logpai/loghub
- **Zenodo Archive (`HDFS_v1.zip`, 178.00 MiB compressed):** https://zenodo.org/records/8196385/files/HDFS_v1.zip?download=1
- **Original Study:** Wei Xu, Ling Huang, Armando Fox, David Patterson, Michael Jordan. *Detecting Large-Scale System Problems by Mining Console Logs*, SOSP 2009.
- **LogHub Benchmark Paper:** Jieming Zhu, Shilin He, Pinjia He, Jinyang Liu, Michael R. Lyu. *Loghub: A Large Collection of System Log Datasets for AI-driven Log Analytics*, ISSRE 2023.

## What Each File Represents

| File | Description | Committed to Git? |
| :--- | :--- | :---: |
| `data/raw/hdfs_v1/HDFS_subset.log` | First 250,000 contiguous raw lines streamed from `HDFS.log` (`11,175,629` total lines in full dataset). Format: `<Date:YYMMDD> <Time:HHMMSS> <Pid> <Level> <Component>: <Content>` | No (gitignored) |
| `data/raw/hdfs_v1/anomaly_label.csv` | Official verbatim ground-truth labels (`BlockId,Label`, 575,061 block rows) where `Label` is `Normal` or `Anomaly` | No (gitignored) |
| `data/raw/hdfs_v1/HDFS.log_templates.csv` | Official LogHub event templates (`EventId,EventTemplate`, `E1`–`E29` with `[*]` wildcards) | No (gitignored) |
| `data/raw/hdfs_v1/download_manifest.json` | Provenance record with source URL, timestamp, line counts, and SHA-256 checksums | No (gitignored) |
| `data/sample/hdfs_sample.log` | First 15,000 verbatim raw lines of `HDFS_subset.log` (~2.03 MiB) for offline demos | Yes |
| `data/sample/hdfs_sample_labels.csv` | Verbatim subset of `anomaly_label.csv` matching the 1,396 unique blocks present in `hdfs_sample.log` (1,363 Normal, 33 Anomaly) | Yes |
| `data/sample/hdfs_templates.csv` | Verbatim copy of `HDFS.log_templates.csv` | Yes |

## Subset Selection Procedure

1. The full raw `HDFS.log` is `1.50 GiB` uncompressed (`11,175,629` lines), which is unnecessarily large for beginner-friendly local development and GitHub.
2. `scripts/download_dataset.py` uses HTTP Range requests against the official Zenodo archive to:
   - Fetch the complete `preprocessed/HDFS.log_templates.csv` and `preprocessed/anomaly_label.csv`.
   - Stream-decompress the **first 250,000 contiguous raw lines** of `HDFS.log` (`33.65 MiB`).
   - Record exact SHA-256 checksums in `download_manifest.json`.
3. During dataset preparation (`scripts/prepare_dataset.py`), sessions whose `first_timestamp` falls in the final `120` seconds of the 250,000-line prefix are trimmed (`--trim-tail-seconds 120`) so in-flight HDFS blocks are not artificially truncated at the end of the subset. This yielded **18,298 labeled block sessions** split chronologically 70% / 30% (`12,808` train / `5,490` test).

> **Note on `hdfs_sample.log` prefix truncation:** Because `hdfs_sample.log` is a short 15,000-line prefix slice, blocks that start near the end of those 15,000 lines are still in progress and therefore appear shorter than completed blocks. When running standalone training on `data/sample/`, use `--trim-tail-seconds 60`.

## Label Integrity

- Original LogHub ground-truth labels are always stored in the `ground_truth_label` column.
- ML outputs are always stored separately in `predicted_label` (`Normal` / `Suspicious` / `Anomaly`), `binary_prediction` (`Normal` / `Anomaly`), and `anomaly_score`.
- Labels are never fabricated, altered, or overwritten.

## Download Instructions

```bash
# Recommended reproducible subset (250,000 lines + refreshes data/sample/)
python scripts/download_dataset.py --mode subset --max-lines 250000 --also-create-sample --sample-lines 15000

# Optional: full HDFS_v1 dataset (~178 MiB download, ~1.5 GiB extracted)
python scripts/download_dataset.py --mode full
```
