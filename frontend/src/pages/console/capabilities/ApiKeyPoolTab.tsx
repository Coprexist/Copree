import { useState, useEffect } from 'react'
import { api } from '../../../api/client'
import { useT } from '../../../i18n/I18nContext'
import { Key, Plus, Trash2, ToggleLeft, ToggleRight, Loader2, BarChart3, X } from 'lucide-react'
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, PieChart, Pie, Cell, Legend } from 'recharts'
import { Button, Dialog, IconButton, Select, confirmAsync } from '../../../components/ui'
import { notifyFail, notifyOk } from '../../../utils/toast'

interface Pool {
  id: number
  name: string
  kind: string
  is_active: boolean
}

interface PoolMember {
  id: number
  pool_id: number
  profile_id: number
  name: string
  provider_name: string
  base_url: string
  api_key_preview: string
  is_active: boolean
  priority: number
  concurrent_limit: number | null
  models: Array<{ value: string; label: string } | string>
  default_model: string | null
}

interface CandidateProfile {
  id: number
  name: string
  provider_name: string
  kind: string
  base_url: string
  owner: string
  default_model: string | null
}

interface MemberStats {
  member_id: number
  name: string
  overview: {
    total_requests: number
    total_tokens: number
    total_credit: number
    active_users: number
    days: number
  }
  daily: Array<{ day: string; tokens: number; requests: number }>
  model_distribution: Array<{ model: string; count: number; tokens: number }>
}

const COLORS = ['#3b82f6', '#f59e0b', '#10b981', '#ef4444', '#8b5cf6', '#ec4899']

function modelNames(member: PoolMember): string[] {
  return (member.models || [])
    .map((m) => (typeof m === 'string' ? m : m.value))
    .filter(Boolean)
}

