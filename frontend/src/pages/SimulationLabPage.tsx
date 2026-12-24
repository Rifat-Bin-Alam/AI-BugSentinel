import { useEffect, useMemo, useState } from 'react'
import { AlertTriangle, Download, Eye, FlaskConical, Loader2, Play } from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { api, ApiError } from '../api/client'
import type { SimulationRunResponse, SimulationScenario } from '../api/types'
import { BackendOfflineBanner, Badge, StatCard } from '../components/ui'

interface SimulationLabPageProps {
  backendOnline: boolean
  defaultOperatingPoint?: string
  onRetryHealth: () => void
  onSimulationSaved: () => void
  onInspectScan?: (scanId: number) => void
}

export function SimulationLabPage({
  backendOnline,
  defaultOperatingPoint = 'balanced_f1',
  onRetryHealth,
  onSimulationSaved,
  onInspectScan,
}: SimulationLabPageProps) {
  const [scenarios, setScenarios] = useState<SimulationScenario[]>([])
  const [scenarioKey, setScenarioKey] = useState('mixed_workload')
  const [numBlocks, setNumBlocks] = useState(80)
  const [anomalyRatio, setAnomalyRatio] = useState(0.3)
  const [seed, setSeed] = useState(42)
  const [operatingPoint, setOperatingPoint] = useState(defaultOperatingPoint)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<SimulationRunResponse | null>(null)
  const [tab, setTab] = useState<'overview' | 'table' | 'logs'>('overview')

  useEffect(() => {
    setOperatingPoint(defaultOperatingPoint)
  }, [defaultOperatingPoint])

  useEffect(() => {
    api
      .getScenarios()
      .then((res) => setScenarios(res.scenarios))
      .catch(() => {})
  }, [])

  const activeScenario = scenarios.find((s) => s.key === scenarioKey)

  const handleRun = async () => {
    setError(null)
    setRunning(true)
    try {
      const res = await api.runSimulation({
        scenario_key: scenarioKey,
        num_blocks: numBlocks,
        anomaly_ratio: scenarioKey === 'normal_hdfs' ? 0 : anomalyRatio,
        seed,
        operating_point: operatingPoint,
        save_to_history: true,
      })
      setResult(res)
      onSimulationSaved()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Simulation failed.')
    } finally {
      setRunning(false)
    }
  }

  const histogramData = useMemo(() => {
    if (!result) return []
    const bins = Array.from({ length: 10 }, (_, i) => ({
      range: `${(i * 0.1).toFixed(1)}`,
      normal: 0,
      anomaly: 0,
    }))
    for (const p of result.predictions) {
      const idx = Math.max(0, Math.min(9, Math.floor(p.anomaly_score * 10)))
      if (p.expected_label === 'Anomaly') bins[idx].anomaly += 1
      else bins[idx].normal += 1
    }
    return bins
  }, [result])

  const cm = result?.evaluation_metrics?.confusion_matrix

  return (
    <div className="space-y-6">
      {!backendOnline && <BackendOfflineBanner onRetry={onRetryHealth} />}
      {/* Banner */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-violet-400/35 bg-violet-500/10 px-5 py-3.5">
        <div className="flex items-center gap-3 text-sm text-violet-100">
          <FlaskConical className="h-5 w-5 shrink-0 text-violet-300" />
          <div>
            <span className="font-semibold">SYNTHETIC DATA LAB</span> — Logs generated here are
            deterministic simulations scored by the <strong>real</strong> production ML engine.
            They are never mixed with HDFS_v1 benchmarks.
          </div>
        </div>
        <Badge tone="violet">SYNTHETIC ONLY</Badge>
      </div>

      {/* Controls */}
      <div className="glass-panel space-y-4 p-5">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-5">
          <div className="md:col-span-2">
            <label className="mb-1.5 block text-xs font-medium text-slate-400">Scenario</label>
            <select
              value={scenarioKey}
              onChange={(e) => {
                const k = e.target.value
                setScenarioKey(k)
                const sc = scenarios.find((s) => s.key === k)
                if (sc) {
                  setNumBlocks(sc.default_blocks)
                  setAnomalyRatio(sc.default_anomaly_ratio)
                }
              }}
              className="input-glass w-full"
            >
              {scenarios.map((s) => (
                <option key={s.key} value={s.key}>
                  {s.title}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-400">Blocks</label>
            <input
              type="number"
              min={10}
              max={250}
              value={numBlocks}
              onChange={(e) => setNumBlocks(Math.max(10, Math.min(250, Number(e.target.value) || 60)))}
              className="input-glass w-full"
            />
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-400">
              Anomaly Ratio ({Math.round(anomalyRatio * 100)}%)
            </label>
            <input
              type="number"
              min={0}
              max={1}
              step={0.05}
              disabled={scenarioKey === 'normal_hdfs'}
              value={scenarioKey === 'normal_hdfs' ? 0 : anomalyRatio}
              onChange={(e) => setAnomalyRatio(Math.max(0, Math.min(1, Number(e.target.value) || 0)))}
              className="input-glass w-full disabled:opacity-50"
            />
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-400">Random Seed</label>
            <input
              type="number"
              min={0}
              max={999999}
              value={seed}
              onChange={(e) => setSeed(Math.max(0, Number(e.target.value) || 0))}
              className="input-glass w-full"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-4 border-t border-slate-400/10 pt-3">
          <p className="text-xs text-slate-400">{activeScenario?.description}</p>
          <div className="flex items-center gap-3">
            <select
              value={operatingPoint}
              onChange={(e) => setOperatingPoint(e.target.value)}
              className="input-glass py-1.5 text-xs"
            >
              <option value="balanced_f1">balanced_f1</option>
              <option value="high_recall">high_recall</option>
              <option value="high_precision">high_precision</option>
            </select>
            <button
              onClick={handleRun}
              disabled={running || !backendOnline}
              className="btn-primary py-2"
            >
              {running ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Running...
                </>
              ) : (
                <>
                  <Play className="h-4 w-4" />
                  Run Simulation
                </>
              )}
            </button>
          </div>
        </div>
      </div>

      {error && (
        <div className="flex items-center gap-2 rounded-xl border border-rose-500/35 bg-rose-950/35 p-3.5 text-sm text-rose-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {result && (
        <>
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <StatCard
              label="Precision (Synth)"
              value={
                result.evaluation_metrics.has_both_classes
                  ? `${(result.evaluation_metrics.precision * 100).toFixed(1)}%`
                  : 'N/A'
              }
              subtext="Simulated scenario"
              accent="blue"
            />
            <StatCard
              label="Recall (Synth)"
              value={
                result.evaluation_metrics.has_both_classes
                  ? `${(result.evaluation_metrics.recall * 100).toFixed(1)}%`
                  : 'N/A'
              }
              subtext="Simulated scenario"
              accent="emerald"
            />
            <StatCard
              label="F1 Score (Synth)"
              value={
                result.evaluation_metrics.has_both_classes
                  ? `${(result.evaluation_metrics.f1_score * 100).toFixed(1)}%`
                  : 'N/A'
              }
              subtext={`seed=${result.seed} · ${result.duration_sec.toFixed(2)}s`}
              accent="violet"
            />
            <StatCard
              label="False Positive Rate"
              value={`${(result.evaluation_metrics.fpr * 100).toFixed(2)}%`}
              subtext={cm ? `FP=${cm.fp} / FN=${cm.fn}` : ''}
              accent="rose"
            />
          </div>

          <div className="glass-panel overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-400/15 px-4">
              <div className="flex flex-wrap">
                {[
                  { k: 'overview', label: 'Confusion Matrix & Scores' },
                  { k: 'table', label: `Expected vs Predicted (${result.predictions.length})` },
                  { k: 'logs', label: `Generated Logs (${result.total_generated_lines} lines)` },
                ].map((t) => (
                  <button
                    key={t.k}
                    onClick={() => setTab(t.k as 'overview' | 'table' | 'logs')}
                    className={`border-b-2 px-4 py-3 text-xs font-semibold transition ${
                      tab === t.k
                        ? 'border-blue-500 text-blue-300'
                        : 'border-transparent text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>
              {result.scan_id !== null && (
                <div className="flex items-center gap-2 py-2">
                  {onInspectScan && (
                    <button
                      onClick={() => onInspectScan(result.scan_id!)}
                      className="btn-secondary px-2.5 py-1 text-[11px]"
                    >
                      <Eye className="h-3.5 w-3.5" />
                      Inspect Results
                    </button>
                  )}
                  <a
                    href={api.exportUrl(result.scan_id, 'csv')}
                    className="btn-secondary px-2.5 py-1 text-[11px]"
                  >
                    <Download className="h-3.5 w-3.5" />
                    CSV
                  </a>
                  <a
                    href={api.exportUrl(result.scan_id, 'json')}
                    className="btn-secondary px-2.5 py-1 text-[11px]"
                  >
                    <Download className="h-3.5 w-3.5" />
                    JSON
                  </a>
                </div>
              )}
            </div>

            {tab === 'overview' && cm && (
              <div className="grid grid-cols-1 gap-6 p-6 lg:grid-cols-2">
                <div>
                  <h4 className="mb-3 text-sm font-semibold text-white">
                    Confusion Matrix ({result.scenario_title})
                  </h4>
                  <div className="grid grid-cols-2 gap-3">
                    <div className="rounded-xl border border-emerald-400/30 bg-emerald-500/15 p-5 text-center">
                      <div className="text-[11px] font-semibold uppercase text-emerald-300">
                        True Negative
                      </div>
                      <div className="mt-1 text-3xl font-bold text-white">{cm.tn}</div>
                    </div>
                    <div className="rounded-xl border border-amber-400/25 bg-amber-500/10 p-5 text-center">
                      <div className="text-[11px] font-semibold uppercase text-amber-300">
                        False Positive
                      </div>
                      <div className="mt-1 text-3xl font-bold text-white">{cm.fp}</div>
                    </div>
                    <div className="rounded-xl border border-rose-400/25 bg-rose-500/10 p-5 text-center">
                      <div className="text-[11px] font-semibold uppercase text-rose-300">
                        False Negative
                      </div>
                      <div className="mt-1 text-3xl font-bold text-white">{cm.fn}</div>
                    </div>
                    <div className="rounded-xl border border-blue-400/30 bg-blue-500/15 p-5 text-center">
                      <div className="text-[11px] font-semibold uppercase text-blue-300">
                        True Positive
                      </div>
                      <div className="mt-1 text-3xl font-bold text-white">{cm.tp}</div>
                    </div>
                  </div>
                </div>

                <div>
                  <h4 className="mb-3 text-sm font-semibold text-white">
                    Uncalibrated Score Histogram
                  </h4>
                  <div className="h-56">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={histogramData}>
                        <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                        <XAxis dataKey="range" tick={{ fill: '#94A3B8', fontSize: 11 }} />
                        <YAxis tick={{ fill: '#94A3B8', fontSize: 11 }} />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: '#0A1020',
                            border: '1px solid rgba(148,163,184,0.25)',
                            borderRadius: '10px',
                          }}
                        />
                        <Bar dataKey="normal" stackId="a" fill="#34D399" name="Expected Normal" />
                        <Bar dataKey="anomaly" stackId="a" fill="#FB7185" name="Expected Anomaly" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </div>
            )}

            {tab === 'table' && (
              <div className="max-h-96 overflow-auto">
                <table className="w-full text-left text-xs">
                  <thead className="sticky top-0 bg-slate-950/90 text-[11px] uppercase text-slate-400">
                    <tr>
                      <th className="px-4 py-2.5">Block ID</th>
                      <th className="px-4 py-2.5">Expected</th>
                      <th className="px-4 py-2.5">Predicted</th>
                      <th className="px-4 py-2.5">Score</th>
                      <th className="px-4 py-2.5">Explanation</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-400/10">
                    {result.predictions.map((p) => (
                      <tr key={p.entity_id} className="hover:bg-slate-800/40">
                        <td className="px-4 py-2.5 font-mono text-slate-200">{p.entity_id}</td>
                        <td className="px-4 py-2.5 text-slate-300">{p.expected_label}</td>
                        <td className="px-4 py-2.5">
                          <Badge
                            tone={
                              p.predicted_label.toLowerCase() as 'normal' | 'suspicious' | 'anomaly'
                            }
                          >
                            {p.predicted_label}
                          </Badge>
                        </td>
                        <td className="px-4 py-2.5 font-mono text-slate-200">
                          {p.anomaly_score.toFixed(4)}
                        </td>
                        <td className="px-4 py-2.5 text-slate-400">{p.explanation}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {tab === 'logs' && (
              <pre className="max-h-96 overflow-auto bg-slate-950/90 p-4 font-mono text-[11px] leading-relaxed text-slate-300">
                {result.sample_generated_logs.join('\n')}
                {result.total_generated_lines > result.sample_generated_logs.length &&
                  `\n\n... (${result.total_generated_lines - result.sample_generated_logs.length} more synthetic lines)`}
              </pre>
            )}
          </div>
        </>
      )}
    </div>
  )
}
