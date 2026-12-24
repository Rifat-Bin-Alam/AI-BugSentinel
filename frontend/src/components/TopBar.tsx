import { CheckCircle2, Menu, ScanSearch, WifiOff } from 'lucide-react'
import type { HealthResponse } from '../api/types'

interface TopBarProps {
  title: string
  health: HealthResponse | null
  backendOnline: boolean
  onQuickScan: () => void
  onRetryHealth: () => void
  onOpenMobileMenu: () => void
}

export function TopBar({
  title,
  health,
  backendOnline,
  onQuickScan,
  onRetryHealth,
  onOpenMobileMenu,
}: TopBarProps) {
  return (
    <header className="sticky top-0 z-20 flex h-16 shrink-0 items-center justify-between border-b border-slate-400/15 bg-navy/75 px-4 backdrop-blur-xl sm:px-6">
      <div className="flex items-center gap-3">
        <button
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
          className="rounded-lg p-1.5 text-slate-300 hover:bg-slate-800 md:hidden"
        >
          <Menu className="h-5 w-5" />
        </button>
        <h1 className="text-base font-semibold tracking-tight text-slate-100">{title}</h1>
      </div>

      <div className="flex items-center gap-3">
        {backendOnline && health?.model_loaded ? (
          <div className="hidden items-center gap-2 rounded-full border border-emerald-400/30 bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-300 sm:flex">
            <CheckCircle2 className="h-3.5 w-3.5" />
            <span>{health.model_name}</span>
          </div>
        ) : (
          <button
            onClick={onRetryHealth}
            title="Retry backend connection"
            aria-label="Backend offline. Click to retry connection."
            className="flex items-center gap-2 rounded-full border border-rose-400/35 bg-rose-500/10 px-3 py-1 text-xs font-medium text-rose-300 transition hover:bg-rose-500/20"
          >
            <WifiOff className="h-3.5 w-3.5" />
            <span>Backend Offline</span>
          </button>
        )}

        <button onClick={onQuickScan} className="btn-primary py-1.5 text-xs sm:text-sm">
          <ScanSearch className="h-4 w-4" />
          <span>Scan Logs</span>
        </button>
      </div>
    </header>
  )
}