export default function ApiKeyPoolTab() {
  const t = useT()
  const [members, setMembers] = useState<PoolMember[]>([])
  const [poolName, setPoolName] = useState('')
  const [loading, setLoading] = useState(true)
  const [showAdd, setShowAdd] = useState(false)
  const [editingMember, setEditingMember] = useState<PoolMember | null>(null)
  const [testingId, setTestingId] = useState<number | null>(null)
  const [statsMemberId, setStatsMemberId] = useState<number | null>(null)

  const loadPool = async () => {
    try {
      const data = await api.get('/admin/config-pool') as { pools: Pool[]; members: PoolMember[] }
      setMembers(data.members || [])
      setPoolName(data.pools?.[0]?.name || '')
    } catch (err) { console.error(err) }
    finally { setLoading(false) }
  }

  useEffect(() => { loadPool() }, [])

  const handleRemove = async (id: number, name: string) => {
    const ok = await confirmAsync({
      message: t('admin:poolMemberRemoveConfirm').replace('{name}', name),
      danger: true,
    })
    if (!ok) return
    try {
      await api.delete(`/admin/config-pool/members/` + id)
      loadPool()
    } catch (err: any) {
      notifyFail(err?.message || t('admin:deleteFailed'))
    }
  }

  const handleTest = async (id: number) => {
    setTestingId(id)
    try {
      const r = await api.post(`/admin/config-pool/members/` + id + '/test', {}) as any
      const lines = [r?.message || (r?.ok ? t('admin:testOk') : t('admin:testFailed'))]
      if (r?.models?.length) lines.push(t('admin:testModels').replace('{n}', String(r.models.length)))
      if (r?.ok) notifyOk(lines.join('\n'))
      else notifyFail(lines.join('\n'))
    } catch (err: any) {
      notifyFail(err?.message || t('admin:testFailed'))
    } finally {
      setTestingId(null)
    }
  }

  const handleToggle = async (member: PoolMember) => {
    try {
      await api.put(`/admin/config-pool/members/` + member.id, { is_active: !member.is_active })
      loadPool()
    } catch (err: any) {
      notifyFail(err?.message || t('admin:operationFailed'))
    }
  }

  if (loading) return (
    <div className="flex justify-center py-16">
      <Loader2 className="animate-spin text-textSecondary" size={28} />
    </div>
  )

  return (
    <div className="space-y-5 pb-8">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-sm font-semibold text-textPrimary flex items-center gap-2">
            <Key size={16} className="text-accent-400" /> {t('admin:apiKeyPool')}
            {poolName && <span className="text-3xs font-normal text-textMuted">{poolName}</span>}
          </h3>
          <p className="text-xs text-textMuted mt-0.5">
            {t('admin:apiKeyPoolDesc')}
          </p>
        </div>
        <button
          onClick={() => setShowAdd(true)}
          className="btn btn-md btn-primary gap-1.5"
        >
          <Plus size={14} /> {t('admin:addKey')}
        </button>
      </div>

      {members.length === 0 ? (
        <div className="card p-10 text-center">
          <Key size={32} className="mx-auto mb-3 text-textMuted" />
          <p className="text-sm text-textSecondary">{t('admin:noApiKeys')}</p>
          <p className="text-xs text-textMuted mt-1">{t('admin:noKeysDesc')}</p>
          <Button className="mt-4" onClick={() => setShowAdd(true)}>
            {t('admin:addFirstKey')}
          </Button>
        </div>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm text-textPrimary">
            <thead>
              <tr className="border-b border-border bg-canvas">
                <th className="text-left py-2.5 px-3 text-xs font-medium text-textSecondary">{t('admin:keyColName')}</th>
                <th className="text-left py-2.5 px-3 text-xs font-medium text-textSecondary">{t('admin:keyColApiUrl')}</th>
                <th className="text-left py-2.5 px-3 text-xs font-medium text-textSecondary">{t('admin:keyColKey')}</th>
                <th className="text-center py-2.5 px-3 text-xs font-medium text-textSecondary">{t('admin:keyColPriority')}</th>
                <th className="text-center py-2.5 px-3 text-xs font-medium text-textSecondary">{t('admin:keyColConcurrent')}</th>
                <th className="text-center py-2.5 px-3 text-xs font-medium text-textSecondary">{t('admin:keyColStatus')}</th>
                <th className="text-center py-2.5 px-3 text-xs font-medium text-textSecondary">{t('admin:keyColStats')}</th>
                <th className="text-right py-2.5 px-3 text-xs font-medium text-textSecondary">{t('admin:keyColAction')}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/50">
              {members.map((m) => {
                const names = modelNames(m)
                return (
                  <tr key={m.id} className={`hover:bg-elevated/50 transition-colors ` + (!m.is_active ? 'opacity-50' : '')}>
                    <td className="py-2.5 px-3 font-medium">
                      {m.name}
                      <div className="text-3xs text-textMuted font-normal">
                        {names.length
                          ? t('admin:keyModelsSummary')
                            .replace('{n}', String(names.length))
                            .replace('{model}', m.default_model || names[0])
                          : t('admin:keyModelsUnset')}
                      </div>
                    </td>
                    <td className="py-2.5 px-3 text-xs text-textMuted font-mono align-top">
                      <div className="whitespace-normal break-all max-w-[240px]">{m.base_url}</div>
                      <div className="text-3xs text-textMuted">{m.provider_name}</div>
                    </td>
                    <td className="py-2.5 px-3 text-xs text-textMuted font-mono">
                      <span title={t('admin:keyEncryptedHint')}>{m.api_key_preview || '—'}</span>
                    </td>
                    <td className="py-2.5 px-3 text-center">{m.priority}</td>
                    <td className="py-2.5 px-3 text-center text-xs text-textMuted">
                      {m.concurrent_limit ?? t('admin:keyConcurrentDefault')}
                    </td>
                    <td className="py-2.5 px-3 text-center">
                      <Button
                        size="xs"
                        variant={m.is_active ? 'tinted-success' : 'tinted-danger'}
                        icon={m.is_active ? <ToggleRight size={14} /> : <ToggleLeft size={14} />}
                        title={m.is_active ? t('admin:clickToDisable') : t('admin:clickToEnable')}
                        onClick={() => handleToggle(m)}
                      >
                        {m.is_active ? t('common:enabled') : t('common:disabled')}
                      </Button>
                    </td>
                    <td className="py-2.5 px-3 text-center">
                      <IconButton
                        icon={<BarChart3 size={14} />}
                        label={t('admin:viewKeyStats')}
                        size="sm"
                        onClick={() => setStatsMemberId(m.id)}
                      />
                    </td>
                    <td className="py-2.5 px-3 text-right whitespace-nowrap">
                      <Button
                        size="xs"
                        variant="ghost"
                        className="mr-1"
                        disabled={testingId === m.id}
                        onClick={() => handleTest(m.id)}
                      >
                        {testingId === m.id ? t('admin:testing') : t('admin:testKey')}
                      </Button>
                      <Button
                        size="xs"
                        variant="ghost"
                        className="mr-1"
                        onClick={() => setEditingMember(m)}
                      >
                        {t('admin:editKey')}
                      </Button>
                      <IconButton
                        icon={<Trash2 size={14} />}
                        label={t('common:delete')}
                        size="sm"
                        tone="danger"
                        onClick={() => handleRemove(m.id, m.name)}
                      />
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      {showAdd && <AddMemberModal onClose={() => setShowAdd(false)} onSaved={() => { setShowAdd(false); loadPool() }} />}

      {editingMember && (
        <EditMemberModal
          member={editingMember}
          onClose={() => setEditingMember(null)}
          onSaved={() => { setEditingMember(null); loadPool() }}
        />
      )}

      {statsMemberId && <MemberStatsModal memberId={statsMemberId} onClose={() => setStatsMemberId(null)} />}
    </div>
  )
}

function AddMemberModal({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const t = useT()
  const [profiles, setProfiles] = useState<CandidateProfile[]>([])
  const [profileId, setProfileId] = useState<number | null>(null)
  const [priority, setPriority] = useState(0)
  const [concurrentLimit, setConcurrentLimit] = useState<number | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    api.get('/admin/config-pool/profiles')
      .then((data) => {
        const list = data as CandidateProfile[]
        setProfiles(list)
        if (list.length > 0) setProfileId(list[0].id)
      })
      .catch((err) => console.error(err))
  }, [])

  const handleSave = async () => {
    if (profileId === null) return
    setLoading(true)
    setError('')
    try {
      await api.post('/admin/config-pool/members', {
        profile_id: profileId,
        priority,
        concurrent_limit: concurrentLimit,
        is_active: true,
      })
      onSaved()
    } catch (err: any) {
      setError(err?.message || err?.detail || t('admin:saveFailed'))
    } finally {
      setLoading(false)
    }
  }

  const options = profiles.map((p) => ({
    value: String(p.id),
    label: p.owner === 'platform'
      ? p.name + ' · ' + (p.default_model || p.provider_name)
      : p.name + ' · ' + p.owner,
  }))

  return (
    <Dialog onClose={onClose} className="flex items-center justify-center">
      <div
        className="bg-elevated border border-border rounded-dialog p-6 w-full max-w-md mx-4 elev-2xl "
        onClick={(e) => e.stopPropagation()}
      >
        <h3 className="text-lg font-semibold mb-1 text-textPrimary flex items-center gap-2">
          <Key size={18} className="text-accent-400" /> {t('admin:addApiKeyModal')}
        </h3>
        <p className="text-xs text-textMuted mb-4">
          {t('admin:poolMemberProfileHint')}
        </p>

        <div className="space-y-3">
          <div>
            <label className="block text-xs font-medium mb-1 text-textSecondary">{t('admin:poolMemberProfile')}</label>
            {options.length === 0 ? (
              <p className="text-xs text-textMuted">{t('admin:poolMemberNoProfile')}</p>
            ) : (
              <Select
                className="field w-full"
                value={profileId === null ? '' : String(profileId)}
                onChange={(e) => setProfileId(parseInt(e.target.value))}
                options={options}
              />
            )}
          </div>
          <div>
            <label className="block text-xs font-medium mb-1 text-textSecondary">{t('admin:keyPriorityLabel')}</label>
            <input
              type="number" value={priority} onChange={(e) => setPriority(parseInt(e.target.value) || 0)}
              min={0} max={100}
              className="field field-sm w-24"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1 text-textSecondary">{t('admin:keyConcurrentLimit')}</label>
            <input
              type="number" value={concurrentLimit ?? ''} onChange={(e) => setConcurrentLimit(e.target.value ? parseInt(e.target.value) : null)}
              min={1} placeholder={t('admin:keyConcurrentLimitPlaceholder')}
              className="field field-sm w-28"
            />
          </div>
        </div>

        {error && <div className="mt-3 text-sm text-rose-400">{error}</div>}

        <div className="flex gap-2 mt-4">
          <button onClick={onClose} className="btn btn-md btn-outline flex-1">
            {t('common:cancel')}
          </button>
          <button onClick={handleSave} disabled={profileId === null || loading} className="btn btn-md btn-primary flex-1">
            {loading ? t('admin:adding') : t('admin:add')}
          </button>
        </div>
      </div>
    </Dialog>
  )
}

function EditMemberModal({ member, onClose, onSaved }: {
  member: PoolMember
  onClose: () => void
  onSaved: () => void
}) {
  const t = useT()
  const [priority, setPriority] = useState(member.priority)
  const [concurrentLimit, setConcurrentLimit] = useState<number | null>(member.concurrent_limit)
  const [isActive, setIsActive] = useState(member.is_active)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const handleSave = async () => {
    setLoading(true)
    setError('')
    try {
      await api.put(`/admin/config-pool/members/` + member.id, {
        priority,
        concurrent_limit: concurrentLimit ?? 0,
        is_active: isActive,
      })
      onSaved()
    } catch (err: any) {
      setError(err?.message || err?.detail || t('admin:saveFailed'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <Dialog onClose={onClose} className="flex items-center justify-center">
      <div
        className="bg-elevated border border-border rounded-dialog p-6 w-full max-w-md mx-4 elev-2xl "
        onClick={(e) => e.stopPropagation()}
      >
        <h3 className="text-lg font-semibold mb-1 text-textPrimary flex items-center gap-2">
          <Key size={18} className="text-accent-400" /> {t('admin:editApiKeyModal')}
        </h3>
        <p className="text-xs text-textMuted mb-4">
          {t('admin:poolMemberProfileHint')}
        </p>
        <div className="space-y-3">
          <div>
            <label className="block text-xs font-medium mb-1 text-textSecondary">{t('admin:keyPriorityLabel')}</label>
            <input
              type="number" value={priority} onChange={(e) => setPriority(parseInt(e.target.value) || 0)}
              min={0} max={100} className="field field-sm w-24"
            />
          </div>
          <div>
            <label className="block text-xs font-medium mb-1 text-textSecondary">{t('admin:keyConcurrentLimit')}</label>
            <input
              type="number" value={concurrentLimit ?? ''} onChange={(e) => setConcurrentLimit(e.target.value ? parseInt(e.target.value) : null)}
              min={1} placeholder={t('admin:keyConcurrentLimitPlaceholder')}
              className="field field-sm w-28"
            />
          </div>
          <div className="flex items-center gap-2">
            <Button
              size="xs"
              variant={isActive ? 'tinted-success' : 'tinted-danger'}
              icon={isActive ? <ToggleRight size={14} /> : <ToggleLeft size={14} />}
              onClick={() => setIsActive(!isActive)}
            >
              {isActive ? t('common:enabled') : t('common:disabled')}
            </Button>
          </div>
        </div>
        {error && <div className="mt-3 text-sm text-rose-400">{error}</div>}
        <div className="flex gap-2 mt-4">
          <button onClick={onClose} className="btn btn-md btn-outline flex-1">{t('common:cancel')}</button>
          <button onClick={handleSave} disabled={loading} className="btn btn-md btn-primary flex-1">
            {loading ? t('admin:adding') : t('common:save')}
          </button>
        </div>
      </div>
    </Dialog>
  )
}

function MemberStatsModal({ memberId, onClose }: { memberId: number; onClose: () => void }) {
  const t = useT()
  const [stats, setStats] = useState<MemberStats | null>(null)
  const [loading, setLoading] = useState(true)
  const [days, setDays] = useState(30)

  const loadStats = async (d: number) => {
    setLoading(true)
    try {
      const data = await api.get(`/admin/config-pool/members/` + memberId + `/stats?days=` + d)
      setStats(data as MemberStats)
    } catch (err) { console.error(err) }
    finally { setLoading(false) }
  }

  useEffect(() => { loadStats(days) }, [memberId, days])

  const handleDaysChange = (newDays: number) => {
    setDays(newDays)
    loadStats(newDays)
  }

  return (
    <Dialog onClose={onClose} className="flex items-center justify-center overflow-y-auto">
      <div
        className="bg-elevated border border-border rounded-dialog p-6 w-full max-w-3xl mx-4 my-8 elev-2xl  max-h-[90vh] overflow-y-auto"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-lg font-semibold text-textPrimary flex items-center gap-2">
            <BarChart3 size={18} className="text-primary-400" />
            {t('admin:keyStatsTitle').replace('{name}', stats?.name || '#' + memberId)}
          </h3>
          <div className="flex items-center gap-2">
            <Select
              fieldSize="sm"
              className="field-inline"
              value={String(days)}
              onChange={(e) => handleDaysChange(parseInt(e.target.value))}
              options={[7, 30, 90].map((n) => ({
                value: String(n),
                label: t('admin:lastNDays').replace('{n}', String(n)),
              }))}
            />
            <button onClick={onClose} className="icon-btn-sm text-textMuted">
              <X size={18} />
            </button>
          </div>
        </div>

        {loading ? (
          <div className="flex justify-center py-16">
            <Loader2 className="animate-spin text-textSecondary" size={28} />
          </div>
        ) : !stats ? (
          <p className="text-textMuted text-center py-10">{t('common:loadFailed')}</p>
        ) : (
          <div className="space-y-5">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <div className="bg-canvas rounded-card border border-border p-3 text-center">
                <div className="text-2xl font-bold text-primary-400">{stats.overview.total_requests.toLocaleString()}</div>
                <div className="text-xs text-textMuted mt-1">{t('admin:keyStatsTotalReqs')}</div>
              </div>
              <div className="bg-canvas rounded-card border border-border p-3 text-center">
                <div className="text-2xl font-bold text-accent-400">{(stats.overview.total_tokens / 1000).toFixed(0)}K</div>
                <div className="text-xs text-textMuted mt-1">{t('admin:keyStatsTotalTokens')}</div>
              </div>
              <div className="bg-canvas rounded-card border border-border p-3 text-center">
                <div className="text-2xl font-bold text-mint-400">{stats.overview.total_credit.toFixed(1)}</div>
                <div className="text-xs text-textMuted mt-1">{t('admin:keyStatsTotalCredit')}</div>
              </div>
              <div className="bg-canvas rounded-card border border-border p-3 text-center">
                <div className="text-2xl font-bold text-textPrimary">{stats.overview.active_users}</div>
                <div className="text-xs text-textMuted mt-1">{t('admin:keyStatsActiveUsers')}</div>
              </div>
            </div>

            {stats.daily.length > 0 && (
              <div>
                <h4 className="text-sm font-medium text-textPrimary mb-2">{t('admin:keyStatsTokenTrend')}</h4>
                <div className="bg-canvas rounded-card border border-border p-3">
                  <ResponsiveContainer width="100%" height={220}>
                    <LineChart data={stats.daily}>
                      <CartesianGrid strokeDasharray="3 3" stroke="var(--color-border)" />
                      <XAxis dataKey="day" tick={{ fontSize: 11 }} stroke="var(--color-text-muted)" />
                      <YAxis tick={{ fontSize: 11 }} stroke="var(--color-text-muted)" />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: 'var(--color-elevated)',
                          border: '1px solid var(--color-border)',
                          borderRadius: '12px',
                          fontSize: '12px',
                        }}
                        formatter={(value: number) => [(value / 1000).toFixed(0) + 'K', t('admin:tokens')]}
                      />
                      <Line type="monotone" dataKey="tokens" stroke="#3b82f6" strokeWidth={2} dot={false} name={t('admin:tokens')} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}

            {stats.model_distribution.length > 0 && (
              <div>
                <h4 className="text-sm font-medium text-textPrimary mb-2">{t('admin:keyStatsModelDist')}</h4>
                <div className="bg-canvas rounded-card border border-border p-3">
                  <ResponsiveContainer width="100%" height={220}>
                    <PieChart>
                      <Pie
                        data={stats.model_distribution}
                        dataKey="tokens"
                        nameKey="model"
                        cx="50%"
                        cy="50%"
                        outerRadius={80}
                        label={({ model, percent }) => model + ' ' + (percent * 100).toFixed(0) + '%'}
                        labelLine
                      >
                        {stats.model_distribution.map((_, idx) => (
                          <Cell key={idx} fill={COLORS[idx % COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip
                        contentStyle={{
                          backgroundColor: 'var(--color-elevated)',
                          border: '1px solid var(--color-border)',
                          borderRadius: '12px',
                          fontSize: '12px',
                        }}
                        formatter={(value: number) => [(value / 1000).toFixed(0) + 'K', t('admin:tokens')]}
                      />
                      <Legend />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </Dialog>
  )
}
