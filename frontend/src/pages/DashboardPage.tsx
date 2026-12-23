import { useEffect, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Cpu,
  FlaskConical,
  ScanSearch,
  ShieldCheck,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Line,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { api, ApiError } from '../api/client'
import type { DashboardSummary, PageKey } from '../api/types'
import { BackendOfflineBanner, Badge, StatCard } from '../components/ui'

interface DashboardPageProps {
  onNavigate: (page: PageKey) => void
  onOpenScan: (scanId: number, entityId?: string) => void
  onHealthUpdate: (online: boolean) => void
  refreshNonce: number
}

const TOOLTIP_STYLE = {
  backgroundColor: 'rgba(10, 16, 32, 0.94)',
  border: '1px solid rgba(148, 163, 184, 0.25)',
  borderRadius: '10px',
  color: '#f1f5f9',
  fontSize: '12px',
}

export function DashboardPage({
  onNavigate,
  onOpenScan,
  onHealthUpdate,
  refreshNonce,
}: DashboardPageProps) {
  const [data, setData] = useState<DashboardSummary | null>(null)
  const [offline, setOffline] = useState(false)
  const [loading, setLoading] = useState(true)

  const load = async () => {
    setLoading(true)
    try {
      const res = await api.getDashboardSummary(false)
      setData(res)
      setOffline(false)
      onHealthUpdate(true)
    } catch (err) {
      if (err instanceof ApiError && err.isOffline) {
        setOffline(true)
        onHealthUpdate(false)
      }
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
  }, [refreshNonce])

  const distData = data
    ? [
        { name: 'Normal', value: data.total_normal, color: '#34D399' },
        { name: 'Suspicious', value: data.total_suspicious, color: '#FBBF24' },
        { name: 'Anomaly', value: data.total_anomalies, color: '#FB7185' },
      ].filter((d) => d.value > 0)
    : []

  const sevData = data
    ? [
        { name: 'Critical', count: data.severity_counts.Critical ?? 0, color: '#F43F5E' },
        { name: 'High', count: data.severity_counts.High ?? 0, color: '#FB923C' },
        { name: 'Medium', count: data.severity_counts.Medium ?? 0, color: '#FBBF24' },
        { name: 'Low', count: data.severity_counts.Low ?? 0, color: '#38BDF8' },
      ]
    : []

  const timelineData = data
    ? [...data.recent_scans]
        .reverse()
        .map((s) => ({
          name: `#${s.id}`,
          sessions: s.session_count,
          anomalies: s.anomaly_count,
        }))
    : []

  const holdout = data?.benchmark_holdout

  return (
    <div className="space-y-6">
      {offline && <BackendOfflineBanner onRetry={load} />}

      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight text-white">
            Security &amp; Anomaly Overview
          </h2>
          <p className="mt-1 text-sm text-slate-400">
            Live workspace metrics strictly from your local scans — separate from offline HDFS_v1
            benchmark evaluations.
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          <button onClick={() => onNavigate('simulation')} className="btn-secondary">
            <FlaskConical className="h-4 w-4 text-violet-400" />
            <span>Simulation Lab</span>
          </button>
          <button onClick={() => onNavigate('scanner')} className="btn-primary">
            <ScanSearch className="h-4 w-4" />
            <span>Scan Log File</span>
          </button>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label="Total Scans"
          value={data ? data.total_scans.toLocaleString() : '—'}
          subtext={data ? `${data.total_sessions.toLocaleString()} sessions analyzed` : 'Waiting for backend'}
          accent="blue"
          icon={<Activity className="h-4 w-4" />}
        />
        <StatCard
          label="Anomalies Flagged"
          value={data ? data.total_anomalies.toLocaleString() : '—'}
          subtext={
            data
              ? `${(data.detection_rate * 100).toFixed(2)}% detection rate`
              : 'Real user scans'
          }
          accent="rose"
          icon={<AlertTriangle className="h-4 w-4" />}
        />
        <StatCard
          label="Normal Sessions"
          value={data ? data.total_normal.toLocaleString() : '—'}
          subtext={data ? `${data.total_suspicious.toLocaleString()} suspicious` : 'Within baseline'}
          accent="emerald"
          icon={<ShieldCheck className="h-4 w-4" />}
        />
        <StatCard
          label="Active Model"
          value={data?.model_status.model_loaded ? data.model_status.model_name : 'Offline'}
          subtext={
            data?.model_status.model_loaded
              ? `${data.model_status.model_version}`
              : 'Start FastAPI backend'
          }
          accent="violet"
          icon={<Cpu className="h-4 w-4" />}
        />
      </div>

      {/* Empty State vs Populated Charts */}
      {!loading && data && data.total_scans === 0 ? (
        <div className="glass-panel flex flex-col items-center justify-center px-8 py-14 text-center">
          <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-blue-600/30 to-violet-600/30 ring-1 ring-blue-400/30">
            <ScanSearch className="h-7 w-7 text-blue-300" />
          </div>
          <h3 className="text-lg font-bold text-white">No local scans recorded yet</h3>
          <p className="mt-2 max-w-lg text-sm leading-relaxed text-slate-400">
            Upload a real log file or scan the bundled official LogHub{' '}
            <code className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-xs text-slate-200">
              hdfs_sample.log
            </code>{' '}
            to populate live charts, recent anomaly alerts, and explainable detections.
          </p>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            <button onClick={() => onNavigate('scanner')} className="btn-primary">
              <ScanSearch className="h-4 w-4" />
              <span>Open Log Scanner</span>
            </button>
            <button onClick={() => onNavigate('simulation')} className="btn-secondary">
              <FlaskConical className="h-4 w-4 text-violet-400" />
              <span>Try Simulation Lab</span>
            </button>
          </div>
        </div>
      ) : (
        data &&
        data.total_scans > 0 && (
          <>
            {/* Charts Row */}
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
              <div className="glass-panel p-5">
                <h3 className="mb-3 text-sm font-semibold text-white">Session Distribution</h3>
                <div className="h-56">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={distData}
                        dataKey="value"
                        nameKey="name"
                        cx="50%"
                        cy="50%"
                        innerRadius={52}
                        outerRadius={78}
                        paddingAngle={3}
                        stroke="rgba(6, 9, 19, 0.9)"
                        strokeWidth={2}
                      >
                        {distData.map((entry) => (
                          <Cell key={entry.name} fill={entry.color} />
                        ))}
                      </Pie>
                      <Tooltip contentStyle={TOOLTIP_STYLE} />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
                <div className="mt-1 flex flex-wrap justify-center gap-4 text-xs text-slate-300">
                  {distData.map((d) => (
                    <span key={d.name} className="flex items-center gap-1.5">
                      <span
                        className="h-2.5 w-2.5 rounded-full"
                        style={{ backgroundColor: d.color }}
                      />
                      {d.name} ({d.value.toLocaleString()})
                    </span>
                  ))}
                </div>
              </div>

              <div className="glass-panel p-5">
                <h3 className="mb-3 text-sm font-semibold text-white">Severity Breakdown</h3>
                <div className="h-60">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={sevData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                      <XAxis dataKey="name" tick={{ fill: '#94A3B8', fontSize: 12 }} axisLine={false} tickLine={false} />
                      <YAxis tick={{ fill: '#94A3B8', fontSize: 11 }} axisLine={false} tickLine={false} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} />
                      <Bar dataKey="count" radius={[6, 6, 0, 0]}>
                        {sevData.map((entry) => (
                          <Cell key={entry.name} fill={entry.color} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="glass-panel p-5">
                <h3 className="mb-3 text-sm font-semibold text-white">Recent Scan Activity</h3>
                <div className="h-60">
                  <ResponsiveContainer width="100%" height="100%">
                    <ComposedChart data={timelineData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                      <XAxis dataKey="name" tick={{ fill: '#94A3B8', fontSize: 11 }} axisLine={false} tickLine={false} />
                      <YAxis tick={{ fill: '#94A3B8', fontSize: 11 }} axisLine={false} tickLine={false} />
                      <Tooltip contentStyle={TOOLTIP_STYLE} />
                      <Bar dataKey="sessions" fill="rgba(59, 130, 246, 0.35)" radius={[5, 5, 0, 0]} name="Sessions" />
                      <Line type="monotone" dataKey="anomalies" stroke="#FB7185" strokeWidth={2.2} dot={{ r: 3.5 }} name="Anomalies" />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>

            {/* Tables Row */}
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <div className="glass-panel p-5">
                <div className="mb-3 flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-white">Recent Scans</h3>
                  <button
                    onClick={() => onNavigate('history')}
                    className="flex items-center gap-1 text-xs font-medium text-blue-400 hover:text-blue-300"
                  >
                    <span>View all</span>
                    <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-400/15 text-[11px] uppercase text-slate-400">
                      <tr>
                        <th className="py-2 pr-3">Source</th>
                        <th className="py-2 px-2">Sessions</th>
                        <th className="py-2 px-2">Anomalies</th>
                        <th className="py-2 pl-2 text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-400/10">
                      {data.recent_scans.slice(0, 6).map((s) => (
                        <tr key={s.id} className="hover:bg-slate-800/40">
                          <td className="py-2.5 pr-3 font-medium text-slate-200">{s.source_name}</td>
                          <td className="py-2.5 px-2 text-slate-300">
                            {s.session_count.toLocaleString()}
                          </td>
                          <td className="py-2.5 px-2 font-semibold text-rose-300">
                            {s.anomaly_count.toLocaleString()}
                          </td>
                          <td className="py-2.5 pl-2 text-right">
                            <button
                              onClick={() => onOpenScan(s.id)}
                              className="text-blue-400 hover:underline"
                            >
                              Inspect
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="glass-panel p-5">
                <div className="mb-3 flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-white">Recent Anomaly Alerts</h3>
                  <button
                    onClick={() => onNavigate('results')}
                    className="flex items-center gap-1 text-xs font-medium text-blue-400 hover:text-blue-300"
                  >
                    <span>Results explorer</span>
                    <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-400/15 text-[11px] uppercase text-slate-400">
                      <tr>
                        <th className="py-2 pr-2">Session ID</th>
                        <th className="py-2 px-2">Score</th>
                        <th className="py-2 px-2">Severity</th>
                        <th className="py-2 pl-2 text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-400/10">
                      {data.recent_alerts.slice(0, 6).map((a, idx) => (
                        <tr key={`${a.scan_id}-${a.entity_id}-${idx}`} className="hover:bg-slate-800/40">
                          <td className="py-2.5 pr-2 font-mono text-slate-200">{a.entity_id}</td>
                          <td className="py-2.5 px-2 font-mono text-slate-300">
                            {a.anomaly_score.toFixed(4)}
                          </td>
                          <td className="py-2.5 px-2">
                            <Badge tone={a.severity_estimate.toLowerCase() as 'critical' | 'high' | 'medium' | 'low'}>
                              {a.severity_estimate}
                            </Badge>
                          </td>
                          <td className="py-2.5 pl-2 text-right">
                            <button
                              onClick={() => onOpenScan(a.scan_id, a.entity_id)}
                              className="text-blue-400 hover:underline"
                            >
                              Details
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </>
        )
      )}

      {/* Offline Historical Benchmark Reference (Explicitly Separated) */}
      <div className="glass-panel p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-2.5">
              <h3 className="text-sm font-semibold text-white">
                Offline HDFS_v1 Holdout Benchmark Reference
              </h3>
              <Badge tone="violet">Historical Evaluation · Not Live Accuracy</Badge>
            </div>
            <p className="mt-1 text-xs text-slate-400">
              Reported from the untouched late-time holdout split (Deciles 8–9,{' '}
              {holdout ? holdout.evaluated_sessions.toLocaleString() : '14,377'} blocks) of the
              full 38.7h LogHub HDFS_v1 timeline.
            </p>
          </div>
          <button onClick={() => onNavigate('insights')} className="btn-secondary py-1.5 text-xs">
            Model Insights
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>

        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
          {[
            { label: 'Precision', val: holdout ? `${(holdout.precision * 100).toFixed(2)}%` : '—' },
            { label: 'Recall', val: holdout ? `${(holdout.recall * 100).toFixed(2)}%` : '—' },
            { label: 'F1 Score', val: holdout ? `${(holdout.f1_score * 100).toFixed(2)}%` : '—' },
            {
              label: 'PR-AUC',
              val: holdout?.pr_auc != null ? holdout.pr_auc.toFixed(4) : '—',
            },
            {
              label: 'ROC-AUC',
              val: holdout?.roc_auc != null ? holdout.roc_auc.toFixed(4) : '—',
            },
            {
              label: 'FP / FN',
              val: holdout
                ? `${holdout.confusion_matrix.fp} / ${holdout.confusion_matrix.fn}`
                : '—',
            },
          ].map((m) => (
            <div key={m.label} className="glass-subtle px-3.5 py-2.5">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                {m.label}
              </div>
              <div className="mt-0.5 text-lg font-bold text-white">{m.val}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
