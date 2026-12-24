import { useEffect } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { AlertTriangle, CheckCircle2, ClipboardList, Layers, Terminal, X } from 'lucide-react'
import type { DetectionDetailResponse } from '../api/types'
import { Badge } from './ui'

interface DetailDrawerProps {
  detail: DetectionDetailResponse | null
  loading: boolean
  onClose: () => void
}

export function DetailDrawer({ detail, loading, onClose }: DetailDrawerProps) {
  const open = loading || detail !== null

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  const rec = detail?.record
  const exp = detail?.explanation_detail
  const thr = detail?.operating_point?.anomaly_threshold
  const tone =
    rec?.predicted_label === 'Anomaly'
      ? 'anomaly'
      : rec?.predicted_label === 'Suspicious'
        ? 'suspicious'
        : 'normal'

  return (
    <AnimatePresence>
      {open && (
        <>
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            className="fixed inset-0 z-40 bg-black/60 backdrop-blur-sm"
          />
          <motion.aside
            role="dialog"
            aria-modal="true"
            aria-label="Detection detail inspector"
            initial={{ x: '100%' }}
            animate={{ x: 0 }}
            exit={{ x: '100%' }}
            transition={{ type: 'spring', damping: 28, stiffness: 280 }}
            className="fixed right-0 top-0 z-50 flex h-screen w-full max-w-xl flex-col border-l border-slate-400/20 bg-[#0A1020]/95 shadow-2xl backdrop-blur-2xl"
          >
            <div className="flex items-center justify-between border-b border-slate-400/15 px-6 py-4">
              <div className="min-w-0">
                <div className="flex items-center gap-2.5">
                  <h2 className="truncate font-mono text-sm font-bold text-white">
                    {rec?.entity_id || 'Loading detection...'}
                  </h2>
                  {rec && <Badge tone={tone}>{rec.predicted_label}</Badge>}
                  {detail?.is_synthetic && <Badge tone="violet">SYNTHETIC</Badge>}
                </div>
                {detail && (
                  <p className="mt-0.5 text-xs text-slate-400">
                    Source: {detail.source_name} · {rec?.event_count ?? 0} events
                  </p>
                )}
              </div>
              <button
                onClick={onClose}
                aria-label="Close detection details panel"
                className="rounded-lg p-1.5 text-slate-400 transition hover:bg-slate-800 hover:text-white"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
              {loading || !rec || !exp ? (
                <div className="space-y-3 py-10 text-center text-sm text-slate-400">
                  Loading detection evidence...
                </div>
              ) : (
                <>
                  {/* Score bar */}
                  <div className="glass-subtle p-4">
                    <div className="mb-2 flex items-center justify-between text-xs">
                      <span className="font-medium text-slate-300">
                        Uncalibrated Model Score
                      </span>
                      <span className="font-mono font-bold text-white">
                        {rec.anomaly_score.toFixed(4)}
                        {thr !== undefined && (
                          <span className="font-normal text-slate-400"> / thr {thr.toFixed(4)}</span>
                        )}
                      </span>
                    </div>
                    <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-800">
                      <div
                        className={`h-full rounded-full transition-all ${
                          rec.predicted_label === 'Anomaly'
                            ? 'bg-gradient-to-r from-rose-500 to-violet-500'
                            : rec.predicted_label === 'Suspicious'
                              ? 'bg-amber-400'
                              : 'bg-emerald-400'
                        }`}
                        style={{
                          width: `${Math.max(4, Math.min(100, Math.round(rec.anomaly_score * 100)))}%`,
                        }}
                      />
                    </div>
                    <div className="mt-2.5 flex flex-wrap gap-3 text-xs text-slate-400">
                      <span>
                        Severity:{' '}
                        <strong className="text-slate-200">{rec.severity_estimate}</strong>
                      </span>
                      <span>
                        Tier:{' '}
                        <strong className="text-slate-200">{rec.confidence_indicator}</strong>
                      </span>
                      {rec.expected_label && (
                        <span>
                          Expected (Synthetic):{' '}
                          <strong className="text-violet-300">{rec.expected_label}</strong>
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Summary */}
                  <div>
                    <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
                      Summary
                    </h3>
                    <p className="text-sm leading-relaxed text-slate-200">{exp.summary}</p>
                  </div>

                  {/* Contributing Features */}
                  <div>
                    <div className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                      <Layers className="h-3.5 w-3.5 text-blue-400" />
                      <span>Contributing Features (ML Attribution)</span>
                    </div>
                    {exp.contributing_features.length > 0 ? (
                      <div className="space-y-2">
                        {exp.contributing_features.map((f, idx) => (
                          <div key={idx} className="glass-subtle flex items-center justify-between gap-3 px-3.5 py-2.5">
                            <div className="min-w-0">
                              <div className="truncate text-xs font-semibold text-slate-100">
                                {f.label}
                              </div>
                              <div className="text-[11px] text-slate-400">{f.detail}</div>
                            </div>
                            <span className="shrink-0 font-mono text-xs font-semibold text-blue-300">
                              {f.impact}
                            </span>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="text-xs text-slate-400">
                        No anomalous feature deviations reported.
                      </p>
                    )}
                  </div>

                  {/* Root-Cause Hypotheses */}
                  <div>
                    <div className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                      <AlertTriangle className="h-3.5 w-3.5 text-amber-400" />
                      <span>Root-Cause Hypotheses (Not Confirmed)</span>
                    </div>
                    {exp.root_cause_hypotheses.length > 0 ? (
                      <div className="space-y-2">
                        {exp.root_cause_hypotheses.map((h, idx) => (
                          <div
                            key={idx}
                            className="rounded-xl border border-amber-400/20 bg-amber-500/5 p-3.5"
                          >
                            <div className="text-xs font-semibold text-amber-200">{h.category}</div>
                            <p className="mt-1 text-xs leading-relaxed text-slate-300">
                              {h.rationale}
                            </p>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <div className="flex items-center gap-2 text-xs text-emerald-300">
                        <CheckCircle2 className="h-4 w-4" />
                        <span>Aligns with baseline; no fault hypothesis generated.</span>
                      </div>
                    )}
                  </div>

                  {/* Investigation Steps */}
                  <div>
                    <div className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                      <ClipboardList className="h-3.5 w-3.5 text-violet-400" />
                      <span>Suggested Investigation Steps</span>
                    </div>
                    <ul className="space-y-1.5 text-xs text-slate-300">
                      {exp.investigation_steps.map((step, idx) => (
                        <li key={idx} className="flex gap-2">
                          <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-violet-400" />
                          <span>{step}</span>
                        </li>
                      ))}
                    </ul>
                  </div>

                  {/* Observed Logs */}
                  <div>
                    <div className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                      <Terminal className="h-3.5 w-3.5 text-slate-400" />
                      <span>Observed Sample Log Events</span>
                    </div>
                    <pre className="max-h-52 overflow-auto rounded-xl border border-slate-400/15 bg-slate-950/90 p-3 font-mono text-[11px] leading-relaxed text-slate-300">
                      {exp.unusual_events.join('\n') || '(No sample log lines captured)'}
                    </pre>
                  </div>

                  <p className="border-t border-slate-400/10 pt-3 text-[11px] text-slate-500">
                    {exp.disclaimer}
                  </p>
                </>
              )}
            </div>
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  )
}
