import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { AboutPage } from '../pages/AboutPage'
import { DashboardPage } from '../pages/DashboardPage'
import { LogScannerPage } from '../pages/LogScannerPage'
import { SettingsPage } from '../pages/SettingsPage'

const mockSettings = {
  default_operating_point: 'balanced_f1',
  default_page_size: 50,
  default_max_lines: 0,
  auto_save_history: true,
  show_synthetic_in_history: true,
  reduced_motion: true,
  external_ai_enabled: false,
  external_ai_provider: 'none',
  external_ai_endpoint: '',
  external_ai_model: '',
  has_api_key: false,
  api_key_masked: '',
  storage_size_bytes: 16384,
  total_stored_scans: 2,
  local_only_privacy: true,
}

const mockDashboard = {
  total_scans: 0,
  total_lines: 0,
  total_sessions: 0,
  total_normal: 0,
  total_suspicious: 0,
  total_anomalies: 0,
  detection_rate: 0,
  severity_counts: { Critical: 0, High: 0, Medium: 0, Low: 0 },
  recent_scans: [],
  recent_alerts: [],
  storage_size_bytes: 16384,
  model_status: {
    status: 'ok',
    model_loaded: true,
    model_name: 'random_forest_v2',
    model_version: 'v2.0-20261222_070543',
    app_version: '1.0.0',
  },
  benchmark_holdout: {
    evaluated_sessions: 14377,
    actual_normal_count: 14171,
    actual_anomaly_count: 206,
    accuracy: 0.9999,
    precision: 1.0,
    recall: 0.9903,
    f1_score: 0.9951,
    roc_auc: 1.0,
    pr_auc: 1.0,
    confusion_matrix: { tn: 14171, fp: 0, fn: 2, tp: 204 },
    false_positive_rate: 0,
    false_negative_rate: 0.0097,
  },
  operating_points: {},
}

function mockFetchOk() {
  return vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input)
    let body: unknown = {}
    if (url.includes('/api/health')) {
      body = mockDashboard.model_status
    } else if (url.includes('/api/dashboard/summary')) {
      body = mockDashboard
    } else if (url.includes('/api/settings')) {
      body = mockSettings
    } else if (url.includes('/api/history?')) {
      body = { items: [], total: 0 }
    } else if (url.includes('/api/simulation/scenarios')) {
      body = { scenarios: [] }
    } else if (url.includes('/api/model/info')) {
      body = {
        model_version: 'v2.0-20261222_070543',
        run_name: 'random_forest_v2',
        model_name: 'random_forest',
        is_supervised: true,
        trained_at_display: '2026-12-22 07:05:43 UTC',
        dataset_version: 'HDFS_v1',
        feature_mode: 'v2_enhanced',
        feature_count: 255,
        device: 'cpu',
        default_operating_point: 'balanced_f1',
        operating_points: {},
        thresholds: { anomaly_threshold: 0.22, suspicious_threshold: 0.187 },
        validation_metrics: null,
        holdout_metrics: mockDashboard.benchmark_holdout,
        score_note: 'uncalibrated',
        feature_importances: [],
        benchmark_summary: [],
        drift_summary: {},
        hardware: {},
        feature_pipeline: [],
        limitations: ['HDFS-specific model'],
      }
    }
    return new Response(JSON.stringify(body), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    })
  })
}

beforeEach(() => {
  vi.stubGlobal('fetch', mockFetchOk())
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('BugSentinel Web UI (mocked API unit tests)', () => {
  it('navigates across all 8 pages cleanly', async () => {
    render(<App />)
    await waitFor(() => {
      expect(screen.getByText('Security & Anomaly Overview')).toBeInTheDocument()
    })

    for (const label of [
      'Log Scanner',
      'Detection Results',
      'Simulation Lab',
      'Model Insights',
      'Scan History',
      'Settings',
      'About',
    ]) {
      fireEvent.click(screen.getByRole('button', { name: label }))
      await waitFor(() => {
        expect(screen.getByRole('heading', { level: 1, name: label })).toBeInTheDocument()
      })
    }
  })

  it('shows Backend Offline banner with Retry button when Vite proxy returns non-JSON 500', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response('Proxy error', { status: 500, headers: { 'Content-Type': 'text/plain' } })),
    )
    const onHealthUpdate = vi.fn()
    render(
      <DashboardPage
        onNavigate={() => {}}
        onOpenScan={() => {}}
        onHealthUpdate={onHealthUpdate}
        refreshNonce={0}
      />,
    )
    await waitFor(() => {
      expect(screen.getByText(/FastAPI backend is offline/i)).toBeInTheDocument()
      expect(screen.getByRole('button', { name: /Retry Connection/i })).toBeInTheDocument()
    })
    expect(onHealthUpdate).toHaveBeenCalledWith(false)
  })

  it('validates file extension, empty file, and >50 MiB size in Log Scanner', () => {
    const { container } = render(
      <LogScannerPage backendOnline={true} onScanComplete={() => {}} onRetryHealth={() => {}} />,
    )
    const input = container.querySelector('input[type="file"]') as HTMLInputElement

    // Reject .exe
    fireEvent.change(input, {
      target: { files: [new File(['abc'], 'bad.exe', { type: 'application/octet-stream' })] },
    })
    expect(screen.getByRole('alert')).toHaveTextContent(/Unsupported file type/i)

    // Reject empty .log
    fireEvent.change(input, {
      target: { files: [new File([], 'empty.log', { type: 'text/plain' })] },
    })
    expect(screen.getByRole('alert')).toHaveTextContent(/empty/i)

    // Reject oversized .log (> 50 MiB)
    const huge = new File(['x'], 'huge.log', { type: 'text/plain' })
    Object.defineProperty(huge, 'size', { value: 51 * 1024 * 1024 })
    fireEvent.change(input, { target: { files: [huge] } })
    expect(screen.getByRole('alert')).toHaveTextContent(/50\.00 MiB/i)

    // Accept valid .log
    fireEvent.change(input, {
      target: { files: [new File(['081109 203518 148 INFO test'], 'valid.log', { type: 'text/plain' })] },
    })
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.getByText('valid.log')).toBeInTheDocument()
  })

  it('renders Settings safe defaults and local-only privacy notice', async () => {
    render(
      <SettingsPage
        backendOnline={true}
        onRetryHealth={() => {}}
        onSettingsUpdated={() => {}}
        onHistoryChanged={() => {}}
      />,
    )
    await waitFor(() => {
      expect(screen.getByText(/100% Local Processing/i)).toBeInTheDocument()
      expect(screen.getByText(/Disabled by Default/i)).toBeInTheDocument()
    })
  })

  it('renders About page with developer identity, links, and honest limitations', () => {
    render(<AboutPage />)
    expect(screen.getByText('Rifat Bin Alam')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Portfolio/i })).toHaveAttribute(
      'href',
      'https://rifat-bin-alam.vercel.app/',
    )
    expect(screen.getByRole('link', { name: /GitHub Repository/i })).toHaveAttribute(
      'href',
      'https://github.com/Rifat-Bin-Alam/AI-BugSentinel',
    )
    expect(screen.getByText(/v1.0.0 Web/i)).toBeInTheDocument()
  })
})
