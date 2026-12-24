import {
  Activity,
  BarChart3,
  ChevronLeft,
  ChevronRight,
  Clock,
  FlaskConical,
  Info,
  LayoutDashboard,
  ScanSearch,
  Settings,
  Table2,
  X,
} from 'lucide-react'
import type { PageKey } from '../api/types'

interface NavDef {
  key: PageKey
  label: string
  icon: typeof LayoutDashboard
}

export const NAV_ITEMS: NavDef[] = [
  { key: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { key: 'scanner', label: 'Log Scanner', icon: ScanSearch },
  { key: 'results', label: 'Detection Results', icon: Table2 },
  { key: 'simulation', label: 'Simulation Lab', icon: FlaskConical },
  { key: 'insights', label: 'Model Insights', icon: BarChart3 },
  { key: 'history', label: 'Scan History', icon: Clock },
  { key: 'settings', label: 'Settings', icon: Settings },
  { key: 'about', label: 'About', icon: Info },
]

interface SidebarProps {
  activePage: PageKey
  collapsed: boolean
  mobileOpen: boolean
  onSelect: (page: PageKey) => void
  onToggleCollapse: () => void
  onCloseMobile: () => void
}

export function Sidebar({
  activePage,
  collapsed,
  mobileOpen,
  onSelect,
  onToggleCollapse,
  onCloseMobile,
}: SidebarProps) {
  const handleSelect = (page: PageKey) => {
    onSelect(page)
    onCloseMobile()
  }

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/60 backdrop-blur-sm md:hidden"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}

      <aside
        aria-label="Primary navigation"
        className={`fixed inset-y-0 left-0 z-40 flex h-screen shrink-0 flex-col border-r border-slate-400/15 bg-navy/95 backdrop-blur-xl transition-all duration-200 md:sticky md:top-0 md:z-20 md:translate-x-0 md:bg-navy/85 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full'
        } ${collapsed ? 'md:w-[72px]' : 'w-[244px]'}`}
      >
        <div className="flex items-center justify-between gap-2 px-4 py-5">
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 to-violet-600 shadow-lg shadow-blue-900/40">
              <Activity className="h-5 w-5 text-white" strokeWidth={2.4} />
            </div>
            {(!collapsed || mobileOpen) && (
              <div className="min-w-0">
                <div className="truncate text-[15px] font-bold tracking-tight text-white">
                  BugSentinel AI
                </div>
                <div className="truncate text-[11px] text-slate-400">Anomaly Intelligence</div>
              </div>
            )}
          </div>
          <button
            onClick={onCloseMobile}
            aria-label="Close navigation menu"
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white md:hidden"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="mt-2 flex-1 space-y-1 overflow-y-auto px-2.5">
          {NAV_ITEMS.map(({ key, label, icon: Icon }) => {
            const active = activePage === key
            return (
              <button
                key={key}
                onClick={() => handleSelect(key)}
                title={label}
                aria-current={active ? 'page' : undefined}
                className={`group flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition focus:outline-none focus:ring-2 focus:ring-blue-400/60 ${
                  active
                    ? 'border border-blue-400/40 bg-gradient-to-r from-blue-600/25 to-violet-600/20 text-white shadow-sm'
                    : 'border border-transparent text-slate-400 hover:bg-slate-800/60 hover:text-slate-100'
                }`}
              >
                <Icon
                  className={`h-[18px] w-[18px] shrink-0 transition ${
                    active ? 'text-blue-400' : 'text-slate-400 group-hover:text-slate-200'
                  }`}
                />
                {(!collapsed || mobileOpen) && <span className="truncate">{label}</span>}
              </button>
            )
          })}
        </nav>

        <div className="hidden border-t border-slate-400/10 p-2.5 md:block">
          <button
            onClick={onToggleCollapse}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            className="flex w-full items-center justify-center gap-2 rounded-xl px-3 py-2 text-xs font-medium text-slate-400 transition hover:bg-slate-800/60 hover:text-slate-200"
          >
            {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
            {!collapsed && <span>Collapse sidebar</span>}
          </button>
        </div>
      </aside>
    </>
  )
}
