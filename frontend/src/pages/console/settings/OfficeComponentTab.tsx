// 文档处理：LibreOffice 可选组件的状态、安装、卸载与停用/启用

import { useCallback, useEffect, useState } from 'react'
import { api } from '../../../api/client'
import { Button, confirmAsync } from '../../../components/ui'
import { useT } from '../../../i18n/I18nContext'
import { notifyFail, notifyOk } from '../../../utils/toast'

interface OfficeEntry {
  version: string
  filename: string
  url: string
  sha256: string
}

interface OfficeState {
  installing: boolean
  phase: string
  downloaded: number
  total: number
  error: string
  platform: string
  version: string
}

interface OfficeStatus {
  installed: boolean
  source: string
  version: string
  component_version: string
  error: string
  component: { installed: boolean; path: string; size_bytes: number }
  system: { detected: boolean; disabled: boolean }
  platform: { key: string | null; supported: boolean; entry: OfficeEntry | null }
  capabilities: {
    text_extract: boolean
    legacy_convert: boolean
    pdf_render: boolean
    office_render: boolean
  }
  state: OfficeState
}

const SOURCE_KEY: Record<string, string> = {
  env: 'admin:officeSourceEnv',
  component: 'admin:officeSourceComponent',
  system: 'admin:officeSourceSystem',
  disabled: 'admin:officeSourceDisabled',
  missing: 'admin:officeSourceMissing',
}

const PHASE_KEY: Record<string, string> = {
  starting: 'admin:officePhaseStarting',
  downloading: 'admin:officePhaseDownloading',
  verifying: 'admin:officePhaseVerifying',
  extracting: 'admin:officePhaseExtracting',
  done: 'admin:officePhaseDone',
  failed: 'admin:officePhaseFailed',
}

function formatBytes(value: number): string {
  const n = Number(value) || 0
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`
  return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`
}

function errorText(err: unknown): string {
  const anyErr = err as { detail?: string; message?: string }
  return String(anyErr?.detail || anyErr?.message || err || '')
}

