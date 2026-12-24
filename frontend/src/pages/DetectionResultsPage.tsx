import { useEffect, useState } from 'react'
import { ArrowUpDown, ChevronLeft, ChevronRight, Download, Search } from 'lucide-react'
import { api, ApiError } from '../api/client'
import type {
  DetectionDetailResponse,
  PaginatedResults,
  ScanHistoryItem,
} from '../api/types'
import { DetailDrawer } from '../components/DetailDrawer'
import { BackendOfflineBanner, Badge } from '../components/ui'

interface DetectionResultsPageProps {
  initialScanId: number | null
  initialEntityId: string | null
  defaultPageSize?: number
  onClearInitialEntity: () => void
  onRetryHealth: () => void
}

export function DetectionResultsPage({
  initialScanId,
  initialEntityId,
  defaultPageSize = 50,
  onClearInitialEntity,
  onRetryHealth,
}: DetectionResultsPageProps) {
  const [scans, setScans] = useState<ScanHistoryItem[]>([])
  const [scanId, setScanId] = useState<number | null>(initialScanId)
  const [search, setSearch] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [labelFilter, setLabelFilter] = useState('All')
  const [severityFilter, setSeverityFilter] = useState('All')
  const [sortBy, setSortBy] = useState('anomaly_score')
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc')
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(defaultPageSize)
  const [results, setResults] = useState<PaginatedResults | null>(null)
  const [loading, setLoading] = useState(false)
  const [offline, setOffline] = useState(false)
  const [detail, setDetail] = useState<DetectionDetailResponse | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)

  useEffect(() => {
    setPageSize(defaultPageSize)
  }, [defaultPageSize])

  useEffect(() => {
    const t = window.setTimeout(() => {
      setDebouncedSearch(search)
      setPage(1)
    }, 250)
    return () => window.clearTimeout(t)
  }, [search])

  const loadScans = () => {
    api
      .listHistory(true)
      .then((res) => {
        setOffline(false)
        setScans(res.items)
        if (!scanId && res.items.length > 0) {
          setScanId(initialScanId ?? res.items[0].id)
        }
      })
      .catch((err) => {
        if (err instanceof ApiError && err.isOffline) setOffline(true)
      })
  }

  useEffect(() => {
    loadScans()
  }, [])

  useEffect(() => {
    if (initialScanId) setScanId(initialScanId)
  }, [initialScanId])

  useEffect(() => {
    if (!scanId) return
    setLoading(true)
    api
      .getResults({
        scanId,
        page,
        pageSize,
        search: debouncedSearch,
        label: labelFilter,
        severity: severityFilter,
        sortBy,
        sortDir,
      })
      .then((res) => {
        setOffline(false)
        setResults(res)
      })
      .catch((err) => {
        if (err instanceof ApiError && err.isOffline) setOffline(true)
        setResults(null)
      })
      .finally(() => setLoading(false))
  }, [scanId, page, pageSize, debouncedSearch, labelFilter, severityFilter, sortBy, sortDir])

  useEffect(() => {
    if (scanId && initialEntityId) {
      openDetail(scanId, initialEntityId)
      onClearInitialEntity()
    }
  }, [scanId, initialEntityId])

  const openDetail = async (targetScanId: number, entityId: string) => {
    setDetailLoading(true)
    setDetail(null)
    try {
      const res = await api.getDetail(targetScanId, entityId)
      setDetail(res)
    } catch (err) {
      if (err instanceof ApiError && err.isOffline) setOffline(true)
    } finally {
      setDetailLoading(false)
    }
  }

  const toggleSort = (col: string) => {
    if (sortBy === col) {
      setSortDir((prev) => (prev === 'desc' ? 'asc' : 'desc'))
    } else {
      setSortBy(col)
      setSortDir('desc')
    }
    setPage(1)
  }

  return (
    <div className="space-y-5">
      {offline && (
        <BackendOfflineBanner
          onRetry={() => {
            onRetryHealth()
            loadScans()
          }}
        />
      )}

      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight text-white">Detection Results</h2>
          <p className="mt-1 text-sm text-slate-400">
            Server-paginated results table. Click any session row (or press Enter) to inspect ML
            evidence and root-cause hypotheses.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {scanId && (
            <>
              <a href={api.exportUrl(scanId, 'csv')} className="btn-secondary py-1.5 text-xs">
                <Download className="h-3.5 w-3.5" />
                Export CSV
              </a>
              <a href={api.exportUrl(scanId, 'json')} className="btn-primary py-1.5 text-xs">
                <Download className="h-3.5 w-3.5" />
                Export JSON
              </a>
            </>
          )}
        </div>
      </div>

      {/* Scan selector + filters */}
      <div className="glass-panel grid grid-cols-1 gap-3 p-4 md:grid-cols-12">
        <div className="md:col-span-3">
          <select
            aria-label="Select scan"
            value={scanId ?? ''}
            onChange={(e) => {
              setScanId(Number(e.target.value) || null)
              setPage(1)
            }}
            className="input-glass w-full"
          >
            {scans.length === 0 && <option value="">No scans available</option>}
            {scans.map((s) => (
              <option key={s.id} value={s.id}>
                #{s.id} · {s.source_name} {s.is_synthetic ? '[SYNTH]' : ''}
              </option>
            ))}
          </select>
        </div>

        <div className="relative md:col-span-4">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
          <input
            aria-label="Search detection results"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search session ID, explanation, or message..."
            className="input-glass w-full pl-9"
          />
        </div>

        <div className="md:col-span-2">
          <select
            aria-label="Filter by label"
            value={labelFilter}
            onChange={(e) => {
              setLabelFilter(e.target.value)
              setPage(1)
            }}
            className="input-glass w-full"
          >
            <option value="All">All Labels</option>
            <option value="Anomaly">Anomaly</option>
            <option value="Suspicious">Suspicious</option>
            <option value="Normal">Normal</option>
          </select>
        </div>

        <div className="md:col-span-2">
          <select
            aria-label="Filter by severity"
            value={severityFilter}
            onChange={(e) => {
              setSeverityFilter(e.target.value)
              setPage(1)
            }}
            className="input-glass w-full"
          >
            <option value="All">All Severities</option>
            <option value="Critical">Critical</option>
            <option value="High">High</option>
            <option value="Medium">Medium</option>
            <option value="Low">Low</option>
          </select>
        </div>

        <div className="md:col-span-1">
          <select
            aria-label="Rows per page"
            value={pageSize}
            onChange={(e) => {
              setPageSize(Number(e.target.value))
              setPage(1)
            }}
            className="input-glass w-full px-2"
          >
            <option value={25}>25</option>
            <option value={50}>50</option>
            <option value={100}>100</option>
          </select>
        </div>
      </div>

      {/* Results Table */}
      <div className="glass-panel overflow-hidden">
        {results && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-400/15 px-5 py-3 text-xs text-slate-400">
            <div className="flex flex-wrap items-center gap-3">
              <span className="font-medium text-slate-200">{results.source_name}</span>
              {results.is_synthetic && <Badge tone="violet">SYNTHETIC</Badge>}
              <span>
                {results.total_filtered.toLocaleString()} matching /{' '}
                {results.summary.total_sessions.toLocaleString()} total
              </span>
            </div>
            <span>
              Threshold ({results.operating_point?.name}):{' '}
              <strong className="font-mono text-slate-200">
                {results.operating_point?.anomaly_threshold?.toFixed(4) ?? '—'}
              </strong>
            </span>
          </div>
        )}

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-400/15 bg-slate-950/60 text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                {[
                  { key: 'entity_id', label: 'Session ID' },
                  { key: 'predicted_label', label: 'Prediction' },
                  { key: 'anomaly_score', label: 'Model Score (Uncal.)' },
                  { key: 'severity_estimate', label: 'Severity' },
                  { key: 'event_count', label: 'Events' },
                  { key: 'first_timestamp', label: 'Timestamp' },
                ].map((col) => (
                  <th key={col.key} className="px-4 py-3">
                    <button
                      onClick={() => toggleSort(col.key)}
                      className="inline-flex items-center gap-1 hover:text-white"
                    >
                      <span>{col.label}</span>
                      <ArrowUpDown className="h-3 w-3 opacity-60" />
                    </button>
                  </th>
                ))}
                <th className="px-4 py-3">Evidence Summary</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-400/10">
              {loading ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-slate-400">
                    Loading scan results...
                  </td>
                </tr>
              ) : !results || results.items.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-slate-400">
                    No matching detection records found.
                  </td>
                </tr>
              ) : (
                results.items.map((r) => (
                  <tr
                    key={r.entity_id}
                    tabIndex={0}
                    onClick={() => scanId && openDetail(scanId, r.entity_id)}
                    onKeyDown={(e) => {
                      if ((e.key === 'Enter' || e.key === ' ') && scanId) {
                        e.preventDefault()
                        openDetail(scanId, r.entity_id)
                      }
                    }}
                    className="cursor-pointer transition hover:bg-blue-500/10 focus:bg-blue-500/15 focus:outline-none"
                  >
                    <td className="px-4 py-3 font-mono font-medium text-slate-100">
                      {r.entity_id}
                    </td>
                    <td className="px-4 py-3">
                      <Badge
                        tone={
                          r.predicted_label.toLowerCase() as 'normal' | 'suspicious' | 'anomaly'
                        }
                      >
                        {r.predicted_label}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 font-mono text-slate-200">
                      {r.anomaly_score.toFixed(4)}
                    </td>
                    <td className="px-4 py-3">
                      <Badge
                        tone={
                          r.severity_estimate.toLowerCase() as
                            | 'critical'
                            | 'high'
                            | 'medium'
                            | 'low'
                        }
                      >
                        {r.severity_estimate}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-slate-300">{r.event_count}</td>
                    <td className="px-4 py-3 font-mono text-slate-400">
                      {r.first_timestamp ? r.first_timestamp.slice(0, 19) : 'N/A'}
                    </td>
                    <td className="max-w-xs truncate px-4 py-3 text-slate-400">{r.explanation}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        {results && results.total_pages > 1 && (
          <div className="flex items-center justify-between border-t border-slate-400/15 px-5 py-3 text-xs text-slate-400">
            <span>
              Page <strong className="text-white">{results.page}</strong> of{' '}
              <strong className="text-white">{results.total_pages}</strong>
            </span>
            <div className="flex items-center gap-2">
              <button
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={results.page <= 1}
                className="btn-secondary px-2.5 py-1 text-xs"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                Prev
              </button>
              <button
                onClick={() => setPage((p) => Math.min(results.total_pages, p + 1))}
                disabled={results.page >= results.total_pages}
                className="btn-secondary px-2.5 py-1 text-xs"
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}
      </div>

      <DetailDrawer
        detail={detail}
        loading={detailLoading}
        onClose={() => {
          setDetail(null)
          setDetailLoading(false)
        }}
      />
    </div>
  )
}
