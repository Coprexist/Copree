/**
 * 社区插件列表：读取社区索引，管理员可一键下载并安装或更新。
 *
 * 安装由后端核对索引中的 sha256；已下架条目与内置插件 id 不可安装。
 */
import { useCallback, useEffect, useState } from 'react'
import { Download, Loader2 } from 'lucide-react'
import { api } from '../../api/client'
import { useAppearance } from '../../context/AppearanceContext'
import { useT } from '../../i18n/I18nContext'
import { notifyFail, notifyOk } from '../../utils/toast'
import { Button } from '../ui'

interface CommunityPackage {
  id: string
  name: string
  description?: string
  category: string
  version: string
  source: string
  asset: string
  sha256: string
  tier: string
  yanked?: boolean
  yank_reason?: string
  builtin: boolean
  installed: boolean
  installed_version: string | null
  updatable: boolean
  can_install: boolean
}

interface CommunityResponse {
  configured: boolean
  source: string
  packages: CommunityPackage[]
}

export default function CommunityPlugins() {
  const t = useT()
  const { refreshPlugins } = useAppearance()
  const [data, setData] = useState<CommunityResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await api.safe.get<CommunityResponse>('/plugins/store/community')
      if (res.ok) setData(res.value)
      else setError(t('appearance:communityError').replace('{reason}', res.error.message || ''))
    } catch (err: any) {
      setError(t('appearance:communityError').replace('{reason}', err?.message || String(err)))
    } finally {
      setLoading(false)
    }
  }, [t])

  useEffect(() => { void load() }, [load])

  const install = async (pkg: CommunityPackage) => {
    setBusyId(pkg.id)
    setError(null)
    try {
      await api.post('/plugins/store/community/' + encodeURIComponent(pkg.id) + '/install')
      notifyOk(t('appearance:communityInstallDone'))
      await refreshPlugins()
      await load()
    } catch (err: any) {
      notifyFail(t('appearance:communityInstallFailed').replace('{reason}', err?.message || String(err)))
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div>
      <p className="text-2xs font-medium text-textSecondary">{t('appearance:communityTitle')}</p>
      <p className="text-2xs text-textMuted mt-0.5 mb-2">{t('appearance:communityDesc')}</p>
      {loading && !data && <p className="text-2xs text-textMuted">{t('common:loading')}</p>}
      {data && !data.configured && (
        <p className="text-2xs text-textMuted">{t('appearance:communityNotConfigured')}</p>
      )}
      {data?.configured && data.packages.length === 0 && (
        <p className="text-2xs text-textMuted">{t('appearance:communityEmpty')}</p>
      )}
      {data?.configured && data.packages.length > 0 && (
        <div className="rounded-card border border-border bg-surface divide-y divide-border/60">
          {data.packages.map((pkg) => (
            <div key={pkg.id} className="flex items-start justify-between gap-3 px-3 py-2.5">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span className="text-xs font-medium text-textPrimary">{pkg.name}</span>
                  <span className="text-3xs text-textMuted">{`${pkg.id} · v${pkg.version} · ${pkg.category}`}</span>
                  <span className="text-3xs px-1.5 py-0.5 rounded-full border border-border text-textSecondary">
                    {pkg.tier === 'verified'
                      ? t('appearance:communityTierVerified')
                      : t('appearance:communityTierCommunity')}
                  </span>
                  {pkg.yanked && (
                    <span className="text-3xs text-rose-400">{t('appearance:communityYanked')}</span>
                  )}
                </div>
                {pkg.description && (
                  <p className="text-2xs text-textMuted mt-1 leading-relaxed">{pkg.description}</p>
                )}
              </div>
              <div className="flex items-center gap-2 shrink-0 pt-0.5">
                {pkg.builtin ? (
                  <span className="text-2xs text-textMuted">{t('appearance:communityBuiltin')}</span>
                ) : pkg.installed && !pkg.updatable ? (
                  <span className="text-2xs text-mint-400">{t('appearance:communityInstalled')}</span>
                ) : (
                  <Button
                    size="xs"
                    variant="secondary"
                    icon={busyId === pkg.id ? <Loader2 size={12} className="animate-spin" /> : <Download size={12} />}
                    disabled={pkg.yanked || busyId === pkg.id}
                    onClick={() => { void install(pkg) }}
                  >
                    {pkg.updatable ? t('appearance:communityUpdate') : t('appearance:communityInstall')}
                  </Button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
      {data?.configured && data.source && (
        <p className="text-3xs text-textMuted mt-1.5 break-all">
          {t('appearance:communitySource').replace('{source}', data.source)}
        </p>
      )}
      {error && <p className="text-2xs text-rose-400 mt-2">{error}</p>}
    </div>
  )
}
