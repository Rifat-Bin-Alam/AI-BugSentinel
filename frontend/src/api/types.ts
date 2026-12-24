export type PageKey =
  | 'dashboard'
  | 'scanner'
  | 'results'
  | 'simulation'
  | 'insights'
  | 'history'
  | 'settings'
  | 'about'

export interface AppSettings {
  default_operating_point: 'high_recall' | 'balanced_f1' | 'high_precision'
  default_page_size: 25 | 50 | 100
  default_max_lines: number
  auto_save_history: boolean
  show_synthetic_in_history: boolean
  reduced_motion: boolean
  external_ai_enabled: boolean
  external_ai_provider: 'none' | 'openai_compatible' | 'ollama_local'
  external_ai_endpoint: string
  external_ai_model: string
  has_api_key: boolean
  api_key_masked: string
  storage_size_bytes: number
  total_stored_scans: number
  local_only_privacy: boolean
}

export interface SettingsUpdatePayload {
  default_operating_point?: 'high_recall' | 'balanced_f1' | 'high_precision'
  default_page_size?: 25 | 50 | 100
  default_max_lines?: number
  auto_save_history?: boolean
  show_synthetic_in_history?: boolean
  reduced_motion?: boolean
  external_ai_enabled?: boolean
  external_ai_provider?: 'none' | 'openai_compatible' | 'ollama_local'
  external_ai_endpoint?: string
  external_ai_model?: string
  external_ai_api_key?: string
  clear_api_key?: boolean
}

export interface HealthResponse {
  status: 'ok' | 'degraded'
  model_loaded: boolean
  model_name: string
  model_version: string
  app_version: string
  error?: string | null
}

export interface OperatingPointInfo {
  description: string
  anomaly_threshold: number
  suspicious_threshold: number
  validation_metrics?: Record<string, number>
}

export interface HoldoutMetrics {
  evaluated_sessions: number
  actual_normal_count: number
  actual_anomaly_count: number
  accuracy: number
  precision: number
  recall: number
  f1_score: number
  roc_auc: number | null
  pr_auc: number | null
  confusion_matrix: { tn: number; fp: number; fn: number; tp: number }
  false_positive_rate: number
  false_negative_rate: number
}

export interface ScanSummary {
  total_sessions: number
  normal_count: number
  suspicious_count: number
  anomaly_count: number
}

export interface ScanHistoryItem {
  id: number
  created_at: string
  source_name: string
  file_size_bytes: number
  duration_sec: number
  total_lines: number
  session_count: number
  normal_count: number
  suspicious_count: number
  anomaly_count: number
  detection_rate: number
  model_name: string
  model_version: string
  operating_point: string
  anomaly_threshold?: number | null
  suspicious_threshold?: number | null
  status: string
  is_synthetic: boolean
  evaluation_metrics?: Record<string, unknown> | null
}

export interface RecentAlert {
  scan_id: number
  source_name: string
  created_at: string
  entity_id: string
  predicted_label: 'Anomaly' | 'Suspicious' | 'Normal'
  anomaly_score: number
  severity_estimate: string
  event_count: number
}

export interface DashboardSummary {
  total_scans: number
  total_lines: number
  total_sessions: number
  total_normal: number
  total_suspicious: number
  total_anomalies: number
  detection_rate: number
  severity_counts: Record<string, number>
  recent_scans: ScanHistoryItem[]
  recent_alerts: RecentAlert[]
  storage_size_bytes: number
  model_status: HealthResponse
  benchmark_holdout: HoldoutMetrics | null
  operating_points: Record<string, OperatingPointInfo>
}

export interface ScanJob {
  mode?: 'async' | 'sync'
  job_id: string
  filename: string
  status: 'queued' | 'running' | 'cancelling' | 'cancelled' | 'completed' | 'failed'
  progress: number
  message: string
  scan_id: number | null
  summary: ScanSummary | null
  duration_sec: number | null
  error: string | null
}

export interface DetectionRecord {
  entity_id: string
  predicted_label: 'Normal' | 'Suspicious' | 'Anomaly'
  binary_prediction: 'Normal' | 'Anomaly'
  anomaly_score: number
  confidence_indicator: string
  severity_estimate: string
  event_count: number
  first_timestamp: string | null
  last_timestamp: string | null
  explanation: string
  expected_label?: string | null
  sample_messages?: string
  top_features?: Array<{
    feature: string
    label: string
    score_impact: number
    observed_value?: number
    train_mean?: number
    z_score?: number
    tfidf_weight?: number
  }>
  is_synthetic?: boolean
}

export interface PaginatedResults {
  scan_id: number
  source_name: string
  is_synthetic: boolean
  model_version: string
  operating_point: {
    name?: string
    anomaly_threshold?: number
    suspicious_threshold?: number
  }
  summary: ScanSummary
  total_filtered: number
  page: number
  page_size: number
  total_pages: number
  items: DetectionRecord[]
}

export interface ExplanationDetail {
  source: string
  summary: string
  contributing_features: Array<{ label: string; detail: string; impact: string }>
  unusual_events: string[]
  root_cause_hypotheses: Array<{ category: string; rationale: string; evidence: string }>
  investigation_steps: string[]
  disclaimer: string
}

export interface DetectionDetailResponse {
  scan_id: number
  source_name: string
  is_synthetic: boolean
  operating_point: { name?: string; anomaly_threshold?: number; suspicious_threshold?: number }
  record: DetectionRecord
  explanation_detail: ExplanationDetail
}

export interface ModelInfo {
  model_version: string
  run_name: string
  model_name: string
  is_supervised: boolean
  trained_at_display: string
  dataset_version: string
  feature_mode: string
  feature_count: number
  device: string
  default_operating_point: string
  operating_points: Record<string, OperatingPointInfo>
  thresholds: Record<string, number>
  validation_metrics: Record<string, number> | null
  holdout_metrics: HoldoutMetrics | null
  score_note: string
  feature_importances: Array<{ feature: string; importance: number; kind: string }>
  benchmark_summary: Array<Record<string, string | number | null>>
  drift_summary: {
    phases?: Array<{
      phase: string
      sessions: number
      normal_count: number
      anomaly_count: number
      anomaly_rate: number
      normal_has_E21_rate: number
      normal_median_event_count: number
      normal_mean_duration_s: number
    }>
    anomaly_type_shift?: {
      train_types_count: number
      holdout_types_count: number
      unseen_in_train: string[]
    }
    top_drifted_features?: Array<{
      feature: string
      psi: number
      severity: string
      train_mean: number
      holdout_mean: number
      std_mean_diff: number
    }>
  }
  hardware: {
    os?: string
    python?: string
    cpu_cores?: number
    cpu_threads?: number
    ram_total_gb?: number
    gpu_name?: string | null
    gpu_vram_mb?: number | null
  }
  feature_pipeline: Array<{ stage: string; details: string }>
  limitations: string[]
}

export interface SimulationScenario {
  key: string
  title: string
  description: string
  default_blocks: number
  default_anomaly_ratio: number
}

export interface SimulationRunResponse {
  scan_id: number | null
  is_synthetic: true
  scenario_key: string
  scenario_title: string
  seed: number
  duration_sec: number
  operating_point: { name?: string; anomaly_threshold?: number; suspicious_threshold?: number }
  summary: ScanSummary
  evaluation_metrics: {
    confusion_matrix: { tn: number; fp: number; fn: number; tp: number }
    precision: number
    recall: number
    f1_score: number
    fpr: number
    has_both_classes: boolean
  }
  predictions: DetectionRecord[]
  sample_generated_logs: string[]
  total_generated_lines: number
}
