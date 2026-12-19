import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Bot, ChevronRight, Key, Loader2, Pencil, Plus, RotateCcw, Settings } from 'lucide-react'
import { api, errorText } from '../../api/client'
import { useT } from '../../i18n/I18nContext'
import { NOTICE_BOX_CLASS, useNotice } from '../../hooks/useNotice'
import { fmtDateTime } from '../../utils/time'
import { findActiveEndpoint, mcpEndpointUrl } from '../../utils/agentEndpoint'
import { Button, EmptyState, Modal, PasswordInput } from '../ui'
import CopyValueField from '../agent-endpoint/CopyValueField'
import EndpointFormDialog from '../agent-endpoint/EndpointFormDialog'

/**
 * 设置页「访问令牌」标签：外驻令牌列表、编辑、新增入口与使用说明。
 *
 * 样式全部走 index.css 的语义类（.card 由外层给、.chip 标状态、.btn 走 Button 组件、
 * .field 走 PasswordInput），页面里不拼第二套外观。
 *
 * 撤销必须重新验密码：先 `POST /tokens/reauth` 换一张 5 分钟票据，再带
 * `X-Confirm-Ticket` 调 DELETE。票据只活在这个组件的 state 里，用完即弃，
 * 不写 localStorage——写进去等于把「能撤销令牌」这件事变成一段可被 XSS 读走的字符串。
 *
 * 编辑外驻与 AI 详情页共用 EndpointFormDialog 与 EndpointFields，两处的字段、提示与
 * 对齐规则只有一处来源。
 */

interface TokenItem {
  type: 'endpoint' | 'user'
  id: number
  name: string
  prefix: string
  agent: { id: number; name: string } | null
  scopes: string[] | null
  last_used_at: string | null
  expires_at: string | null
  status: 'active' | 'revoked' | 'expired'
  created_at: string
  revoked_at: string | null
}

interface AgentOption {
  id: number
  name: string
}

interface BlockedPick {
  agent: AgentOption
  endpointName: string
}

const STATUS_CHIP: Record<TokenItem['status'], string> = {
  active: 'chip chip-mint',
  revoked: 'chip chip-rose',
  expired: 'chip chip-muted',
}

const STATUS_KEY: Record<TokenItem['status'], string> = {
  active: 'tokens:statusActive',
  revoked: 'tokens:statusRevoked',
  expired: 'tokens:statusExpired',
}

function reasonOf(e: unknown, fallback: string): string {
  return errorText((e as { detail?: unknown })?.detail ?? e, fallback)
}

