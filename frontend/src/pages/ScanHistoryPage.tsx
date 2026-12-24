import { useEffect, useState } from 'react'
import { Download, Eye, FileJson, Search, Trash2 } from 'lucide-react'
import { api, ApiError } from '../api/client'
import type { ScanHistoryItem } from '../api/types'
import { BackendOfflineBanner, Badge } from '../components/ui'

interface ScanHistoryPageProps {
  defaultIncludeSynthetic?: boolean
  onOpenScan: (scanId: number) => void
  onHistoryChanged: () => void
  onRetryHealth: () => void
}

export function ScanHistoryPage({
  defaultIncludeSynthetic = true,
  onOpenScan,
  onHistoryChanged,
  onRetryHealth,
}: ScanHistoryPageProps) {
  const [items, setItems] = useState<ScanHistoryItem[]>([])
  const [includeSynthetic, setIncludeSynthetic] = useState(defaultIncludeSynthetic)
  const [search, setSearch] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [confirmClear, setConfirmClear] = useState(false)
  const [loading, setLoading] = useState(true)
  const [offline, setOffline] = useState(false)

  useEffect(() => {
    setIncludeSynthetic(defaultIncludeSynthetic)
  }, [defaultIncludeSynthetic])

  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedSearch(search), 220)
    return () => window.clearTimeout(t)
  }, [search])

  useEffect(() => {
    if (!confirmClear) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setConfirmClear(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [confirmClear])

  const load = () => {
    setLoading(true)
    api
      .listHistory(includeSynthetic, debouncedSearch)
      .then((res) => {
        setOffline(false)
        setItems(res.items)
      })
      .catch((err) => {
        if (err instanceof ApiError && err.isOffline) setOffline(true)
        setItems([])
      })
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load()
  }, [includeSynthetic, debouncedSearch])

  const handleDelete = async (id: number) => {
    await api.deleteScan(id)
    load()
    onHistoryChanged()
  }

  const handleClearAll = async () => {
    await api.clearHistory()
    setConfirmClear(false)
    load()
    onHistoryChanged()
  }

  return (
    <div className="space-y-5">
      {offline && (
        <BackendOfflineBanner
          onRetry={() => {
            onRetryHealth()
            load()
          }}
        />
      )}

      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight text-white">Scan History</h2>
          <p className="mt-1 text-sm text-slate-400">
            Stored locally in SQLite on your machine. No uploaded logs leave localhost.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-500" />
            <input
              aria-label="Search scan history"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search filename or model..."
              className="input-glass w-56 py-1.5 pl-8 text-xs"
            />
          </div>

          <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={includeSynthetic}
              onChange={(e) => setIncludeSynthetic(e.target.checked)}
              className="h-4 w-4 rounded border-slate-600 bg-slate-900 text-blue-500"
            />
            Show synthetic simulations
          </label>
          <button
            onClick={() => setConfirmClear(true)}
            disabled={items.length === 0}
            className="btn-danger py-1.5 text-xs"
          >
            <Trash2 className="h-3.5 w-3.5" />
            Clear All History
          </button>
        </div>
      </div>

      <div className="glass-panel overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-400/15 bg-slate-950/60 text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-4 py-3">Date (UTC)</th>
                <th className="px-4 py-3">Source</th>
                <th className="px-4 py-3">Type</th>
                <th className="px-4 py-3">Duration</th>
                <th className="px-4 py-3">Sessions</th>
                <th className="px-4 py-3">Anomalies</th>
                <th className="px-4 py-3">Model</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-400/10">
              {loading ? (
                <tr>
                  <td colSpan={8} className="px-4 py-10 text-center text-slate-400">
                    Loading scan history...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-10 text-center text-slate-400">
                    {debouncedSearch
                      ? 'No scan records match your search.'
                      : 'No scan records saved yet.'}
                  </td>
                </tr>
              ) : (
                items.map((s) => (
                  <tr key={s.id} className="hover:bg-slate-800/40">
                    <td className="px-4 py-3 font-mono text-slate-400">
                      {s.created_at.slice(0, 19).replace('T', ' ')}
                    </td>
                    <td className="px-4 py-3 font-medium text-slate-100">{s.source_name}</td>
                    <td className="px-4 py-3">
                      <Badge tone={s.is_synthetic ? 'violet' : 'blue'}>
                        {s.is_synthetic ? 'Synthetic' : 'Real Log'}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 font-mono text-slate-300">
                      {s.duration_sec.toFixed(2)}s
                    </td>
                    <td className="px-4 py-3 text-slate-200">{s.session_count.toLocaleString()}</td>
                    <td className="px-4 py-3 font-semibold text-rose-300">
                      {s.anomaly_count.toLocaleString()}
                    </td>
                    <td className="px-4 py-3 font-mono text-slate-400">{s.model_name}</td>
                    <td className="px-4 py-3">
                      <div className="flex items-center justify-end gap-1">
                        <button
                          onClick={() => onOpenScan(s.id)}
                          title="Open results"
                          aria-label={`Open results for ${s.source_name}`}
                          className="rounded-lg p-1.5 text-blue-300 transition hover:bg-blue-500/15"
                        >
                          <Eye className="h-4 w-4" />
                        </button>
                        <a
                          href={api.exportUrl(s.id, 'csv')}
                          title="Export CSV"
                          aria-label={`Export CSV for ${s.source_name}`}
                          className="rounded-lg p-1.5 text-slate-300 transition hover:bg-slate-700"
                        >
                          <Download className="h-4 w-4" />
                        </a>
                        <a
                          href={api.exportUrl(s.id, 'json')}
                          title="Export JSON"
                          aria-label={`Export JSON for ${s.source_name}`}
                          className="rounded-lg p-1.5 text-violet-300 transition hover:bg-violet-500/15"
                        >
                          <FileJson className="h-4 w-4" />
                        </a>
                        <button
                          onClick={() => handleDelete(s.id)}
                          title="Delete record"
                          aria-label={`Delete ${s.source_name}`}
                          className="rounded-lg p-1.5 text-rose-300 transition hover:bg-rose-500/15"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Confirmation Modal */}
      {confirmClear && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Clear all scan history confirmation"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-sm"
        >
          <div className="glass-panel w-full max-w-md space-y-4 p-6">
            <h3 className="text-base font-bold text-white">Clear all scan history?</h3>
            <p className="text-sm text-slate-300">
              This permanently removes all stored scan records from the local SQLite database. Your
              trained ML models and source log files are untouched.
            </p>
            <div className="flex justify-end gap-2.5">
              <button onClick={() => setConfirmClear(false)} className="btn-secondary">
                Cancel
              </button>
              <button onClick={handleClearAll} className="btn-danger">
                Delete Everything
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
