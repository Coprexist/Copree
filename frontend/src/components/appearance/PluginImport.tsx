/**
 * 管理员导入与导出：上传 zip 安装包，审阅 manifest 后安装或更新；导出已安装外观插件。
 *
 * 上传只入库审阅，安装是单独动作；内置插件不能通过安装包覆盖。
 */
import { useRef, useState } from 'react'
import { Download, FileUp, Loader2 } from 'lucide-react'
import { api } from '../../api/client'
import { useAppearance } from '../../context/AppearanceContext'
import { useT } from '../../i18n/I18nContext'
import { notifyFail, notifyOk } from '../../utils/toast'
import { Button } from '../ui'
import CommunityPlugins from './CommunityPlugins'

interface StorePackage {
  file_name: string
  manifest?: {
    id: string
    name: string
    description?: string
    category: string
    version: string
    author?: string
  }
  installed?: boolean
  installed_version?: string | null
  builtin_conflict?: boolean
  error?: string
}

export default function PluginImport() {
  const t = useT()
  const { plugins, refreshPlugins } = useAppearance()
  const inputRef = useRef<HTMLInputElement>(null)
  const [uploading, setUploading] = useState(false)
  const [installing, setInstalling] = useState(false)
  const [pkg, setPkg] = useState<StorePackage | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [exportingId, setExportingId] = useState<string | null>(null)

  const exportables = plugins
    .filter((p) => p.category === 'skin' || p.category === 'palette' || p.category === 'effect')
    .sort((a, b) => a.category.localeCompare(b.category) || a.id.localeCompare(b.id))

  const pickFile = async (file: File) => {
    setError(null)
    setPkg(null)
    setUploading(true)
    try {
      const uploaded = await api.upload('/plugins/store/packages', file) as StorePackage
      setPkg(uploaded)
    } catch (err: any) {
      setError(t('appearance:importFailed').replace('{reason}', err?.message || String(err)))
    } finally {
      setUploading(false)
      if (inputRef.current) inputRef.current.value = ''
    }
  }

  const install = async () => {
    if (!pkg || !pkg.manifest) return
    setError(null)
    setInstalling(true)
    try {
      const url = '/plugins/store/packages/' + encodeURIComponent(pkg.file_name) +
        '/install?upgrade=' + (pkg.installed ? 'true' : 'false')
      await api.post(url)
      notifyOk(t('appearance:importDone'))
      setPkg(null)
      await refreshPlugins()
    } catch (err: any) {
      setError(t('appearance:importFailed').replace('{reason}', err?.message || String(err)))
    } finally {
      setInstalling(false)
    }
  }

  const exportPlugin = async (pluginId: string, version: string) => {
    setExportingId(pluginId)
    try {
      await api.download(
        '/plugins/store/installed/' + encodeURIComponent(pluginId) + '/export',
        pluginId + '-' + version + '.zip',
      )
    } catch (err: any) {
      notifyFail(err?.message || t('appearance:exportFailed'))
    } finally {
      setExportingId(null)
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <div>
        <p className="text-2xs font-medium text-textSecondary">{t('appearance:importTitle')}</p>
        <p className="text-2xs text-textMuted mt-0.5 mb-2">{t('appearance:importDesc')}</p>
        <input
          ref={inputRef}
          type="file"
          accept=".zip,application/zip"
          className="sr-only"
          aria-label={t('appearance:importChoose')}
          onChange={(e) => {
            const file = e.target.files?.[0]
            if (file) void pickFile(file)
          }}
        />
        <Button
          variant="secondary"
          icon={uploading ? <Loader2 size={14} className="animate-spin" /> : <FileUp size={14} />}
          loading={uploading}
          onClick={() => inputRef.current?.click()}
        >
          {uploading ? t('appearance:importUploading') : t('appearance:importChoose')}
        </Button>

        {pkg && pkg.manifest && (
          <div className="mt-3 rounded-card border border-border bg-surface p-3">
            <p className="text-2xs font-medium text-textSecondary mb-1">{t('appearance:importReview')}</p>
            <div className="text-sm font-medium text-textPrimary">{pkg.manifest.name}</div>
            <div className="text-2xs text-textMuted mt-0.5 font-mono">
              {`${pkg.manifest.id} · v${pkg.manifest.version} · ${pkg.manifest.category}`}
            </div>
            {pkg.manifest.description && (
              <p className="text-2xs text-textSecondary mt-1.5 leading-relaxed">{pkg.manifest.description}</p>
            )}
            {pkg.builtin_conflict && (
              <p className="text-2xs text-rose-400 mt-2">{t('appearance:importBuiltinConflict')}</p>
            )}
            <div className="flex justify-end mt-3">
              <Button
                variant="primary"
                loading={installing}
                disabled={pkg.builtin_conflict}
                onClick={() => { void install() }}
              >
                {installing
                  ? t('appearance:importInstalling')
                  : pkg.installed ? t('appearance:importUpdate') : t('appearance:importInstall')}
              </Button>
            </div>
          </div>
        )}
        {error && <p className="text-2xs text-rose-400 mt-2">{error}</p>}
      </div>

      <CommunityPlugins />

      <div>
        <p className="text-2xs font-medium text-textSecondary">{t('appearance:exportTitle')}</p>
        <p className="text-2xs text-textMuted mt-0.5 mb-2">{t('appearance:exportDesc')}</p>
        <div className="rounded-card border border-border bg-surface divide-y divide-border/60">
          {exportables.map((plugin) => (
            <div key={plugin.id} className="flex items-center justify-between gap-3 px-3 py-2">
              <div className="min-w-0">
                <div className="text-xs text-textPrimary truncate">{plugin.name}</div>
                <div className="text-3xs text-textMuted font-mono truncate">{`${plugin.id} · v${plugin.version}`}</div>
              </div>
              <Button
                size="xs"
                variant="secondary"
                icon={exportingId === plugin.id
                  ? <Loader2 size={12} className="animate-spin" />
                  : <Download size={12} />}
                disabled={exportingId === plugin.id}
                onClick={() => { void exportPlugin(plugin.id, plugin.version) }}
              >
                {t('appearance:exportButton')}
              </Button>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
