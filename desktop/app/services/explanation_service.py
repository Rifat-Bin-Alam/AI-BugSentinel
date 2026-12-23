"""Evidence-grounded anomaly explanation & optional AI enrichment service."""

from __future__ import annotations

import json
import re
from typing import Any

import requests

# Evidence patterns mapped to candidate root-cause hypotheses (never stated as confirmed facts).
_HYPOTHESIS_RULES: list[tuple[re.Pattern[str], str, str, list[str]]] = [
    (
        re.compile(r"Unexpected error trying to delete block|BlockInfo not found in volumeMap", re.I),
        "Metadata / VolumeMap Desync Hypothesis",
        "Log contains volumeMap deletion errors indicating metadata mismatch between NameNode and DataNode.",
        [
            "Compare NameNode blockMap state against DataNode volumeMap for this block ID.",
            "Check for recent DataNode restarts, disk replacements, or interrupted block reports.",
            "Inspect fsck output for missing or orphaned block references.",
        ],
    ),
    (
        re.compile(r"writeBlock.*exception|Exception writing block|to mirror", re.I),
        "Block Write / Replication Pipeline Failure Hypothesis",
        "Observed writeBlock or mirror-pipeline exception suggests a downstream DataNode or network I/O fault.",
        [
            "Inspect network connectivity and socket timeouts between source and mirror DataNodes.",
            "Review DataNode disk health (I/O errors, full volumes, SMART status).",
            "Trace the replication chain for correlated failures on the same destination IP.",
        ],
    ),
    (
        re.compile(r"PacketResponder.*(Interrupted|Exception)", re.I),
        "PacketResponder Interruption Hypothesis",
        "PacketResponder logged an interruption or exception before completing acknowledgment.",
        [
            "Check GC pauses, thread starvation, or abrupt client disconnects on the affected DataNode.",
            "Correlate the event timestamp with upstream write timeouts or mirror resets.",
        ],
    ),
    (
        re.compile(r"Got exception while serving|Failed to transfer", re.I),
        "Block Transfer / Serving Failure Hypothesis",
        "DataNode reported an exception while transferring or serving block data to a peer or client.",
        [
            "Verify peer DataNode availability and port 50010 reachability at the event timestamp.",
            "Check client abort logs for canceled reads or short-circuit failures.",
        ],
    ),
    (
        re.compile(r"Receiving empty packet|Exception in receiveBlock", re.I),
        "Receive Stream / Payload Fault Hypothesis",
        "Incoming block receive stream encountered an empty packet or receive exception.",
        [
            "Inspect upstream writer logs for premature EOF or serialization failures.",
            "Check network packet drops or MTU mismatches across cluster interfaces.",
        ],
    ),
    (
        re.compile(r"PendingReplicationMonitor timed out|does not belong to any file|Redundant addStoredBlock", re.I),
        "Replication Timing / Duplicate State Hypothesis",
        "NameNode reported timed-out replication or inconsistent/redundant block registration.",
        [
            "Audit NameNode load and DataNode heartbeat latency during this window.",
            "Verify whether the block was concurrently deleted or re-replicated.",
        ],
    ),
]


