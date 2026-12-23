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
  Table2,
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
  { key: 'about', label: 'About', icon: Info },
]

interface SidebarProps {
  activePage: PageKey
  collapsed: boolean
  onSelect: (page: PageKey) => void
  onToggleCollapse: () => void
}

export function Sidebar({ activePage, collapsed, onSelect, onToggleCollapse }: SidebarProps) {
  return (
    <aside
      className={`sticky top-0 flex h-screen shrink-0 flex-col border-r border-slate-400/15 bg-navy/85 backdrop-blur-xl transition-all duration-200 ${
        collapsed ? 'w-[72px]' : 'w-[244px]'
      }`}
    >
      <div className="flex items-center gap-3 px-4 py-5">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 to-violet-600 shadow-lg shadow-blue-900/40">
          <Activity className="h-5 w-5 text-white" strokeWidth={2.4} />
        </div>
        {!collapsed && (
          <div className="min-w-0">
            <div className="truncate text-[15px] font-bold tracking-tight text-white">
              BugSentinel AI
            </div>
            <div className="truncate text-[11px] text-slate-400">Anomaly Intelligence</div>
          </div>
        )}
      </div>

      <nav className="mt-2 flex-1 space-y-1 px-2.5">
        {NAV_ITEMS.map(({ key, label, icon: Icon }) => {
          const active = activePage === key
          return (
            <button
              key={key}
              onClick={() => onSelect(key)}
              title={label}
              className={`group flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition ${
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
              {!collapsed && <span className="truncate">{label}</span>}
            </button>
          )
        })}
      </nav>

      <div className="border-t border-slate-400/10 p-2.5">
        <button
          onClick={onToggleCollapse}
          className="flex w-full items-center justify-center gap-2 rounded-xl px-3 py-2 text-xs font-medium text-slate-400 transition hover:bg-slate-800/60 hover:text-slate-200"
        >
          {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          {!collapsed && <span>Collapse sidebar</span>}
        </button>
      </div>
    </aside>
  )
}
