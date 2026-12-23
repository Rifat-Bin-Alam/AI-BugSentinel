import { useEffect, useState } from 'react'
import { motion } from 'framer-motion'
import { api } from './api/client'
import type { HealthResponse, PageKey } from './api/types'
import { NAV_ITEMS, Sidebar } from './components/Sidebar'
import { TopBar } from './components/TopBar'
import { AboutPage } from './pages/AboutPage'
import { DashboardPage } from './pages/DashboardPage'
import { DetectionResultsPage } from './pages/DetectionResultsPage'
import { LogScannerPage } from './pages/LogScannerPage'
import { ModelInsightsPage } from './pages/ModelInsightsPage'
import { ScanHistoryPage } from './pages/ScanHistoryPage'
import { SimulationLabPage } from './pages/SimulationLabPage'

export function App() {
  const [activePage, setActivePage] = useState<PageKey>('dashboard')
  const [collapsed, setCollapsed] = useState(false)
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [backendOnline, setBackendOnline] = useState(false)
  const [selectedScanId, setSelectedScanId] = useState<number | null>(null)
  const [selectedEntityId, setSelectedEntityId] = useState<string | null>(null)
  const [refreshNonce, setRefreshNonce] = useState(0)

  const checkHealth = async () => {
    try {
      const h = await api.getHealth()
      setHealth(h)
      setBackendOnline(true)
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

  return (
    <div className="flex min-h-screen w-full text-slate-100">
      <Sidebar
        activePage={activePage}
        collapsed={collapsed}
        onSelect={setActivePage}
        onToggleCollapse={() => setCollapsed((c) => !c)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar
          title={pageTitle}
          health={health}
          backendOnline={backendOnline}
          onQuickScan={() => setActivePage('scanner')}
        />

        <main className="flex-1 p-5 sm:p-7">
          <motion.div
            key={activePage}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.18, ease: 'easeOut' }}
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
                onClearInitialEntity={() => setSelectedEntityId(null)}
              />
            )}
            {activePage === 'simulation' && (
              <SimulationLabPage
                backendOnline={backendOnline}
                onSimulationSaved={() => setRefreshNonce((n) => n + 1)}
              />
            )}
            {activePage === 'insights' && <ModelInsightsPage />}
            {activePage === 'history' && (
              <ScanHistoryPage
                onOpenScan={(id) => openScan(id)}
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
