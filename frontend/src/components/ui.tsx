import type { ReactNode } from 'react'

interface StatCardProps {
  label: string
  value: string
  subtext?: string
  accent?: 'blue' | 'violet' | 'emerald' | 'amber' | 'rose'
  icon?: ReactNode
}

const DOT_STYLES: Record<string, string> = {
  blue: 'bg-blue-400',
  violet: 'bg-violet-400',
  emerald: 'bg-emerald-400',
  amber: 'bg-amber-400',
  rose: 'bg-rose-400',
}

export function StatCard({ label, value, subtext, accent = 'blue', icon }: StatCardProps) {
  return (
    <div className="glass-panel flex flex-col gap-1.5 p-4 transition hover:border-slate-300/25">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className={`h-2 w-2 rounded-full ${DOT_STYLES[accent]}`} />
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            {label}
          </span>
        </div>
        {icon && <span className="text-slate-500">{icon}</span>}
      </div>
      <div className="text-2xl font-bold tracking-tight text-white">{value}</div>
      {subtext && <div className="text-xs text-slate-400">{subtext}</div>}
    </div>
  )
}

export function Badge({
  children,
  tone = 'blue',
}: {
  children: ReactNode
  tone?: 'normal' | 'suspicious' | 'anomaly' | 'critical' | 'high' | 'medium' | 'low' | 'violet' | 'blue'
}) {
  const styles: Record<string, string> = {
    normal: 'border-emerald-400/30 bg-emerald-500/10 text-emerald-300',
    suspicious: 'border-amber-400/35 bg-amber-500/10 text-amber-300',
    anomaly: 'border-rose-400/35 bg-rose-500/15 text-rose-300',
    critical: 'border-rose-500/45 bg-rose-500/20 text-rose-200',
    high: 'border-orange-400/35 bg-orange-500/15 text-orange-300',
    medium: 'border-amber-400/35 bg-amber-500/10 text-amber-300',
    low: 'border-sky-400/30 bg-sky-500/10 text-sky-300',
    violet: 'border-violet-400/35 bg-violet-500/15 text-violet-300',
    blue: 'border-blue-400/35 bg-blue-500/15 text-blue-300',
  }
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
        styles[tone] || styles.blue
      }`}
    >
      {children}
    </span>
  )
}

export function BackendOfflineBanner({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="glass-panel mb-5 flex flex-wrap items-center justify-between gap-3 border-rose-500/35 bg-rose-950/35 px-5 py-3.5">
      <div className="text-sm text-rose-200">
        <span className="font-semibold">FastAPI backend is offline.</span> Start it with{' '}
        <code className="rounded bg-black/40 px-1.5 py-0.5 font-mono text-xs text-rose-100">
          scripts\start_backend.ps1
        </code>{' '}
        and retry.
      </div>
      <button onClick={onRetry} className="btn-secondary py-1.5 text-xs">
        Retry Connection
      </button>
    </div>
  )
}
