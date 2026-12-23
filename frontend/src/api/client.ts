import type {
  DashboardSummary,
  DetectionDetailResponse,
  HealthResponse,
  ModelInfo,
  PaginatedResults,
  ScanHistoryItem,
  ScanJob,
  SimulationRunResponse,
  SimulationScenario,
} from './types'

export class ApiError extends Error {
  status: number
  isOffline: boolean

  constructor(message: string, status = 0, isOffline = false) {
    super(message)
    this.status = status
    this.isOffline = isOffline
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(url, init)
  } catch {
    throw new ApiError(
      'Unable to reach the BugSentinel FastAPI backend on localhost:8000.',
      0,
      true,
    )
  }

  if (!response.ok) {
    let detail = `Request failed (${response.status})`
    try {
      const data = await response.json()
      if (typeof data?.detail === 'string') detail = data.detail
    } catch {
      // ignore non-JSON body
    }
    throw new ApiError(detail, response.status, response.status === 502 || response.status === 504)
  }
  return response.json() as Promise<T>
}

export const api = {
  getHealth: () => request<HealthResponse>('/api/health'),

  getDashboardSummary: (includeSynthetic = false) =>
    request<DashboardSummary>(`/api/dashboard/summary?include_synthetic=${includeSynthetic}`),

  getModelInfo: () => request<ModelInfo>('/api/model/info'),

  uploadLog: (
    file: File,
    operatingPoint: string,
    maxLines: number,
    saveToHistory: boolean,
  ) => {
    const form = new FormData()
    form.append('file', file)
    form.append('operating_point', operatingPoint)
    form.append('max_lines', String(maxLines))
    form.append('save_to_history', String(saveToHistory))
    form.append('async_mode', 'true')
    return request<ScanJob>('/api/scans/upload', { method: 'POST', body: form })
  },

  scanSample: (operatingPoint = 'balanced_f1', maxLines = 0, saveToHistory = true) =>
    request<ScanJob>('/api/scans/sample', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        operating_point: operatingPoint,
        max_lines: maxLines,
        save_to_history: saveToHistory,
        async_mode: true,
      }),
    }),

  getJobStatus: (jobId: string) => request<ScanJob>(`/api/scans/jobs/${encodeURIComponent(jobId)}`),

  listHistory: (includeSynthetic = true) =>
    request<{ items: ScanHistoryItem[]; total: number }>(
      `/api/history?include_synthetic=${includeSynthetic}&limit=150`,
    ),

  getResults: (params: {
    scanId: number
    page: number
    pageSize: number
    search: string
    label: string
    severity: string
    sortBy: string
    sortDir: string
  }) => {
    const qs = new URLSearchParams({
      page: String(params.page),
      page_size: String(params.pageSize),
      search: params.search,
      label: params.label,
      severity: params.severity,
      sort_by: params.sortBy,
      sort_dir: params.sortDir,
    })
    return request<PaginatedResults>(`/api/history/${params.scanId}/results?${qs.toString()}`)
  },

  getDetail: (scanId: number, entityId: string) =>
    request<DetectionDetailResponse>(
      `/api/history/${scanId}/results/${encodeURIComponent(entityId)}`,
    ),

  exportUrl: (scanId: number, format: 'csv' | 'json') =>
    `/api/history/${scanId}/export?format=${format}`,

  deleteScan: (scanId: number) =>
    request<{ deleted: boolean }>(`/api/history/${scanId}`, { method: 'DELETE' }),

  clearHistory: () =>
    request<{ cleared: boolean; deleted_count: number }>('/api/history', { method: 'DELETE' }),

  getScenarios: () => request<{ scenarios: SimulationScenario[] }>('/api/simulation/scenarios'),

  runSimulation: (payload: {
    scenario_key: string
    num_blocks: number
    anomaly_ratio: number
    seed: number
    operating_point: string
    save_to_history: boolean
  }) =>
    request<SimulationRunResponse>('/api/simulation/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
}
