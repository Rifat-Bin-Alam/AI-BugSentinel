# Feature Engineering — BugSentinel AI

All features are computed per session (an HDFS `BlockId` trace, or a chronological time window when logs do not contain block IDs).

## Anti-Leakage Guarantees

1. **Chronological Split:** Training and test sets are split by `(first_timestamp, entity_id)` so no future session enters the training set.
2. **Train-Only Fitting:** `LogFeatureExtractor.fit()` runs strictly on `block_sessions_train.csv`. All template frequency maps, `StandardScaler` means/stds, and TF-IDF vocabularies/IDF weights are frozen before transforming test or inference logs.
3. **Unseen Template Safety:** Any event template encountered at test or inference time that never appeared during training is assigned `unseen_template_count += 1` and rarity penalty `-log(1 / (total_train_events + 1))`.

## Feature Groups (`153` total features on the 250k HDFS run)

### 1. Behavioral & Structural Numeric Features (20)

| Feature | Description |
| :--- | :--- |
| `event_count` | Total number of log events in the session |
| `unique_template_count` | Distinct event templates observed in the session |
| `unique_component_count` | Distinct software components emitting events |
| `unique_pid_count` | Distinct process/thread IDs (`Pid`) seen in the session |
| `duration_seconds` | Elapsed time between the first and last event in seconds |
| `events_per_second` | `event_count / (duration_seconds + 1.0)` |
| `mean_inter_event_seconds` | Average gap between consecutive events in seconds |
| `max_inter_event_seconds` | Largest gap between consecutive events in seconds |
| `mean_message_length` | Mean character length of raw log message content |
| `max_message_length` | Maximum character length of raw log message content |
| `std_message_length` | Standard deviation of character lengths within the session |
| `mean_token_count` | Average whitespace-delimited token count per message |
| `mean_numeric_token_count` | Average count of standalone numeric tokens per message |
| `warn_count` | Count of `WARN` / `WARNING` events |
| `error_count` | Count of `ERROR` / `CRITICAL` / `FATAL` events |
| `warn_ratio` | `warn_count / event_count` |
| `error_ratio` | `error_count / event_count` |
| `fault_keyword_count` | Count of messages containing fault terms (`exception`, `error`, `failed`, `timeout`, `interrupted`, etc.) |
| `fault_keyword_ratio` | `fault_keyword_count / event_count` |
| `template_entropy` | Shannon entropy (bits) of template distribution within the session |

### 2. Training-Relative Rarity Features (3)

| Feature | Description |
| :--- | :--- |
| `rare_template_ratio` | Fraction of session events whose training frequency is `< 0.01` (or unseen) |
| `unseen_template_count` | Count of session events whose template was never seen in training |
| `mean_template_rarity` | Mean self-information `-log(p_train(template))` across events in the session |

### 3. TF-IDF Sequence & Text Features (up to 130)

- **Template ID sequence TF-IDF (up to 80 features):** Unigrams and bigrams (`ngram_range=(1, 2)`, `sublinear_tf=True`) over `template_id_sequence` (e.g., `E5`, `E26`, `E5 E22`). Captures both event frequency and local ordering transitions.
- **Normalized template text TF-IDF (up to 50 features):** Unigrams and bigrams over variable-masked message templates (e.g., `exception`, `packetresponder`, `writeblock received`). Allows generalizing across similar text templates.

## Scaling

Numeric features (23) are standardized with `StandardScaler` fit on training sessions. TF-IDF vectors are already L2-normalized per session.
