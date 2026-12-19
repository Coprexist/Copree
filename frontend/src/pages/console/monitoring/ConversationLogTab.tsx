import { useState, useEffect } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../../../api/client'
import { useT } from '../../../i18n/I18nContext'
import { Settings, Bot, Eye, Loader2, Save, Sliders } from 'lucide-react'
import Toggle from '../../../components/Toggle'
import { Button, Slider, UnderlineTabs } from '../../../components/ui'
import LogBrowser from '../../../components/shared/LogBrowser'
import { notifyFail } from '../../../utils/toast'

interface GlobalConfig {
  max_conversation_logs: number
  default_user_conversation_logs: number
  default_user_log_access: boolean
  default_delay_reply_enabled: boolean
  compression_threshold: number
  idle_threshold_percent: number | null
  compress_target_percent: number | null
  // 增量门槛：量纲是 token（不是比例）。null = 用后端默认（10000）
  compact_increment_tokens: number | null
  // 保留策略旋钮：null = 用后端代码默认（占位提示「留空 = 用默认」）
  idle_keep: number | null
  aged_keep: number | null
  idle_days: number | null
  aged_days: number | null
}

/** 保留策略的四个旋钮（label 是三语 key；与后端 _KEEP_KNOBS 同名同序） */
const KEEP_KNOBS = [
  { field: 'idle_keep', label: 'admin:convlogIdleKeep', max: 500 },
  { field: 'aged_keep', label: 'admin:convlogAgedKeep', max: 500 },
  { field: 'idle_days', label: 'admin:convlogIdleDays', max: 365 },
  { field: 'aged_days', label: 'admin:convlogAgedDays', max: 365 },
] as const

interface AgentSettings {
  agent_id: number
  conversation_logs_limit: number | null
  user_can_view_logs: boolean | null
  effective_limit: number
  effective_user_access: boolean
  system_max: number
  system_default_access: boolean
}

interface AgentOption {
  id: number
  name: string
}