export default function TokensSection() {
  const t = useT()
  const navigate = useNavigate()
  const { notice, ok, fail } = useNotice()
  const [tokens, setTokens] = useState<TokenItem[] | null>(null)
  const [loading, setLoading] = useState(true)
  const [target, setTarget] = useState<TokenItem | null>(null)
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [editing, setEditing] = useState<TokenItem | null>(null)
  const [creating, setCreating] = useState<AgentOption | null>(null)
  const [pickerOpen, setPickerOpen] = useState(false)
  const [pickerAgents, setPickerAgents] = useState<AgentOption[] | null>(null)
  const [pickerLoading, setPickerLoading] = useState(false)
  const [pickerError, setPickerError] = useState('')
  const [pickerBusyId, setPickerBusyId] = useState<number | null>(null)
  const [pickerBlocked, setPickerBlocked] = useState<BlockedPick | null>(null)

  const mcpUrl = mcpEndpointUrl(window.location.origin)

  const load = useCallback(async () => {
    try {
      const data = await api.get<{ tokens: TokenItem[] }>('/tokens?limit=100')
      setTokens(data.tokens)
    } catch {
      fail(t('tokens:loadFailed'))
    } finally {
      setLoading(false)
    }
  }, [fail, t])

  useEffect(() => { void load() }, [load])

  const closeDialog = () => {
    setTarget(null)
    setPassword('')
  }

  const submitRevoke = async () => {
    if (!target || !password) return
    setBusy(true)
    try {
      const { confirm_ticket } = await api.post<{ confirm_ticket: string }>(
        '/tokens/reauth', { password, purpose: 'token_write' })
      await api.delete(`/tokens/endpoint/${target.id}`, { 'X-Confirm-Ticket': confirm_ticket })
      ok(t('tokens:revoked'))
      closeDialog()
      await load()
    } catch (e) {
      // 密码错与其它失败分开说：否则用户会以为是令牌出了问题，反复点
      const message = e instanceof Error ? e.message : ''
      fail(message.includes('密码') ? t('tokens:passwordWrong') : message || t('tokens:loadFailed'))
    } finally {
      setBusy(false)
    }
  }

  const loadPickerAgents = useCallback(async () => {
    setPickerLoading(true)
    setPickerError('')
    try {
      const rows = await api.get<AgentOption[]>('/agents')
      setPickerAgents((Array.isArray(rows) ? rows : []).map((row) => ({ id: row.id, name: row.name })))
    } catch (e) {
      setPickerAgents(null)
      setPickerError(t('tokens:agentListFailed', { msg: reasonOf(e, t('common:error')) }))
    } finally {
      setPickerLoading(false)
    }
  }, [t])

  const openPicker = () => {
    setPickerOpen(true)
    setPickerBlocked(null)
    setPickerError('')
    setPickerAgents(null)
    void loadPickerAgents()
  }

  const goEndpointTab = (agentId: number) => {
    setPickerOpen(false)
    navigate(`/agents/${agentId}?tab=endpoint`)
  }

  const pickAgent = async (agent: AgentOption) => {
    if (pickerBusyId !== null) return
    setPickerBusyId(agent.id)
    setPickerError('')
    setPickerBlocked(null)
    try {
      const res = await api.get<{ endpoints: { name: string; revoked_at: string | null }[] }>(
        `/agents/${agent.id}/endpoints`,
      )
      const active = findActiveEndpoint(res.endpoints || [])
      if (active) {
        setPickerBlocked({ agent, endpointName: active.name })
        return
      }
      setPickerOpen(false)
      setCreating(agent)
    } catch (e) {
      setPickerError(t('tokens:checkFailed', { msg: reasonOf(e, t('common:error')) }))
    } finally {
      setPickerBusyId(null)
    }
  }

  return (
    <div>
      <div className="mb-4 flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="mb-1 flex items-center gap-2">
            <Key size={18} className="text-primary-400" />
            <h2 className="font-semibold text-textPrimary">{t('tokens:title')}</h2>
          </div>
          <p className="text-xs text-textMuted">{t('tokens:desc')}</p>
        </div>
        <Button size="sm" icon={<Plus size={14} />} onClick={openPicker}>
          {t('tokens:addEndpoint')}
        </Button>
      </div>

      {notice && (
        <div className={`mb-3 px-3 py-2 rounded-control text-xs ${NOTICE_BOX_CLASS[notice.tone]}`}>
          {notice.text}
        </div>
      )}

      {loading && (
        <div className="flex items-center gap-2 py-8 justify-center text-textMuted text-sm">
          <Loader2 size={16} className="animate-spin" />
          {t('common:loading')}
        </div>
      )}

      {!loading && tokens?.length === 0 && (
        <EmptyState
          icon={Key}
          title={t('tokens:emptyTitle')}
          description={t('tokens:emptyDesc')}
          action={{ label: t('tokens:addEndpoint'), onClick: openPicker }}
        />
      )}

      {!loading && (tokens?.length ?? 0) > 0 && (
        <div className="space-y-2">
          {tokens!.map((token) => (
            <div
              key={`${token.type}-${token.id}`}
              className="flex flex-wrap items-center gap-x-4 gap-y-1.5 p-3 rounded-card border border-border bg-canvas/50"
            >
              <div className="flex items-center gap-2 min-w-0">
                <span className={`chip ${token.type === 'endpoint' ? 'chip-primary' : 'chip-accent'}`}>
                  {t(token.type === 'endpoint' ? 'tokens:typeEndpoint' : 'tokens:typeUser')}
                </span>
                <span className="text-sm font-medium text-textPrimary truncate">{token.name}</span>
              </div>

              <span className="font-mono text-xs text-textMuted">{token.prefix}</span>

              {token.agent && (
                <span className="text-xs text-textSecondary">
                  {t('tokens:colAgent')}：{token.agent.name}
                </span>
              )}

              {token.type === 'endpoint' && (
                <span className="text-xs text-textSecondary">{t('tokens:protocolFixed')}</span>
              )}

              <span className="text-xs text-textMuted">
                {t('tokens:colLastUsed')}：{token.last_used_at ? fmtDateTime(token.last_used_at) : t('tokens:neverUsed')}
              </span>

              <span className={STATUS_CHIP[token.status]}>{t(STATUS_KEY[token.status])}</span>

              <div className="ml-auto flex flex-wrap items-center justify-end gap-1.5">
                {token.type === 'endpoint' && token.status === 'active' && (
                  <Button
                    variant="ghost"
                    size="xs"
                    icon={<Pencil size={12} />}
                    onClick={() => setEditing(token)}
                  >
                    {t('tokens:edit')}
                  </Button>
                )}
                {token.type === 'endpoint' && token.agent && (
                  <Button
                    variant="ghost"
                    size="xs"
                    icon={<Settings size={12} />}
                    onClick={() => navigate(`/agents/${token.agent!.id}?tab=endpoint`)}
                  >
                    {t('tokens:manageEndpoint')}
                  </Button>
                )}
                {token.type === 'endpoint' && token.status === 'active' && (
                  <Button
                    variant="outline-danger"
                    size="xs"
                    icon={<RotateCcw size={12} />}
                    onClick={() => setTarget(token)}
                  >
                    {t('tokens:revoke')}
                  </Button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      <section className="mt-5 space-y-3 border-t border-border/60 pt-4">
        <h3 className="text-sm font-semibold text-textPrimary">{t('tokens:guideTitle')}</h3>
        <p className="text-xs leading-relaxed text-textSecondary">{t('tokens:guideIntro')}</p>
        <ol className="list-decimal space-y-1.5 pl-4 text-xs leading-relaxed text-textSecondary">
          <li>{t('tokens:guideStepMcp')}</li>
          <li>{t('tokens:guideStepAuth')}</li>
          <li>{t('tokens:guideStepTokenOnce')}</li>
          <li>{t('tokens:guideStepEdit')}</li>
          <li>{t('tokens:guideStepLimit')}</li>
        </ol>
        <CopyValueField label={t('agentEndpoint:mcpUrl')} value={mcpUrl} />
      </section>

      <Modal
        open={target !== null}
        onClose={closeDialog}
        title={t('tokens:revokeTitle')}
        size="sm"
        footer={(
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={closeDialog}>{t('common:cancel')}</Button>
            <Button variant="danger" loading={busy} disabled={!password} onClick={submitRevoke}>
              {busy ? t('tokens:revoking') : t('tokens:confirmRevoke')}
            </Button>
          </div>
        )}
      >
        <div className="space-y-3">
          <p className="text-sm text-textPrimary">
            {target?.name}
            <span className="font-mono text-xs text-textMuted ml-2">{target?.prefix}</span>
          </p>
          <p className="text-xs text-textMuted">
            {t('tokens:revokeDesc')}<br />{t('tokens:revokeIrreversible')}
          </p>
          <label className="block text-xs font-medium text-textSecondary">
            {t('tokens:passwordLabel')}
            <PasswordInput
              className="mt-1"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={t('tokens:passwordPlaceholder')}
              autoComplete="current-password"
              onKeyDown={(e) => { if (e.key === 'Enter') void submitRevoke() }}
            />
          </label>
        </div>
      </Modal>

      <Modal
        open={pickerOpen}
        onClose={() => setPickerOpen(false)}
        title={t('tokens:addEndpoint')}
        footer={(
          <div className="flex justify-end">
            <Button variant="outline" onClick={() => setPickerOpen(false)}>{t('common:close')}</Button>
          </div>
        )}
      >
        <div className="space-y-3">
          <p className="text-xs leading-relaxed text-textMuted">{t('tokens:addEndpointDesc')}</p>

          {pickerBlocked && (
            <div className="flex items-start justify-between gap-3 rounded-card border border-accent-500/30 bg-accent-500/10 p-3">
              <div className="min-w-0 space-y-1 text-xs leading-relaxed text-textSecondary">
                <p className="font-medium text-textPrimary">{t('tokens:blockedTitle')}</p>
                <p>{t('tokens:blockedDesc', {
                  agent: pickerBlocked.agent.name,
                  endpoint: pickerBlocked.endpointName,
                })}</p>
              </div>
              <Button
                variant="outline"
                size="xs"
                onClick={() => goEndpointTab(pickerBlocked.agent.id)}
              >
                {t('tokens:goManage')}
              </Button>
            </div>
          )}

          {pickerError && (
            <div className="space-y-2">
              <p className="text-xs text-rose-400">{pickerError}</p>
              {pickerAgents === null && !pickerLoading && (
                <Button variant="outline" size="xs" onClick={() => void loadPickerAgents()}>
                  {t('common:retry')}
                </Button>
              )}
            </div>
          )}

          {pickerLoading ? (
            <div className="flex items-center justify-center py-8 text-textMuted">
              <Loader2 size={18} className="animate-spin" />
            </div>
          ) : pickerAgents !== null && pickerAgents.length === 0 ? (
            <EmptyState
              icon={Bot}
              title={t('tokens:pickerEmptyTitle')}
              description={t('tokens:pickerEmptyDesc')}
              action={{
                label: t('tokens:goAgents'),
                onClick: () => {
                  setPickerOpen(false)
                  navigate('/agents')
                },
              }}
            />
          ) : (pickerAgents?.length ?? 0) > 0 && (
            <div className="-mx-1 max-h-80 divide-y divide-border/50 overflow-y-auto">
              {pickerAgents!.map((agent) => (
                <Button
                  key={agent.id}
                  variant="ghost"
                  className="w-full justify-start px-2"
                  disabled={pickerBusyId !== null}
                  onClick={() => void pickAgent(agent)}
                >
                  <span className="flex min-w-0 flex-1 items-center justify-between gap-2">
                    <span className="truncate text-sm font-normal text-textPrimary">{agent.name}</span>
                    {pickerBusyId === agent.id
                      ? <Loader2 size={14} className="shrink-0 animate-spin text-textMuted" />
                      : <ChevronRight size={14} className="shrink-0 text-textMuted" />}
                  </span>
                </Button>
              ))}
            </div>
          )}
        </div>
      </Modal>

      {editing?.agent && (
        <EndpointFormDialog
          agentId={editing.agent.id}
          endpointId={editing.id}
          onClose={() => setEditing(null)}
          onChanged={(kind) => {
            if (kind === 'updated') ok(t('agentEndpoint:saved'))
            void load()
          }}
        />
      )}

      {creating && (
        <EndpointFormDialog
          agentId={creating.id}
          endpointId={null}
          onClose={() => setCreating(null)}
          onChanged={(kind) => {
            if (kind === 'created') void load()
          }}
        />
      )}
    </div>
  )
}
