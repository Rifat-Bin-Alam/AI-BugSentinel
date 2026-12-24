import { useEffect, useState } from 'react'
import { AlertCircle, Cpu, Database, Layers, ShieldAlert } from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { api, ApiError } from '../api/client'
import type { ModelInfo } from '../api/types'
import { BackendOfflineBanner, Badge, StatCard } from '../components/ui'

const TOOLTIP_STYLE = {
  backgroundColor: 'rgba(10, 16, 32, 0.94)',
  border: '1px solid rgba(148, 163, 184, 0.25)',
  borderRadius: '10px',
  color: '#f1f5f9',
  fontSize: '12px',
}

export function ModelInsightsPage() {
  const [info, setInfo] = useState<ModelInfo | null>(null)
  const [offline, setOffline] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = () => {
    setError(null)
    api
      .getModelInfo()
      .then((res) => {
        setInfo(res)
        setOffline(false)
      })
      .catch((err) => {
        if (err instanceof ApiError && err.isOffline) setOffline(true)
        else setError(err instanceof Error ? err.message : 'Failed to load model info.')
      })
  }

  useEffect(() => {
    load()
  }, [])

  const benchData = (info?.benchmark_summary ?? []).map((row) => ({
    name: String(row.run_name ?? '')
      .replace('isolation_forest_v1_baseline', 'iso forest v1')
      .replace('isolation_forest_v2_tuned', 'iso forest v2')
      .replace('hist_gradient_boosting_v2', 'hist gbm')
      .replace('logistic_regression_v2', 'log reg')
      .replace('_v2', '')
      .replace('_baseline', ' (base)')
      .replace(/_/g, ' '),
    Precision: Number(row.holdout_precision ?? 0),
    Recall: Number(row.holdout_recall ?? 0),
    F1: Number(row.holdout_f1 ?? 0),
  }))

  const driftPhases = (info?.drift_summary?.phases ?? []).map((p) => ({
    phase: p.phase
      .replace('Train (Early+Trans)', 'Train')
      .replace('Val (Mixed)', 'Val')
      .replace('Holdout (Late)', 'Holdout')
      .replace('Holdout ', ''),
    e21Pct: Number((p.normal_has_E21_rate * 100).toFixed(1)),
  }))

  const topDrift = (info?.drift_summary?.top_drifted_features ?? []).slice(0, 8)
  const holdout = info?.holdout_metrics

  return (
    <div className="space-y-6">
      {offline && <BackendOfflineBanner onRetry={load} />}
      {error && (
        <div className="flex items-center gap-2 rounded-xl border border-rose-500/35 bg-rose-950/35 p-4 text-sm text-rose-200">
          <AlertCircle className="h-4 w-4 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      <div>
        <h2 className="text-2xl font-bold tracking-tight text-white">Model Insights</h2>
        <p className="mt-1 text-sm text-slate-400">
          Verified metadata, real feature importances, chronological split methodology, and
          temporal drift findings from the production Random Forest v2 engine.
        </p>
      </div>

      {info && (
        <>
          {/* KPIs */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard
              label="Production Model"
              value={info.run_name}
              subtext={info.model_version}
              accent="blue"
              icon={<Cpu className="h-4 w-4" />}
            />
            <StatCard
              label="Default Threshold"
              value={info.thresholds.anomaly_threshold?.toFixed(4) ?? '—'}
              subtext={`suspicious: ${info.thresholds.suspicious_threshold?.toFixed(4) ?? '—'}`}
              accent="violet"
            />
            <StatCard
              label="Features"
              value={String(info.feature_count)}
              subtext={info.feature_mode}
              accent="emerald"
              icon={<Layers className="h-4 w-4" />}
            />
            <StatCard
              label="Holdout F1 (HDFS_v1)"
              value={holdout ? `${(holdout.f1_score * 100).toFixed(2)}%` : '—'}
              subtext={
                holdout
                  ? `PR-AUC ${holdout.pr_auc?.toFixed(4)} · FP=${holdout.confusion_matrix.fp}`
                  : ''
              }
              accent="amber"
              icon={<Database className="h-4 w-4" />}
            />
          </div>

          {/* Dataset & Split Methodology */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="glass-panel space-y-3 p-5">
              <h3 className="text-sm font-semibold text-white">Model &amp; Runtime Details</h3>
              <dl className="grid grid-cols-2 gap-3 text-xs">
                <div>
                  <dt className="text-slate-400">Dataset</dt>
                  <dd className="mt-0.5 font-medium text-slate-100">{info.dataset_version}</dd>
                </div>
                <div>
                  <dt className="text-slate-400">Trained Timestamp</dt>
                  <dd className="mt-0.5 font-medium text-slate-100">{info.trained_at_display}</dd>
                </div>
                <div>
                  <dt className="text-slate-400">Inference Device</dt>
                  <dd className="mt-0.5 font-medium text-slate-100">
                    {info.device.toUpperCase()} (native Random Forest)
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-400">Host Hardware</dt>
                  <dd className="mt-0.5 font-medium text-slate-100">
                    {info.hardware.cpu_cores}C/{info.hardware.cpu_threads}T ·{' '}
                    {info.hardware.ram_total_gb} GiB RAM
                    {info.hardware.gpu_name ? ` · ${info.hardware.gpu_name}` : ''}
                  </dd>
                </div>
              </dl>
              <div className="border-t border-slate-400/10 pt-3">
                <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Validation-Tuned Operating Points
                </div>
                <div className="flex flex-wrap gap-2">
                  {Object.entries(info.operating_points).map(([name, pt]) => (
                    <div key={name} className="glass-subtle px-3 py-1.5 text-xs">
                      <span className="font-semibold text-blue-300">{name}</span>
                      <span className="ml-2 font-mono text-slate-300">
                        thr={pt.anomaly_threshold.toFixed(4)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>

            <div className="glass-panel space-y-3 p-5">
              <h3 className="text-sm font-semibold text-white">
                Feature Engineering &amp; Chronological Methodology
              </h3>
              <div className="space-y-2.5">
                {info.feature_pipeline.map((step, i) => (
                  <div key={step.stage} className="glass-subtle flex gap-3 p-3">
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-blue-500/20 text-xs font-bold text-blue-300">
                      {i + 1}
                    </span>
                    <div>
                      <div className="text-xs font-semibold text-white">{step.stage}</div>
                      <div className="mt-0.5 text-[11px] leading-relaxed text-slate-400">
                        {step.details}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Feature Importances & Benchmark Comparison */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="glass-panel p-5">
              <h3 className="mb-1 text-sm font-semibold text-white">
                Top Feature Importances (Random Forest v2)
              </h3>
              <p className="mb-3 text-xs text-slate-400">
                Extracted directly from the loaded scikit-learn estimator.
              </p>
              <div className="h-80">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={info.feature_importances.slice(0, 12)}
                    layout="vertical"
                    margin={{ left: 30, right: 16 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                    <XAxis type="number" tick={{ fill: '#94A3B8', fontSize: 10 }} />
                    <YAxis
                      type="category"
                      dataKey="feature"
                      width={130}
                      tick={{ fill: '#CBD5E1', fontSize: 10 }}
                    />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Bar dataKey="importance" fill="#3B82F6" radius={[0, 5, 5, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="glass-panel p-5">
              <div className="mb-1 flex items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-white">
                  Full-Timeline Holdout Comparison
                </h3>
                <Badge tone="violet">Part 1 Benchmark</Badge>
              </div>
              <p className="mb-3 text-xs text-slate-400">
                Untouched Deciles 8–9 holdout (14,377 blocks; severe E21 drift in Decile 8).
              </p>
              <div className="h-80">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={benchData} margin={{ left: 8, right: 12, bottom: 56 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                    <XAxis
                      dataKey="name"
                      angle={-30}
                      textAnchor="end"
                      interval={0}
                      tick={{ fill: '#94A3B8', fontSize: 10 }}
                    />
                    <YAxis
                      domain={[0, 1]}
                      ticks={[0, 0.25, 0.5, 0.75, 1]}
                      tick={{ fill: '#94A3B8', fontSize: 10 }}
                    />
                    <Tooltip contentStyle={TOOLTIP_STYLE} />
                    <Legend verticalAlign="top" wrapperStyle={{ fontSize: '11px' }} />
                    <Bar dataKey="Precision" fill="#3B82F6" radius={[3, 3, 0, 0]} />
                    <Bar dataKey="Recall" fill="#34D399" radius={[3, 3, 0, 0]} />
                    <Bar dataKey="F1" fill="#8B5CF6" radius={[3, 3, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          {/* Full-Timeline Model Comparison Table */}
          {info.benchmark_summary.length > 0 && (
            <div className="glass-panel overflow-hidden">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-400/15 px-5 py-3.5">
                <div>
                  <h3 className="text-sm font-semibold text-white">
                    Model Comparison — Full 38.7h HDFS_v1 Timeline Holdout
                  </h3>
                  <p className="mt-0.5 text-xs text-slate-400">
                    Validation-ranked benchmark across 71,883 blocks (43.1k Train / 14.4k Val /
                    14.4k untouched Holdout).
                  </p>
                </div>
                <Badge tone="normal">Selected: random_forest_v2</Badge>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-400/15 bg-slate-950/60 text-[11px] uppercase tracking-wider text-slate-400">
                    <tr>
                      <th className="px-4 py-2.5">Model</th>
                      <th className="px-3 py-2.5">Type</th>
                      <th className="px-3 py-2.5">Val PR-AUC</th>
                      <th className="px-3 py-2.5">Precision</th>
                      <th className="px-3 py-2.5">Recall</th>
                      <th className="px-3 py-2.5">F1</th>
                      <th className="px-3 py-2.5">PR-AUC</th>
                      <th className="px-3 py-2.5">FP / FN</th>
                      <th className="px-3 py-2.5">Train (s)</th>
                      <th className="px-4 py-2.5">Infer (s)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-400/10">
                    {info.benchmark_summary.map((row) => {
                      const runName = String(row.run_name ?? '')
                      const isProd = runName === info.run_name
                      return (
                        <tr
                          key={runName}
                          className={
                            isProd ? 'bg-blue-500/10 font-medium text-white' : 'hover:bg-slate-800/40'
                          }
                        >
                          <td className="px-4 py-2.5 font-mono">
                            {runName}
                            {isProd && (
                              <span className="ml-2 rounded bg-emerald-500/20 px-1.5 py-0.5 font-sans text-[10px] font-semibold text-emerald-300">
                                PROD
                              </span>
                            )}
                          </td>
                          <td className="px-3 py-2.5 text-slate-400">
                            {String(row.type ?? (runName.includes('isolation') ? 'unsupervised' : 'supervised')) ===
                            'unsupervised'
                              ? 'Unsup'
                              : 'Sup'}
                          </td>
                          <td className="px-3 py-2.5 font-mono">
                            {row.val_pr_auc != null ? Number(row.val_pr_auc).toFixed(4) : '—'}
                          </td>
                          <td className="px-3 py-2.5 font-mono">
                            {row.holdout_precision != null
                              ? `${(Number(row.holdout_precision) * 100).toFixed(2)}%`
                              : '—'}
                          </td>
                          <td className="px-3 py-2.5 font-mono">
                            {row.holdout_recall != null
                              ? `${(Number(row.holdout_recall) * 100).toFixed(2)}%`
                              : '—'}
                          </td>
                          <td className="px-3 py-2.5 font-mono">
                            {row.holdout_f1 != null
                              ? `${(Number(row.holdout_f1) * 100).toFixed(2)}%`
                              : '—'}
                          </td>
                          <td className="px-3 py-2.5 font-mono">
                            {row.holdout_pr_auc != null ? Number(row.holdout_pr_auc).toFixed(4) : '—'}
                          </td>
                          <td className="px-3 py-2.5 font-mono text-slate-300">
                            {row.fp ?? '—'} / {row.fn ?? '—'}
                          </td>
                          <td className="px-3 py-2.5 font-mono text-slate-400">
                            {row.train_sec != null ? Number(row.train_sec).toFixed(2) : '—'}
                          </td>
                          <td className="px-4 py-2.5 font-mono text-slate-400">
                            {row.infer_sec != null ? Number(row.infer_sec).toFixed(3) : '—'}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Temporal Drift Analysis */}
          {driftPhases.length > 0 && (
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <div className="glass-panel p-5">
                <h3 className="mb-1 text-sm font-semibold text-white">
                  Lifecycle Completion Shift (E21 Delete Rate)
                </h3>
                <p className="mb-3 text-xs text-slate-400">
                  Normal blocks deleted dropped from 93.3% (Train) to 15.1% (Holdout Decile 8).
                </p>
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={driftPhases} margin={{ left: 4, right: 12, bottom: 26 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                      <XAxis
                        dataKey="phase"
                        angle={-18}
                        textAnchor="end"
                        interval={0}
                        tick={{ fill: '#94A3B8', fontSize: 10 }}
                      />
                      <YAxis
                        domain={[0, 100]}
                        ticks={[0, 25, 50, 75, 100]}
                        tick={{ fill: '#94A3B8', fontSize: 10 }}
                        unit="%"
                      />
                      <Tooltip contentStyle={TOOLTIP_STYLE} />
                      <Bar dataKey="e21Pct" name="Normal E21 Deleted %" radius={[5, 5, 0, 0]}>
                        {driftPhases.map((p) => (
                          <Cell
                            key={p.phase}
                            fill={p.e21Pct < 40 ? '#FB7185' : p.e21Pct < 75 ? '#FBBF24' : '#3B82F6'}
                          />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="glass-panel p-5">
                <h3 className="mb-1 text-sm font-semibold text-white">
                  Top Drifted Features (PSI: Train vs Holdout)
                </h3>
                <p className="mb-3 text-xs text-slate-400">
                  PSI ≥ 0.25 indicates substantial distribution shift between workload phases.
                </p>
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={topDrift} layout="vertical" margin={{ left: 30, right: 16 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                      <XAxis type="number" tick={{ fill: '#94A3B8', fontSize: 10 }} />
                      <YAxis
                        type="category"
                        dataKey="feature"
                        width={130}
                        tick={{ fill: '#CBD5E1', fontSize: 10 }}
                      />
                      <Tooltip contentStyle={TOOLTIP_STYLE} />
                      <ReferenceLine x={0.25} stroke="#FBBF24" strokeDasharray="4 4" />
                      <Bar dataKey="psi" fill="#FB7185" radius={[0, 5, 5, 0]} name="PSI" />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>
          )}

          {/* Limitations */}
          <div className="glass-panel border-amber-400/20 bg-amber-500/5 p-5">
            <div className="mb-2.5 flex items-center gap-2 text-sm font-semibold text-amber-200">
              <ShieldAlert className="h-4 w-4" />
              <span>Known Limitations &amp; Honest Interpretation</span>
            </div>
            <ul className="space-y-1.5 text-xs leading-relaxed text-slate-300">
              {info.limitations.map((lim, i) => (
                <li key={i} className="flex gap-2">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-amber-400" />
                  <span>{lim}</span>
                </li>
              ))}
            </ul>
          </div>
        </>
      )}
    </div>
  )
}