export default function ConversationLogTab() {
  const t = useT()
  const [section, setSection] = useState<'config' | 'agents' | 'viewer'>('config')
  const [config, setConfig] = useState<GlobalConfig | null>(null)
  const [configLoading, setConfigLoading] = useState(true)
  const [configSaving, setConfigSaving] = useState(false)

  // Per-agent
  const [agents, setAgents] = useState<AgentOption[]>([])
  const [agentSearch, setAgentSearch] = useState('')
  const [agentSearching, setAgentSearching] = useState(false)
  const [selectedAgentId, setSelectedAgentId] = useState<number | null>(null)
  const [agentSettings, setAgentSettings] = useState<AgentSettings | null>(null)
  const [agentLimit, setAgentLimit] = useState('')
  const [agentAccess, setAgentAccess] = useState<boolean | null>(null)
  const [agentSaving, setAgentSaving] = useState(false)

  // Log viewer
  // ?agent=<id>：从 AI 详情的「请求链路 →」进来时直接定位到那个 AI（默认展开最新一条）
  const [searchParams] = useSearchParams()
  const [viewAgentId, setViewAgentId] = useState<number | null>(() => {
    const raw = searchParams.get('agent')
    const id = raw ? parseInt(raw, 10) : NaN
    return Number.isFinite(id) ? id : null
  })


  // ── Load global config ──
  useEffect(() => {
    api.get<GlobalConfig>('/admin/conversation-log/config')
      .then(setConfig)
      .catch(console.error)
      .finally(() => setConfigLoading(false))
  }, [])

  // ── Load agent list（支持搜索）──
  const loadAgents = async (search = '') => {
    setAgentSearching(true)
    try {
      const res = await api.get<{items: any[]}>(`/admin/agents?page_size=100${search ? `&search=${encodeURIComponent(search)}` : ''}`)
      setAgents((res.items || []).map((a: any) => ({ id: a.id, name: a.name })))
    } catch { /* ignore */ }
    finally { setAgentSearching(false) }
  }
  useEffect(() => { loadAgents() }, [])

  // ── Load per-agent settings ──
  useEffect(() => {
    if (!selectedAgentId) return
    api.get<AgentSettings>(`/admin/conversation-log/agents/${selectedAgentId}/settings`)
      .then(s => {
        setAgentSettings(s)
        setAgentLimit(s.conversation_logs_limit?.toString() || '')
        setAgentAccess(s.user_can_view_logs)
      })
      .catch(console.error)
  }, [selectedAgentId])

  // ── Save global config ──
  const saveConfig = async () => {
    if (!config) return
    setConfigSaving(true)
    try {
      const updated = await api.put<GlobalConfig>('/admin/conversation-log/config', {
        max_conversation_logs: config.max_conversation_logs,
        default_user_conversation_logs: config.default_user_conversation_logs,
        default_user_log_access: config.default_user_log_access,
        default_delay_reply_enabled: config.default_delay_reply_enabled,
        compression_threshold: config.compression_threshold,
        idle_threshold_percent: config.idle_threshold_percent,
        compress_target_percent: config.compress_target_percent,
        compact_increment_tokens: config.compact_increment_tokens,
      })
      setConfig(updated)
    } catch (err: any) { notifyFail(err.message) }
    finally { setConfigSaving(false) }
  }

  // ── Save per-agent settings ──
  const saveAgentSettings = async () => {
    if (!selectedAgentId) return
    setAgentSaving(true)
    try {
      const body: any = {}
      const limit = parseInt(agentLimit)
      if (!isNaN(limit) && limit > 0) body.conversation_logs_limit = limit
      else if (agentLimit === '') body.conversation_logs_limit = null  // reset to default
      if (agentAccess !== null) body.user_can_view_logs = agentAccess
      const updated = await api.put<AgentSettings>(`/admin/conversation-log/agents/${selectedAgentId}/settings`, body)
      setAgentSettings(updated)
    } catch (err: any) { notifyFail(err.message) }
    finally { setAgentSaving(false) }
  }

  return (
    <div className="flex flex-col gap-6">
      {/* 二级页签用站内那套下划线切换（与「用量分析」同款），不自拼药丸按钮 */}
      <UnderlineTabs
        items={[
          { key: 'config', label: t('admin:convlogGlobal'), icon: <Settings size={14} /> },
          { key: 'agents', label: t('admin:convlogPerAgent'), icon: <Sliders size={14} /> },
          { key: 'viewer', label: t('admin:convlogViewer'), icon: <Eye size={14} /> },
        ]}
        value={section}
        onChange={setSection}
      />

    {/* ── Global Config ── */}
    {section === 'config' && (
      <div className="card card-pad-lg">
        <h3 className="text-sm font-semibold text-textPrimary mb-4 flex items-center gap-2">
          <Settings size={16} className="text-primary-400" /> {t('admin:convlogConfigTitle')}
        </h3>
        {configLoading ? (
          <div className="flex justify-center py-8"><Loader2 className="animate-spin" size={20} /></div>
        ) : config ? (
          <div className="space-y-4">
            <div>
              <label className="block text-xs font-medium text-textSecondary mb-1">{t('admin:convlogHardLimit')}</label>
              <input
                type="number" min={1} max={500}
                value={config.max_conversation_logs}
                onChange={e => setConfig({ ...config, max_conversation_logs: parseInt(e.target.value) || 30 })}
                className="field"
              />
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {KEEP_KNOBS.map(({ field, label, max }) => (
                <div key={field}>
                  <label className="block text-xs font-medium text-textSecondary mb-1">{t(label)}</label>
                  <input
                    type="number" min={1} max={max}
                    value={config[field] ?? ''}
                    placeholder={t('admin:convlogKnobDefault')}
                    onChange={e => setConfig({
                      ...config,
                      [field]: e.target.value === '' ? null : parseInt(e.target.value),
                    } as GlobalConfig)}
                    className="field"
                  />
                </div>
              ))}
            </div>
            <div>
              <label className="block text-xs font-medium text-textSecondary mb-1">{t('admin:convlogDefaultLimit')}</label>
              <input
                type="number" min={1} max={config.max_conversation_logs}
                value={config.default_user_conversation_logs}
                onChange={e => setConfig({ ...config, default_user_conversation_logs: parseInt(e.target.value) || 20 })}
                className="field"
              />
            </div>
            <div className="flex items-center justify-between">
              <label className="text-xs font-medium text-textSecondary">{t('admin:convlogDefaultAccess')}</label>
              <Toggle checked={config.default_user_log_access} onChange={(v) => setConfig({ ...config, default_user_log_access: v })} />
            </div>
            <div className="flex items-center justify-between">
              <div>
                <label className="text-xs font-medium text-textSecondary">{t('admin:convlogDefaultDelay')}</label>
                <p className="text-3xs text-textMuted mt-0.5">{t('admin:convlogDefaultDelayDesc')}</p>
              </div>
              <Toggle checked={config.default_delay_reply_enabled} onChange={(v) => setConfig({ ...config, default_delay_reply_enabled: v })} />
            </div>
            <div>
              <label className="block text-xs font-medium text-textSecondary mb-1">
                {t('admin:convlogCompressThreshold')} ({config.compression_threshold || 60}%)
              </label>
              <Slider
                min={5} max={100} step={5}
                value={config.compression_threshold || 60}
                onChange={v => setConfig({ ...config, compression_threshold: v })}
              />
              <p className="text-3xs text-textMuted mt-0.5">{t('admin:convlogCompressThresholdDesc')}</p>
            </div>
            <div>
              <label className="block text-xs font-medium text-textSecondary mb-1">
                {t('admin:convlogIdleThreshold')} ({config.idle_threshold_percent ?? 17}%)
              </label>
              <Slider
                min={1} max={99}
                value={config.idle_threshold_percent ?? 17}
                onChange={v => setConfig({ ...config, idle_threshold_percent: v })}
              />
              <p className="text-3xs text-textMuted mt-0.5">{t('admin:convlogIdleThresholdDesc')}</p>
            </div>
            <div>
              <label className="block text-xs font-medium text-textSecondary mb-1">
                {t('admin:convlogTargetPercent')} ({config.compress_target_percent ?? 20}%)
              </label>
              <Slider
                min={1} max={99}
                value={config.compress_target_percent ?? 20}
                onChange={v => setConfig({ ...config, compress_target_percent: v })}
              />
              <p className="text-3xs text-textMuted mt-0.5">{t('admin:convlogTargetPercentDesc')}</p>
            </div>
            <div>
              <label className="block text-xs font-medium text-textSecondary mb-1">
                {t('admin:convlogIncrement')}
              </label>
              {/* 量纲是 token，不是百分比：与上面三个滑块不同族，用数字框
                  （滑块 1K-200K 的粒度会把 1 万这种常用值划得没法选） */}
              <input
                type="number"
                min={1000}
                max={200000}
                step={1000}
                placeholder="10000"
                value={config.compact_increment_tokens ?? ''}
                onChange={e => setConfig({
                  ...config,
                  compact_increment_tokens: e.target.value === '' ? null : parseInt(e.target.value, 10),
                })}
                className="field"
              />
              <p className="text-3xs text-textMuted mt-0.5">{t('admin:convlogIncrementDesc')}</p>
            </div>
            <button
              onClick={saveConfig}
              disabled={configSaving}
              className="btn btn-md btn-primary gap-2"
            >
              <Save size={14} /> {configSaving ? t('common:saving') : t('admin:saveConfig')}
            </button>
          </div>
        ) : null}
      </div>
    )}

    {/* ── Per-Agent Settings ── */}
    {section === 'agents' && (
      <div className="card card-pad-lg">
        <h3 className="text-sm font-semibold text-textPrimary mb-4 flex items-center gap-2">
          <Bot size={16} className="text-primary-400" /> {t('admin:perAgentSettings')}
        </h3>
        <div className="space-y-4">
          <div>
            <label className="block text-xs font-medium text-textSecondary mb-1">{t('admin:selectAi')}</label>
            <div className="relative">
              <div className="flex gap-2">
                <input
                  type="text"
                  value={agentSearch}
                  onChange={e => {
                    setAgentSearch(e.target.value)
                    loadAgents(e.target.value)
                  }}
                  placeholder={t('admin:searchAiPlaceholder')}
                  className="field flex-1 min-w-0"
                />
                <select
                  value={selectedAgentId || ''}
                  onChange={e => setSelectedAgentId(e.target.value ? parseInt(e.target.value) : null)}
                  className="field w-full min-w-0"
                >
                  <option value="">{t('admin:selectAiPlaceholder')}</option>
                  {agentSearching ? (
                    <option disabled>{t('common:loading')}</option>
                  ) : (
                    agents.map(a => (
                      <option key={a.id} value={a.id}>{a.name} (ID: {a.id})</option>
                    ))
                  )}
                </select>
              </div>
            </div>
          </div>

          {agentSettings && (
            <>
              <div
                className="p-3 rounded-control bg-canvas text-xs text-textSecondary"
                dangerouslySetInnerHTML={{
                  __html: t('admin:currentEffective')
                    .replace('{retention}', `<b class="text-textPrimary">${agentSettings.effective_limit}</b>`)
                    .replace('{access}', `<b class="${agentSettings.effective_user_access ? 'text-mint-400' : 'text-rose-400'}">${agentSettings.effective_user_access ? t('common:enabled') : t('common:disabled')}</b>`)
                }}
              />
              <div>
                <label className="block text-xs font-medium text-textSecondary mb-1">
                  {t('admin:retentionLimit').replace('{max}', String(agentSettings.system_max))}
                </label>
                <input
                  type="number" min={1} max={agentSettings.system_max}
                  value={agentLimit}
                  onChange={e => setAgentLimit(e.target.value)}
                  placeholder={t('admin:retentionLimit').replace('{max}', String(agentSettings.system_max))}
                  className="field"
                />
              </div>
              <div className="flex items-center justify-between">
                <label className="text-xs font-medium text-textSecondary">
                  {t('admin:allowUserViewLogs')}
                  <span className="text-textMuted ml-1">（{agentSettings.system_default_access ? t('admin:defaultOn') : t('admin:defaultOff')}）</span>
                </label>
                {/* ui-standard-ignore: 三态开关（开/关/继承），Toggle 只有两态 */}
                <button
                  onClick={() => {
                    if (agentAccess === null) setAgentAccess(true)
                    else if (agentAccess === true) setAgentAccess(false)
                    else setAgentAccess(null)
                  }}
                  className={`relative w-12 h-6 rounded-full transition-colors flex-shrink-0 ml-3 ${
                    agentAccess === true ? 'bg-mint-400' :
                    agentAccess === false ? 'bg-rose-400' :
                    'bg-border'
                  }`}
                >
                  <span className={`absolute top-0.5 w-5 h-5 rounded-full bg-white transition-transform ${
                    agentAccess === true ? 'translate-x-6' :
                    agentAccess === false ? 'translate-x-0.5' :
                    'translate-x-[14px] opacity-50'
                  }`} />
                </button>
              </div>
              <div className="form-actions">
                <Button
                  icon={<Save size={14} />}
                  disabled={agentSaving}
                  loading={agentSaving}
                  onClick={saveAgentSettings}
                >
                  {agentSaving ? t('common:saving') : t('admin:saveSettings')}
                </Button>
              </div>
            </>
          )}
        </div>
      </div>
    )}

    {/* ── Log Viewer ── */}
    {section === 'viewer' && (
      <div className="space-y-4">
        <div className="flex items-center gap-2">
          <input
            type="text"
            value={agentSearch}
            onChange={e => {
              setAgentSearch(e.target.value)
              loadAgents(e.target.value)
            }}
            placeholder={t('admin:searchAiPlaceholder')}
            className="field flex-1 min-w-0"
          />
          <select
            value={viewAgentId || ''}
            onChange={e => setViewAgentId(e.target.value ? parseInt(e.target.value) : null)}
            className="field field-inline"
          >
            <option value="">{t('admin:selectAiPlaceholder')}</option>
            {agentSearching ? (
              <option disabled>{t('common:loading')}</option>
            ) : (
              agents.map(a => (
                <option key={a.id} value={a.id}>{a.name}</option>
              ))
            )}
          </select>
        </div>

        {/* 状态帧一览 → 某段状态的请求体与历史；当前在哪一步写在 URL 上 */}
        {viewAgentId ? (
          <LogBrowser agentId={viewAgentId} basePath="/admin/conversation-log" />
        ) : (
          <p className="text-sm text-textMuted py-4 text-center">{t('admin:selectAiPlaceholder')}</p>
        )}
      </div>
    )}
    </div>
  )
}
