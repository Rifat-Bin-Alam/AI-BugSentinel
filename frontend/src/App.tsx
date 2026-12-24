import { useEffect, useState } from 'react'
import { motion } from 'framer-motion'
import { api } from './api/client'
import type { AppSettings, HealthResponse, PageKey } from './api/types'
import { NAV_ITEMS, Sidebar } from './components/Sidebar'
import { TopBar } from './components/TopBar'
import { AboutPage } from './pages/AboutPage'
import { DashboardPage } from './pages/DashboardPage'
import { DetectionResultsPage } from './pages/DetectionResultsPage'
import { LogScannerPage } from './pages/LogScannerPage'
import { ModelInsightsPage } from './pages/ModelInsightsPage'
import { ScanHistoryPage } from './pages/ScanHistoryPage'
import { SettingsPage } from './pages/SettingsPage'
import { SimulationLabPage } from './pages/SimulationLabPage'

export function App() {
  const [activePage, setActivePage] = useState<PageKey>('dashboard')
  const [collapsed, setCollapsed] = useState(false)
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [backendOnline, setBackendOnline] = useState(false)
  const [settings, setSettings] = useState<AppSettings | null>(null)
  const [selectedScanId, setSelectedScanId] = useState<number | null>(null)
  const [selectedEntityId, setSelectedEntityId] = useState<string | null>(null)
  const [refreshNonce, setRefreshNonce] = useState(0)

  const checkHealth = async () => {
    try {
      const h = await api.getHealth()
      setHealth(h)
      setBackendOnline(true)
      if (!settings) {
        api
          .getSettings()
          .then(setSettings)
          .catch(() => {})
      }
    } catch {
      setHealth(null)
      setBackendOnline(false)
    }
  }

  useEffect(() => {
    checkHealth()
    const timer = window.setInterval(checkHealth, 15000)
    return () => window.clearInterval(timer)
  }, [])

  const openScan = (scanId: number, entityId?: string) => {
    setSelectedScanId(scanId)
    setSelectedEntityId(entityId ?? null)
    setActivePage('results')
  }

  const pageTitle = NAV_ITEMS.find((n) => n.key === activePage)?.label ?? 'Dashboard'
  const reducedMotion = Boolean(settings?.reduced_motion)

  return (
    <div className="flex min-h-screen w-full text-slate-100">
      <Sidebar
        activePage={activePage}
        collapsed={collapsed}
        mobileOpen={mobileMenuOpen}
        onSelect={setActivePage}
        onToggleCollapse={() => setCollapsed((c) => !c)}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar
          title={pageTitle}
          health={health}
          backendOnline={backendOnline}
          onQuickScan={() => setActivePage('scanner')}
          onRetryHealth={checkHealth}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
        />

        <main className="flex-1 p-4 sm:p-7">
          <motion.div
            key={activePage}
            initial={reducedMotion ? false : { opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: reducedMotion ? 0 : 0.18, ease: 'easeOut' }}
            className="mx-auto max-w-[1440px]"
          >
            {activePage === 'dashboard' && (
              <DashboardPage
                onNavigate={setActivePage}
                onOpenScan={openScan}
                onHealthUpdate={(ok) => setBackendOnline(ok)}
                refreshNonce={refreshNonce}
              />
            )}
            {activePage === 'scanner' && (
              <LogScannerPage
                backendOnline={backendOnline}
                settings={settings}
                onScanComplete={(scanId) => {
                  setRefreshNonce((n) => n + 1)
                  openScan(scanId)
                }}
                onRetryHealth={checkHealth}
              />
            )}
            {activePage === 'results' && (
              <DetectionResultsPage
                initialScanId={selectedScanId}
                initialEntityId={selectedEntityId}
                defaultPageSize={settings?.default_page_size ?? 50}
                onClearInitialEntity={() => setSelectedEntityId(null)}
                onRetryHealth={checkHealth}
              />
            )}
            {activePage === 'simulation' && (
              <SimulationLabPage
                backendOnline={backendOnline}
                defaultOperatingPoint={settings?.default_operating_point ?? 'balanced_f1'}
                onRetryHealth={checkHealth}
                onSimulationSaved={() => setRefreshNonce((n) => n + 1)}
                onInspectScan={(scanId) => openScan(scanId)}
              />
            )}
            {activePage === 'insights' && <ModelInsightsPage />}
            {activePage === 'history' && (
              <ScanHistoryPage
                defaultIncludeSynthetic={settings?.show_synthetic_in_history ?? true}
                onOpenScan={(id) => openScan(id)}
                onHistoryChanged={() => setRefreshNonce((n) => n + 1)}
                onRetryHealth={checkHealth}
              />
            )}
            {activePage === 'settings' && (
              <SettingsPage
                backendOnline={backendOnline}
                onRetryHealth={checkHealth}
                onSettingsUpdated={setSettings}
                onHistoryChanged={() => setRefreshNonce((n) => n + 1)}
              />
            )}
            {activePage === 'about' && <AboutPage />}
          </motion.div>
        </main>
      </div>
    </div>
  )
}

export default App
