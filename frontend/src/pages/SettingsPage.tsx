import { useEffect, useState } from 'react'
import {
  AlertCircle,
  CheckCircle2,
  Database,
  KeyRound,
  RotateCcw,
  Save,
  ShieldCheck,
  Sliders,
  Trash2,
} from 'lucide-react'
import { api, ApiError } from '../api/client'
import type { AppSettings } from '../api/types'
import { BackendOfflineBanner, Badge } from '../components/ui'

interface SettingsPageProps {
  backendOnline: boolean
  onRetryHealth: () => void
  onSettingsUpdated: (settings: AppSettings) => void
  onHistoryChanged: () => void
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KiB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MiB`
}

export function SettingsPage({
  backendOnline,
  onRetryHealth,
  onSettingsUpdated,
  onHistoryChanged,
}: SettingsPageProps) {
  const [settings, setSettings] = useState<AppSettings | null>(null)
  const [offline, setOffline] = useState(false)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [apiKeyInput, setApiKeyInput] = useState('')
  const [statusMessage, setStatusMessage] = useState<{ kind: 'ok' | 'err'; text: string } | null>(
    null,
  )
  const [confirmClear, setConfirmClear] = useState(false)

  const load = () => {
    setLoading(true)
    setStatusMessage(null)
    api
      .getSettings()
      .then((res) => {
        setSettings(res)
        setOffline(false)
        onSettingsUpdated(res)
      })
      .catch((err) => {
        if (err instanceof ApiError && err.isOffline) setOffline(true)
        else setStatusMessage({ kind: 'err', text: 'Failed to load settings from backend.' })
      })
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load()
  }, [])

  useEffect(() => {
    if (!confirmClear) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setConfirmClear(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [confirmClear])

  const handleSave = async () => {
    if (!settings) return
    setSaving(true)
    setStatusMessage(null)
    try {
      const updated = await api.updateSettings({
        default_operating_point: settings.default_operating_point,
        default_page_size: settings.default_page_size,
        default_max_lines: settings.default_max_lines,
        auto_save_history: settings.auto_save_history,
        show_synthetic_in_history: settings.show_synthetic_in_history,
        reduced_motion: settings.reduced_motion,
        external_ai_enabled: settings.external_ai_enabled,
        external_ai_provider: settings.external_ai_provider,
        external_ai_endpoint: settings.external_ai_endpoint,
        external_ai_model: settings.external_ai_model,
        external_ai_api_key: apiKeyInput.trim() || undefined,
      })
      setSettings(updated)
      setApiKeyInput('')
      onSettingsUpdated(updated)
      setStatusMessage({ kind: 'ok', text: 'Settings saved locally to SQLite.' })
    } catch (err) {
      setStatusMessage({
        kind: 'err',
        text: err instanceof ApiError ? err.message : 'Failed to save settings.',
      })
    } finally {
      setSaving(false)
    }
  }

  const handleClearApiKey = async () => {
    setSaving(true)
    setStatusMessage(null)
    try {
      const updated = await api.updateSettings({ clear_api_key: true })
      setSettings(updated)
      setApiKeyInput('')
      onSettingsUpdated(updated)
      setStatusMessage({ kind: 'ok', text: 'Saved API key removed from local storage.' })
    } catch (err) {
      setStatusMessage({
        kind: 'err',
        text: err instanceof ApiError ? err.message : 'Failed to clear API key.',
      })
    } finally {
      setSaving(false)
    }
  }

  const handleReset = async () => {
    setSaving(true)
    setStatusMessage(null)
    try {
      const reset = await api.resetSettings()
      setSettings(reset)
      setApiKeyInput('')
      onSettingsUpdated(reset)
      setStatusMessage({ kind: 'ok', text: 'All settings restored to safe local defaults.' })
    } catch (err) {
      setStatusMessage({
        kind: 'err',
        text: err instanceof ApiError ? err.message : 'Failed to reset settings.',
      })
    } finally {
      setSaving(false)
    }
  }

  const handleClearHistory = async () => {
    await api.clearHistory()
    setConfirmClear(false)
    onHistoryChanged()
    load()
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      {(offline || !backendOnline) && (
        <BackendOfflineBanner
          onRetry={() => {
            onRetryHealth()
            load()
          }}
        />
      )}

      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold tracking-tight text-white">Settings</h2>
          <p className="mt-1 text-sm text-slate-400">
            Configure scanner defaults, interface preferences, local SQLite storage, and optional
            external AI explanation settings.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            onClick={handleReset}
            disabled={saving || !settings}
            className="btn-secondary py-2 text-xs"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset Defaults
          </button>
          <button
            onClick={handleSave}
            disabled={saving || !settings}
            className="btn-primary py-2 text-xs"
          >
            <Save className="h-3.5 w-3.5" />
            {saving ? 'Saving...' : 'Save Settings'}
          </button>
        </div>
      </div>

      {statusMessage && (
        <div
          className={`flex items-center gap-2.5 rounded-xl border px-4 py-3 text-sm ${
            statusMessage.kind === 'ok'
              ? 'border-emerald-400/30 bg-emerald-500/10 text-emerald-200'
              : 'border-rose-500/35 bg-rose-950/35 text-rose-200'
          }`}
        >
          {statusMessage.kind === 'ok' ? (
            <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
          ) : (
            <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
          )}
          <span>{statusMessage.text}</span>
        </div>
      )}

      {loading && !settings ? (
        <div className="glass-panel p-8 text-center text-sm text-slate-400">
          Loading local configuration...
        </div>
      ) : (
        settings && (
          <>
            {/* Analysis & Interface Defaults */}
            <section className="glass-panel space-y-5 p-6">
              <div className="flex items-center gap-2 text-sm font-semibold text-white">
                <Sliders className="h-4 w-4 text-blue-400" />
                <span>Analysis &amp; Interface Defaults</span>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                <div>
                  <label
                    htmlFor="default-op-point"
                    className="mb-1.5 block text-xs font-medium text-slate-400"
                  >
                    Default Operating Point
                  </label>
                  <select
                    id="default-op-point"
                    value={settings.default_operating_point}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        default_operating_point: e.target.value as AppSettings['default_operating_point'],
                      })
                    }
                    className="input-glass w-full"
                  >
                    <option value="balanced_f1">balanced_f1 (recommended)</option>
                    <option value="high_recall">high_recall</option>
                    <option value="high_precision">high_precision</option>
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="default-page-size"
                    className="mb-1.5 block text-xs font-medium text-slate-400"
                  >
                    Results Page Size
                  </label>
                  <select
                    id="default-page-size"
                    value={settings.default_page_size}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        default_page_size: Number(e.target.value) as 25 | 50 | 100,
                      })
                    }
                    className="input-glass w-full"
                  >
                    <option value={25}>25 rows / page</option>
                    <option value={50}>50 rows / page</option>
                    <option value={100}>100 rows / page</option>
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="default-max-lines"
                    className="mb-1.5 block text-xs font-medium text-slate-400"
                  >
                    Default Max Lines (0 = all)
                  </label>
                  <input
                    id="default-max-lines"
                    type="number"
                    min={0}
                    max={5000000}
                    step={5000}
                    value={settings.default_max_lines}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        default_max_lines: Math.max(0, Number(e.target.value) || 0),
                      })
                    }
                    className="input-glass w-full"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 border-t border-slate-400/10 pt-4 sm:grid-cols-3">
                <label className="flex cursor-pointer items-center gap-2.5 text-xs text-slate-200">
                  <input
                    type="checkbox"
                    checked={settings.auto_save_history}
                    onChange={(e) =>
                      setSettings({ ...settings, auto_save_history: e.target.checked })
                    }
                    className="h-4 w-4 rounded border-slate-600 bg-slate-900 text-blue-500"
                  />
                  <span>Auto-save scans to history</span>
                </label>

                <label className="flex cursor-pointer items-center gap-2.5 text-xs text-slate-200">
                  <input
                    type="checkbox"
                    checked={settings.show_synthetic_in_history}
                    onChange={(e) =>
                      setSettings({ ...settings, show_synthetic_in_history: e.target.checked })
                    }
                    className="h-4 w-4 rounded border-slate-600 bg-slate-900 text-blue-500"
                  />
                  <span>Show synthetic runs in history</span>
                </label>

                <label className="flex cursor-pointer items-center gap-2.5 text-xs text-slate-200">
                  <input
                    type="checkbox"
                    checked={settings.reduced_motion}
                    onChange={(e) =>
                      setSettings({ ...settings, reduced_motion: e.target.checked })
                    }
                    className="h-4 w-4 rounded border-slate-600 bg-slate-900 text-blue-500"
                  />
                  <span>Reduce UI motion transitions</span>
                </label>
              </div>
            </section>

            {/* Local Storage & Privacy */}
            <section className="glass-panel space-y-4 p-6">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-sm font-semibold text-white">
                  <Database className="h-4 w-4 text-emerald-400" />
                  <span>Local Data &amp; Privacy</span>
                </div>
                <Badge tone="normal">100% Local Processing</Badge>
              </div>

              <p className="text-xs leading-relaxed text-slate-400">
                Uploaded log files are parsed, scored by the local Python ML engine, and stored in
                your local SQLite database. BugSentinel AI never sends log contents to external
                services automatically.
              </p>

              <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-400/15 bg-slate-950/50 p-4">
                <div className="flex flex-wrap gap-6 text-xs">
                  <div>
                    <div className="text-slate-400">Database Size</div>
                    <div className="mt-0.5 font-mono text-sm font-bold text-white">
                      {formatBytes(settings.storage_size_bytes)}
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-400">Stored Scans</div>
                    <div className="mt-0.5 font-mono text-sm font-bold text-white">
                      {settings.total_stored_scans.toLocaleString()}
                    </div>
                  </div>
                  <div>
                    <div className="text-slate-400">Storage Mode</div>
                    <div className="mt-0.5 font-medium text-emerald-300">SQLite WAL (Local)</div>
                  </div>
                </div>

                <button
                  onClick={() => setConfirmClear(true)}
                  disabled={settings.total_stored_scans === 0}
                  className="btn-danger py-1.5 text-xs"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Clear Local History
                </button>
              </div>
            </section>

            {/* Optional External AI Explanations */}
            <section className="glass-panel space-y-4 p-6">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-sm font-semibold text-white">
                  <KeyRound className="h-4 w-4 text-violet-400" />
                  <span>Optional External AI Explanation Settings</span>
                </div>
                <Badge tone={settings.external_ai_enabled ? 'suspicious' : 'violet'}>
                  {settings.external_ai_enabled ? 'User-Enabled' : 'Disabled by Default'}
                </Badge>
              </div>

              <div className="flex items-start gap-2.5 rounded-xl border border-blue-400/20 bg-blue-500/5 p-3.5 text-xs leading-relaxed text-slate-300">
                <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-blue-400" />
                <span>
                  Core anomaly detection and ML feature-attribution explanations work{' '}
                  <strong>100% offline with zero API keys</strong>. These optional settings store
                  configuration locally for future LLM-assisted summaries and are never returned in
                  plaintext or committed to GitHub.
                </span>
              </div>

              <label className="flex cursor-pointer items-center gap-2.5 text-xs font-medium text-slate-200">
                <input
                  type="checkbox"
                  checked={settings.external_ai_enabled}
                  onChange={(e) =>
                    setSettings({ ...settings, external_ai_enabled: e.target.checked })
                  }
                  className="h-4 w-4 rounded border-slate-600 bg-slate-900 text-violet-500"
                />
                <span>I consent to enabling optional external AI configuration (off by default)</span>
              </label>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label
                    htmlFor="ai-provider"
                    className="mb-1.5 block text-xs font-medium text-slate-400"
                  >
                    Provider
                  </label>
                  <select
                    id="ai-provider"
                    value={settings.external_ai_provider}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        external_ai_provider: e.target.value as AppSettings['external_ai_provider'],
                      })
                    }
                    className="input-glass w-full"
                  >
                    <option value="none">None (Local ML Attribution Only)</option>
                    <option value="ollama_local">Ollama (Local Endpoint)</option>
                    <option value="openai_compatible">OpenAI-Compatible API</option>
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="ai-model"
                    className="mb-1.5 block text-xs font-medium text-slate-400"
                  >
                    Model Name
                  </label>
                  <input
                    id="ai-model"
                    type="text"
                    value={settings.external_ai_model}
                    placeholder="e.g., llama3.1 or gpt-4o-mini"
                    onChange={(e) =>
                      setSettings({ ...settings, external_ai_model: e.target.value })
                    }
                    className="input-glass w-full"
                  />
                </div>

                <div>
                  <label
                    htmlFor="ai-endpoint"
                    className="mb-1.5 block text-xs font-medium text-slate-400"
                  >
                    Endpoint URL
                  </label>
                  <input
                    id="ai-endpoint"
                    type="url"
                    value={settings.external_ai_endpoint}
                    placeholder="http://localhost:11434/v1"
                    onChange={(e) =>
                      setSettings({ ...settings, external_ai_endpoint: e.target.value })
                    }
                    className="input-glass w-full"
                  />
                </div>

                <div>
                  <label
                    htmlFor="ai-api-key"
                    className="mb-1.5 block text-xs font-medium text-slate-400"
                  >
                    API Key (Stored Masked Locally)
                  </label>
                  <div className="flex gap-2">
                    <input
                      id="ai-api-key"
                      type="password"
                      autoComplete="off"
                      value={apiKeyInput}
                      placeholder={
                        settings.has_api_key
                          ? `Saved (${settings.api_key_masked})`
                          : 'Leave blank for local-only mode'
                      }
                      onChange={(e) => setApiKeyInput(e.target.value)}
                      className="input-glass w-full"
                    />
                    {settings.has_api_key && (
                      <button
                        type="button"
                        onClick={handleClearApiKey}
                        disabled={saving}
                        className="btn-secondary shrink-0 px-3 py-1.5 text-xs"
                      >
                        Clear
                      </button>
                    )}
                  </div>
                </div>
              </div>
            </section>
          </>
        )
      )}

      {/* Confirmation Modal */}
      {confirmClear && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Clear local scan history confirmation"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-sm"
        >
          <div className="glass-panel w-full max-w-md space-y-4 p-6">
            <h3 className="text-base font-bold text-white">Clear all scan history?</h3>
            <p className="text-sm text-slate-300">
              This permanently removes all stored scan records from the local SQLite database. Your
              trained ML models and settings are untouched.
            </p>
            <div className="flex justify-end gap-2.5">
              <button onClick={() => setConfirmClear(false)} className="btn-secondary">
                Cancel
              </button>
              <button onClick={handleClearHistory} className="btn-danger">
                Delete Everything
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