class ExplanationService:
    """Builds transparent, evidence-grounded explanations from real ML detection outputs."""

    def build_explanation(
        self, record: dict[str, Any], threshold: float | None = None
    ) -> dict[str, Any]:
        """Generate structured explanation, hypotheses, and investigation steps from actual evidence."""
        pred_label = str(record.get("predicted_label", "Normal"))
        score = float(record.get("anomaly_score", 0.0))
        event_count = int(record.get("event_count", 0))
        top_features = record.get("top_features") or []
        raw_samples = str(record.get("sample_messages", "") or "")
        sample_events = [seg.strip() for seg in raw_samples.split(" | ") if seg.strip()]

        score_comparison = (
            f"uncalibrated score {score:.4f} vs threshold {threshold:.4f}"
            if threshold is not None
            else f"uncalibrated score {score:.4f}"
        )

        if pred_label == "Normal":
            return {
                "source": "ML Model Attribution (Offline)",
                "summary": (
                    f"Session scored within the normal operating range ({score_comparison}). "
                    f"No anomalous deviation was flagged across its {event_count} events."
                ),
                "contributing_features": [],
                "unusual_events": sample_events[:3],
                "root_cause_hypotheses": [],
                "investigation_steps": [
                    "No immediate action required; keep monitoring in subsequent scans."
                ],
                "disclaimer": "Scores are uncalibrated model outputs, not probabilities.",
            }

        # Format contributing features directly from ML attribution.
        formatted_features: list[dict[str, str]] = []
        feature_names_seen: list[str] = []
        for feat in top_features:
            raw_name = str(feat.get("feature", ""))
            label = str(feat.get("label", raw_name))
            feature_names_seen.append(raw_name.lower())
            if "observed_value" in feat and "train_mean" in feat:
                detail = (
                    f"Observed {feat['observed_value']:g} vs train avg {feat['train_mean']:g}"
                )
                if "z_score" in feat:
                    detail += f" (z={feat['z_score']:+.2f})"
            elif "tfidf_weight" in feat:
                detail = f"Active TF-IDF/count weight {feat['tfidf_weight']:.3f}"
            else:
                detail = f"Score impact {feat.get('score_impact', 0.0):+.4f}"

            formatted_features.append(
                {
                    "label": label,
                    "detail": detail,
                    "impact": f"{feat.get('score_impact', 0.0):+.4f}",
                }
            )

        # Match observed log text against evidence rules for candidate hypotheses.
        hypotheses: list[dict[str, str]] = []
        steps: list[str] = []
        seen_steps: set[str] = set()

        def _add_step(step: str) -> None:
            if step not in seen_steps:
                seen_steps.add(step)
                steps.append(step)

        for pattern, category, rationale, rule_steps in _HYPOTHESIS_RULES:
            matched_line = next((line for line in sample_events if pattern.search(line)), None)
            if matched_line:
                hypotheses.append(
                    {
                        "category": category,
                        "rationale": rationale,
                        "evidence": matched_line[:180],
                    }
                )
                for st in rule_steps:
                    _add_step(st)

        # Check observed feature-level deviations if no explicit text error appeared in sample_messages.
        joined_feats = " ".join(feature_names_seen)
        if not hypotheses:
            if "event_count" in joined_feats and event_count <= 6:
                hypotheses.append(
                    {
                        "category": "Incomplete / Truncated Lifecycle Hypothesis",
                        "rationale": (
                            f"Session contains only {event_count} events — far fewer than a typical "
                            "completed block lifecycle. This may indicate an aborted operation or a truncated log slice."
                        ),
                        "evidence": f"event_count={event_count}",
                    }
                )
                _add_step("Verify whether the source log file ended while this session was still in progress.")
                _add_step("Check surrounding log lines for aborted client connections or crashes.")
            elif "rare_template" in joined_feats or "unseen_template" in joined_feats or "template_rarity" in joined_feats:
                hypotheses.append(
                    {
                        "category": "Rare or Unseen Event Pattern Hypothesis",
                        "rationale": (
                            "ML attribution flagged uncommon or unseen event templates relative to the training baseline."
                        ),
                        "evidence": record.get("explanation", "Rare template deviation"),
                    }
                )
                _add_step("Inspect the full raw trace for this session ID in the source log file.")
                _add_step("Check whether a recent deployment or workload change introduced a new log template.")
            elif "warn" in joined_feats or "error" in joined_feats or "fault_keyword" in joined_feats:
                hypotheses.append(
                    {
                        "category": "Elevated Warning / Fault Frequency Hypothesis",
                        "rationale": (
                            "Session exhibits an elevated ratio of warning or fault-keyword events compared to normal blocks."
                        ),
                        "evidence": record.get("explanation", "Elevated fault/warning count"),
                    }
                )
                _add_step("Review warning/error events across neighboring sessions in the same time window.")
            else:
                hypotheses.append(
                    {
                        "category": "Statistical Sequence / Behavioral Deviation Hypothesis",
                        "rationale": (
                            "Combined timing, length, or template distribution diverged from the trained baseline."
                        ),
                        "evidence": record.get("explanation", "Combined feature deviation"),
                    }
                )
                _add_step("Compare this session's event sequence and duration against normal sessions from the same scan.")

        _add_step("Export this session's record (JSON) if escalating for incident triage.")

        # Select unusual-looking sample events first.
        unusual_events = sorted(
            sample_events,
            key=lambda s: int(
                bool(re.search(r"exception|error|failed|interrupt|timeout|unexpected|warn", s, re.I))
            ),
            reverse=True,
        )[:5]

        lead = (
            "Flagged as an Anomaly"
            if pred_label == "Anomaly"
            else "Flagged as Suspicious (borderline)"
        )
        return {
            "source": "ML Model Attribution + Evidence Analysis (Offline)",
            "summary": (
                f"{lead} ({score_comparison}, severity: {record.get('severity_estimate', 'Medium')}). "
                f"{record.get('explanation', '')}"
            ).strip(),
            "contributing_features": formatted_features,
            "unusual_events": unusual_events,
            "root_cause_hypotheses": hypotheses,
            "investigation_steps": steps,
            "disclaimer": (
                "Root-cause categories are evidence-based HYPOTHESES, not confirmed causes. "
                "Model scores are uncalibrated ranking values, not probabilities."
            ),
        }

    def enrich_with_external_ai(
        self,
        record: dict[str, Any],
        offline_explanation: dict[str, Any],
        endpoint: str,
        api_key: str,
        model: str = "gpt-4o-mini",
        timeout_sec: int = 20,
    ) -> str:
        """Optionally request an AI-written triage note from a user-configured OpenAI-compatible API.

        Only invoked on explicit user button click; never called automatically.
        Masks any API key from raised error messages.
        """
        if not endpoint.strip() or not api_key.strip():
            raise ValueError("Configure both API Endpoint and API Key in Settings first.")

        prompt = (
            "You are assisting a software engineer investigating a flagged HDFS log session. "
            "Use ONLY the provided evidence. Label all causes as hypotheses.\n\n"
            f"Session: {record.get('entity_id')}\n"
            f"Prediction: {record.get('predicted_label')} (uncalibrated score: {record.get('anomaly_score')})\n"
            f"Event count: {record.get('event_count')}\n"
            f"ML Explanation: {record.get('explanation')}\n"
            f"Sample Events: {offline_explanation.get('unusual_events', [])}\n\n"
            "Provide: (1) Concise summary, (2) 2-3 evidence-based root-cause hypotheses, "
            "(3) 2-3 concrete investigation steps."
        )
        headers = {
            "Authorization": f"Bearer {api_key.strip()}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model.strip() or "gpt-4o-mini",
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
            "max_tokens": 350,
        }
        try:
            resp = requests.post(endpoint.strip(), headers=headers, json=payload, timeout=timeout_sec)
            resp.raise_for_status()
            data = resp.json()
            return str(data["choices"][0]["message"]["content"]).strip()
        except Exception as exc:  # noqa: BLE001
            safe_msg = str(exc).replace(api_key.strip(), "***") if api_key.strip() else str(exc)
            raise RuntimeError(f"External AI request failed: {safe_msg}") from None