export default function OfficeComponentTab() {
  const t = useT()
  const [status, setStatus] = useState<OfficeStatus | null>(null)
  const [loadError, setLoadError] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      const data = await api.get<OfficeStatus>('/admin/office/component')
      setStatus(data)
      setLoadError('')
    } catch (err) {
      setLoadError(errorText(err))
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const installing = Boolean(status?.state?.installing)
  useEffect(() => {
    if (!installing) return
    const timer = window.setInterval(load, 1500)
    return () => window.clearInterval(timer)
  }, [installing, load])

  const run = async (fn: () => Promise<void>) => {
    setBusy(true)
    try {
      await fn()
    } catch (err) {
      notifyFail(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  const install = () => run(async () => {
    const data = await api.post<OfficeStatus>('/admin/office/component/install', {})
    setStatus(data)
    notifyOk(t('admin:officeInstallStarted'))
  })

  const uninstall = async () => {
    const ok = await confirmAsync({ message: t('admin:officeUninstallConfirm'), danger: true })
    if (!ok) return
    await run(async () => {
      const data = await api.post<OfficeStatus>('/admin/office/component/uninstall', {})
      setStatus(data)
      notifyOk(t('admin:officeUninstallDone'))
    })
  }

  const toggle = () => run(async () => {
    const nextEnabled = status?.source === 'disabled' || status?.system?.disabled === true
    if (!nextEnabled) {
      const ok = await confirmAsync({ message: t('admin:officeDisableConfirm'), danger: true })
      if (!ok) return
    }
    const data = await api.post<OfficeStatus>('/admin/office/component/toggle', { enabled: nextEnabled })
    setStatus(data)
    notifyOk(t('admin:officeToggleDone'))
  })

  if (loadError && !status) {
    return (
      <div className="space-y-4">
        <p className="text-sm text-textMuted">{t('admin:officeComponentHint')}</p>
        <div className="card p-4 text-sm text-danger">{loadError}</div>
        <Button variant="secondary" onClick={load}>{t('admin:officeRefresh')}</Button>
      </div>
    )
  }
  if (!status) return <p className="text-textMuted">{t('common:loading')}</p>

  const sourceKey = SOURCE_KEY[status.source] || 'admin:officeSourceMissing'
  const state = status.state
  const phaseKey = PHASE_KEY[state.phase]
  const progress = state.total > 0 ? Math.min(100, Math.round((state.downloaded / state.total) * 100)) : 0
  const hintKey = status.source === 'disabled'
    ? 'admin:officeDisabledHint'
    : status.installed
      ? 'admin:officeReadyHint'
      : status.platform.supported
        ? 'admin:officeMissingHint'
        : 'admin:officePlatformUnsupported'
  const canToggleSystem = status.system.detected || status.source === 'disabled'
  const systemEnabled = status.source !== 'disabled' && !status.system.disabled

  return (
    <div className="space-y-4">
      <p className="text-sm text-textMuted">{t('admin:officeComponentHint')}</p>
      {loadError && <div className="card p-3 text-sm text-danger">{loadError}</div>}

      <div className="card p-5 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <h3 className="font-semibold text-textPrimary">{t('admin:officeStatus')}</h3>
          <Button variant="ghost" size="sm" onClick={load} disabled={busy}>{t('admin:officeRefresh')}</Button>
        </div>

        <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
          <div>
            <dt className="text-textMuted">{t('admin:officeState')}</dt>
            <dd className="text-textPrimary">{t(sourceKey)}</dd>
          </div>
          <div>
            <dt className="text-textMuted">{t('admin:officeVersion')}</dt>
            <dd className="text-textPrimary">{status.version || status.component_version}</dd>
          </div>
          <div>
            <dt className="text-textMuted">{t('admin:officeComponentSize')}</dt>
            <dd className="text-textPrimary">{formatBytes(status.component.size_bytes)}</dd>
          </div>
          <div>
            <dt className="text-textMuted">{t('admin:officePathLabel')}</dt>
            <dd className="text-textPrimary break-all">{status.component.path}</dd>
          </div>
        </dl>

        <p className="text-sm text-textMuted">{t(hintKey)}</p>
        {status.error && <p className="text-sm text-danger">{status.error}</p>}
        {state.error && !installing && <p className="text-sm text-danger">{state.error}</p>}

        {installing && (
          <div className="space-y-1">
            <div className="text-sm text-textSecondary">
              {t('admin:officeInstalling')} · {phaseKey ? t(phaseKey) : state.phase}
            </div>
            <div className="h-2 w-full overflow-hidden rounded bg-surface2">
              <div className="h-full bg-accent transition-all" style={{ width: `${progress}%` }} />
            </div>
            <div className="text-xs text-textMuted">
              {state.total > 0
                ? t('admin:officeDownloading', {
                  downloaded: formatBytes(state.downloaded),
                  total: formatBytes(state.total),
                })
                : t('admin:officeDownloadingUnknown', { downloaded: formatBytes(state.downloaded) })}
            </div>
          </div>
        )}

        <div className="flex flex-wrap gap-2">
          {!status.component.installed && status.platform.supported && (
            <Button onClick={install} loading={installing} disabled={busy || installing}>
              {t('admin:officeInstall')}
            </Button>
          )}
          {status.component.installed && (
            <Button variant="outline-danger" onClick={uninstall} disabled={busy || installing}>
              {t('admin:officeUninstall')}
            </Button>
          )}
          {canToggleSystem && (
            <Button variant="secondary" onClick={toggle} loading={busy} disabled={installing}>
              {systemEnabled ? t('admin:officeDisable') : t('admin:officeEnable')}
            </Button>
          )}
        </div>
        {!status.platform.supported && (
          <p className="text-sm text-textMuted">{t('admin:officePlatformUnsupported')}</p>
        )}
      </div>

      <div className="card p-5 space-y-3">
        <h3 className="font-semibold text-textPrimary">{t('admin:officeCapabilities')}</h3>
        <ul className="space-y-2 text-sm">
          {[
            ['admin:officeCapText', status.capabilities.text_extract],
            ['admin:officeCapLegacy', status.capabilities.legacy_convert],
            ['admin:officeCapPdfRender', status.capabilities.pdf_render],
            ['admin:officeCapOfficeRender', status.capabilities.office_render],
          ].map(([key, ok]) => (
            <li key={String(key)} className="flex items-center justify-between gap-3">
              <span className="text-textSecondary">{t(String(key))}</span>
              <span className={ok ? 'text-success' : 'text-textMuted'}>
                {ok ? t('admin:officeAvailable') : t('admin:officeUnavailable')}
              </span>
            </li>
          ))}
        </ul>
      </div>

      <div className="card p-5 space-y-2 text-sm text-textMuted">
        <p>{t('admin:officeManualHint')}</p>
        {status.platform.entry && (
          <p>{t('admin:officePlatformPackage', { name: status.platform.entry.filename })}</p>
        )}
      </div>
    </div>
  )
}
