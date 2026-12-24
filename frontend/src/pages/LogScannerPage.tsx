import { useEffect, useRef, useState } from 'react'
import {
  AlertCircle,
  Ban,
  CheckCircle2,
  FileText,
  Loader2,
  Sparkles,
  UploadCloud,
  X,
} from 'lucide-react'
import { api, ApiError } from '../api/client'
import type { AppSettings, ScanJob } from '../api/types'
import { BackendOfflineBanner } from '../components/ui'

const MAX_UPLOAD_BYTES = 50 * 1024 * 1024

interface LogScannerPageProps {
  backendOnline: boolean
  settings?: AppSettings | null
  onScanComplete: (scanId: number) => void
  onRetryHealth: () => void
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KiB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MiB`
}

export function LogScannerPage({
  backendOnline,
  settings,
  onScanComplete,
  onRetryHealth,
}: LogScannerPageProps) {
  const inputRef = useRef<HTMLInputElement | null>(null)
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [dragActive, setDragActive] = useState(false)
  const [operatingPoint, setOperatingPoint] = useState(
    settings?.default_operating_point ?? 'balanced_f1',
  )
  const [maxLines, setMaxLines] = useState(settings?.default_max_lines ?? 0)
  const [saveHistory, setSaveHistory] = useState(settings?.auto_save_history ?? true)
  const [job, setJob] = useState<ScanJob | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [cancelling, setCancelling] = useState(false)

  useEffect(() => {
    if (!settings) return
    setOperatingPoint(settings.default_operating_point)
    setMaxLines(settings.default_max_lines)
    setSaveHistory(settings.auto_save_history)
  }, [settings?.default_operating_point, settings?.default_max_lines, settings?.auto_save_history])

  useEffect(() => {
    if (
      !job ||
      job.status === 'completed' ||
      job.status === 'failed' ||
      job.status === 'cancelled'
    ) {
      return
    }
    const timer = window.setInterval(async () => {
      try {
        const updated = await api.getJobStatus(job.job_id)
        setJob(updated)
        if (updated.status === 'failed') {
          setError(updated.error || 'Log scanning job failed.')
        }
        if (updated.status === 'cancelled' || updated.status === 'completed' || updated.status === 'failed') {
          setCancelling(false)
        }
      } catch (err) {
        setError(
          err instanceof Error ? err.message : 'Lost connection while polling scan progress.',
        )
        setCancelling(false)
        window.clearInterval(timer)
      }
    }, 350)
    return () => window.clearInterval(timer)
  }, [job?.job_id, job?.status])

  const handleFilePick = (file: File | null) => {
    setError(null)
    setJob(null)
    if (!file) return
    const dot = file.name.lastIndexOf('.')
    const ext = dot >= 0 ? file.name.toLowerCase().slice(dot) : ''
    if (ext !== '.log' && ext !== '.txt') {
      setError(`Unsupported file type "${ext || 'unknown'}". Upload a .log or .txt file.`)
      return
    }
    if (file.size === 0) {
      setError('Selected file is empty (0 bytes). Choose a log file with content.')
      return
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      setError(
        `File exceeds maximum allowed size (${formatBytes(file.size)} > 50.00 MiB). Split or sample the log first.`,
      )
      return
    }
    setSelectedFile(file)
  }

  const startUploadScan = async () => {
    if (!selectedFile) return
    setError(null)
    setSubmitting(true)
    setCancelling(false)
    try {
      const created = await api.uploadLog(selectedFile, operatingPoint, maxLines, saveHistory)
      setJob(created)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to submit log file to backend.')
    } finally {
      setSubmitting(false)
    }
  }

  const startSampleScan = async () => {
    setError(null)
    setSubmitting(true)
    setCancelling(false)
    try {
      const created = await api.scanSample(operatingPoint, maxLines, saveHistory)
      setJob(created)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to scan sample log.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleCancel = async () => {
    if (!job) return
    setCancelling(true)
    try {
      const updated = await api.cancelJob(job.job_id)
      setJob(updated)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to cancel scan job.')
      setCancelling(false)
    }
  }

  const running =
    submitting ||
    (job !== null &&
      (job.status === 'queued' || job.status === 'running' || job.status === 'cancelling'))

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      {!backendOnline && <BackendOfflineBanner onRetry={onRetryHealth} />}

      <div>
        <h2 className="text-2xl font-bold tracking-tight text-white">Log Scanner</h2>
        <p className="mt-1 text-sm text-slate-400">
          Upload a real HDFS or generic application log file (max 50 MiB). Analysis runs locally and
          asynchronously through the validated Python ML engine.
        </p>
      </div>

      {/* Drop Zone */}
      <div
        role="region"
        aria-label="Log file upload drop zone"
        onDragOver={(e) => {
          e.preventDefault()
          setDragActive(true)
        }}
        onDragLeave={() => setDragActive(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDragActive(false)
          handleFilePick(e.dataTransfer.files?.[0] ?? null)
        }}
        className={`glass-panel flex flex-col items-center justify-center border-2 border-dashed px-6 py-12 text-center transition ${
          dragActive
            ? 'border-blue-400 bg-blue-500/10'
            : 'border-slate-400/25 hover:border-blue-400/50'
        }`}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".log,.txt"
          className="hidden"
          onChange={(e) => {
            handleFilePick(e.target.files?.[0] ?? null)
            e.target.value = ''
          }}
        />
        <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-blue-600/25 to-violet-600/25 ring-1 ring-blue-400/30">
          <UploadCloud className="h-7 w-7 text-blue-300" />
        </div>
        <h3 className="text-base font-semibold text-white">Drag and drop your log file here</h3>
        <p className="mt-1 text-xs text-slate-400">
          Supported formats: <code className="text-slate-300">.log</code> and{' '}
          <code className="text-slate-300">.txt</code> (plain UTF-8 text, max 50 MiB; never
          executed)
        </p>
        <div className="mt-5 flex flex-wrap justify-center gap-3">
          <button
            onClick={() => inputRef.current?.click()}
            disabled={running}
            className="btn-primary"
          >
            Choose File
          </button>
          <button
            onClick={startSampleScan}
            disabled={running || !backendOnline}
            className="btn-secondary"
          >
            <Sparkles className="h-4 w-4 text-violet-400" />
            <span>Scan Bundled HDFS Sample</span>
          </button>
        </div>
      </div>

      {/* Selected file preview */}
      {selectedFile && (
        <div className="glass-panel flex items-center justify-between gap-4 px-5 py-3.5">
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-blue-500/15 text-blue-300">
              <FileText className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <div className="truncate text-sm font-semibold text-white">{selectedFile.name}</div>
              <div className="text-xs text-slate-400">{formatBytes(selectedFile.size)}</div>
            </div>
          </div>
          <button
            onClick={() => {
              setSelectedFile(null)
              setJob(null)
              setError(null)
            }}
            disabled={running}
            aria-label="Remove selected file"
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Options Card */}
      <div className="glass-panel grid grid-cols-1 gap-4 p-5 sm:grid-cols-3">
        <div>
          <label
            htmlFor="scanner-op-point"
            className="mb-1.5 block text-xs font-medium text-slate-400"
          >
            Operating Point
          </label>
          <select
            id="scanner-op-point"
            value={operatingPoint}
            onChange={(e) => setOperatingPoint(e.target.value as typeof operatingPoint)}
            disabled={running}
            className="input-glass w-full"
          >
            <option value="balanced_f1">balanced_f1 (default)</option>
            <option value="high_recall">high_recall</option>
            <option value="high_precision">high_precision</option>
          </select>
        </div>

        <div>
          <label
            htmlFor="scanner-max-lines"
            className="mb-1.5 block text-xs font-medium text-slate-400"
          >
            Max Lines (0 = entire file)
          </label>
          <input
            id="scanner-max-lines"
            type="number"
            min={0}
            max={5000000}
            step={5000}
            value={maxLines}
            onChange={(e) => setMaxLines(Math.max(0, Number(e.target.value) || 0))}
            disabled={running}
            className="input-glass w-full"
          />
        </div>

        <div className="flex flex-col justify-end">
          <label className="flex cursor-pointer items-center gap-2.5 text-sm text-slate-200">
            <input
              type="checkbox"
              checked={saveHistory}
              onChange={(e) => setSaveHistory(e.target.checked)}
              disabled={running}
              className="h-4 w-4 rounded border-slate-600 bg-slate-900 text-blue-500 focus:ring-blue-500"
            />
            <span>Save to local history</span>
          </label>
        </div>
      </div>

      {/* Run / Cancel buttons */}
      <div className="flex justify-end gap-3">
        {job && (job.status === 'queued' || job.status === 'running' || job.status === 'cancelling') && (
          <button
            onClick={handleCancel}
            disabled={cancelling || job.status === 'cancelling'}
            className="btn-danger px-5 py-2.5"
          >
            <Ban className="h-4 w-4" />
            <span>{job.status === 'cancelling' || cancelling ? 'Cancelling...' : 'Cancel Scan'}</span>
          </button>
        )}
        <button
          onClick={startUploadScan}
          disabled={!selectedFile || running || !backendOnline}
          className="btn-primary px-6 py-2.5"
        >
          {running ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>Scanning...</span>
            </>
          ) : (
            <span>Start Anomaly Scan</span>
          )}
        </button>
      </div>

      {/* Error feedback */}
      {error && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-2xl border border-rose-500/35 bg-rose-950/35 p-4 text-sm text-rose-200"
        >
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
          <div>{error}</div>
        </div>
      )}

      {/* Progress & Completion card */}
      {job && (
        <div className="glass-panel space-y-4 p-5">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              {job.status === 'completed' ? (
                <CheckCircle2 className="h-5 w-5 text-emerald-400" />
              ) : job.status === 'failed' ? (
                <AlertCircle className="h-5 w-5 text-rose-400" />
              ) : job.status === 'cancelled' ? (
                <Ban className="h-5 w-5 text-amber-400" />
              ) : (
                <Loader2 className="h-5 w-5 animate-spin text-blue-400" />
              )}
              <div>
                <div className="text-sm font-semibold text-white">{job.filename}</div>
                <div className="text-xs text-slate-400">{job.message}</div>
              </div>
            </div>
            <span className="font-mono text-sm font-bold text-blue-300">{job.progress}%</span>
          </div>

          <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
            <div
              className={`h-full rounded-full transition-all duration-300 ${
                job.status === 'cancelled'
                  ? 'bg-amber-400'
                  : job.status === 'failed'
                    ? 'bg-rose-500'
                    : 'bg-gradient-to-r from-blue-500 to-violet-500'
              }`}
              style={{ width: `${job.progress}%` }}
            />
          </div>

          {job.status === 'completed' && job.summary && (
            <div className="flex flex-wrap items-center justify-between gap-4 border-t border-slate-400/15 pt-4">
              <div className="flex flex-wrap gap-5 text-xs">
                <div>
                  <span className="text-slate-400">Sessions: </span>
                  <strong className="text-white">{job.summary.total_sessions.toLocaleString()}</strong>
                </div>
                <div>
                  <span className="text-slate-400">Normal: </span>
                  <strong className="text-emerald-300">{job.summary.normal_count.toLocaleString()}</strong>
                </div>
                <div>
                  <span className="text-slate-400">Suspicious: </span>
                  <strong className="text-amber-300">{job.summary.suspicious_count.toLocaleString()}</strong>
                </div>
                <div>
                  <span className="text-slate-400">Anomalies: </span>
                  <strong className="text-rose-300">{job.summary.anomaly_count.toLocaleString()}</strong>
                </div>
                <div>
                  <span className="text-slate-400">Duration: </span>
                  <strong className="text-slate-200">{job.duration_sec?.toFixed(2)}s</strong>
                </div>
              </div>

              {job.scan_id !== null && (
                <button
                  onClick={() => onScanComplete(job.scan_id!)}
                  className="btn-primary py-1.5 text-xs"
                >
                  View Detection Results →
                </button>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
