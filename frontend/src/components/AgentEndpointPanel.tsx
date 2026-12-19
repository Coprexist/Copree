import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Loader2, Pencil, Plus, Server, Trash2 } from 'lucide-react'
import { api, errorText } from '../api/client'
import { useLang, useT } from '../i18n/I18nContext'
import { Badge, Button, EmptyState, confirmAsync } from './ui'
import { formatRelativeTime } from '../utils/time'
import { findActiveEndpoint } from '../utils/agentEndpoint'
import EndpointFormDialog from './agent-endpoint/EndpointFormDialog'
import type { AgentEndpointRow } from './agent-endpoint/types'

/**
 * 外驻本体（AI 详情页的一个页签）
 *
 * 这只 AI 可以不在平台跑：把本体驻到用户自己的运行时，那边拿着令牌驱动它。
 * 方向与「通道」相反——通道把外面的消息接进来，外驻把这只 AI 送出去。
 *
 * 本组件只负责列表、撤销与打开配置弹窗：创建与修改由 EndpointFormDialog 承担，
 * 与访问令牌页共用同一个表单组件，字段说明、校验与布局只有一处来源。
 * 令牌生成、作用域校验、工具准入都在平台侧（app/services/agent_endpoint）。
 */

function reasonOf(e: unknown, fallback: string): string {
  return errorText((e as { detail?: unknown })?.detail ?? e, fallback)
}

interface AgentEndpointPanelProps {
  agentId: number
  /** 从访问令牌页跳转过来时自动打开创建弹窗；地址带 ?create=1 */
  autoCreate?: boolean
  /** 处理完 ?create=1 后通知页面清理地址参数，避免刷新后再次打开弹窗 */
  onAutoCreateHandled?: () => void
}

type DialogState = { mode: 'create' } | { mode: 'edit'; endpointId: number }

export default function AgentEndpointPanel({
  agentId,
  autoCreate = false,
  onAutoCreateHandled,
}: AgentEndpointPanelProps) {
  const t = useT()
  const lang = useLang()
  const [bodies, setBodies] = useState<AgentEndpointRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [dialog, setDialog] = useState<DialogState | null>(null)
  const autoHandled = useRef(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const res = await api.get<{ endpoints: AgentEndpointRow[] }>(`/agents/${agentId}/endpoints`)
      setBodies(res.endpoints || [])
    } catch (e) {
      setError(t('agentEndpoint:loadFailed', { msg: reasonOf(e, t('common:error')) }))
    } finally {
      setLoading(false)
    }
  }, [agentId, t])

  useEffect(() => { void load() }, [load])

  const hasActive = useMemo(() => findActiveEndpoint(bodies) !== null, [bodies])

  const openCreate = useCallback(() => {
    if (hasActive) return          // 一个 AI 同时只有一个生效外驻（后端的条件唯一索引同一条规矩）
    setNotice('')
    setDialog({ mode: 'create' })
  }, [hasActive])

  const openEdit = useCallback((body: AgentEndpointRow) => {
    setNotice('')
    setDialog({ mode: 'edit', endpointId: body.id })
  }, [])

  // ?create=1：列表加载完成后判断能否创建；已有生效外驻时停在已有外驻的提示上。
  useEffect(() => {
    if (!autoCreate) {
      autoHandled.current = false
      return
    }
    if (loading || autoHandled.current) return
    autoHandled.current = true
    if (!hasActive && !error) openCreate()
    onAutoCreateHandled?.()
  }, [autoCreate, loading, hasActive, error, openCreate, onAutoCreateHandled])

  const revoke = useCallback(async (body: AgentEndpointRow) => {
    const ok = await confirmAsync({
      title: t('agentEndpoint:revokeTitle'),
      message: t('agentEndpoint:revokeConfirm', { name: body.name }),
      danger: true,
    })
    if (!ok) return
    setNotice('')
    try {
      await api.delete(`/agents/${agentId}/endpoints/${body.id}`)
      await load()
    } catch (e) {
      setError(t('agentEndpoint:revokeFailed', { msg: reasonOf(e, t('common:error')) }))
    }
  }, [agentId, load, t])

  const scopeLabel = (scope: AgentEndpointRow['tool_scope']) => {
    if (scope === 'minimal') return t('agentEndpoint:scopeMinimal')
    // none 只能从 API 创建出来（界面不提供）：列表要如实显示，不能假装是「全部工具」
    if (scope === 'none') return t('agentEndpoint:scopeNone')
    return t('agentEndpoint:scopeAll')
  }

  return (
    <div className="space-y-4">
      <section className="card p-4 space-y-3">
        <div className="flex items-start justify-between gap-3">
          <div className="space-y-1">
            <h3 className="text-sm font-semibold text-textPrimary">{t('agentEndpoint:title')}</h3>
            <p className="max-w-2xl text-xs leading-relaxed text-textSecondary">
              {t('agentEndpoint:desc')}
            </p>
            <p className="max-w-2xl text-xs leading-relaxed text-textMuted">
              {t('agentEndpoint:descBoundary')}
            </p>
          </div>
          {hasActive ? (
            <span className="max-w-[16rem] text-right text-xs leading-relaxed text-textMuted">
              {t('agentEndpoint:createBlocked')}
            </span>
          ) : (
            <Button size="sm" icon={<Plus size={14} />} onClick={openCreate}>
              {t('agentEndpoint:create')}
            </Button>
          )}
        </div>

        {error && <p className="text-xs text-rose-400">{error}</p>}
        {notice && <p className="text-xs text-mint-400">{notice}</p>}

        {loading ? (
          <div className="flex items-center justify-center py-8 text-textMuted">
            <Loader2 size={18} className="animate-spin" />
          </div>
        ) : bodies.length === 0 ? (
          <EmptyState
            icon={Server}
            title={t('agentEndpoint:emptyTitle')}
            description={t('agentEndpoint:emptyDesc')}
            action={{ label: t('agentEndpoint:emptyAction'), onClick: openCreate }}
          />
        ) : (
          <ul className="divide-y divide-border/50">
            {bodies.map((body) => (
              <li key={body.id} className="flex items-start gap-3 py-3">
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="truncate text-sm font-medium text-textPrimary">{body.name}</span>
                    {body.revoked_at
                      ? <Badge tone="muted">{t('agentEndpoint:revoked')}</Badge>
                      : <Badge tone="mint">{t('agentEndpoint:active')}</Badge>}
                    {!body.revoked_at && body.online && (
                      <Badge tone="mint">{t('agentEndpoint:ringOnline')}</Badge>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-textMuted">
                    <span className="font-mono">{body.token_prefix}…</span>
                    <span>
                      {body.scope_group_name
                        || (body.scope_group_id ? `#${body.scope_group_id}` : t('agentEndpoint:notBound'))}
                    </span>
                    <span>{scopeLabel(body.tool_scope)}</span>
                    <span>
                      {body.last_seen_at
                        ? t('agentEndpoint:lastSeen', { time: formatRelativeTime(body.last_seen_at, lang) })
                        : t('agentEndpoint:never')}
                    </span>
                  </div>
                </div>
                {!body.revoked_at && (
                  <div className="flex shrink-0 items-center gap-1.5">
                    <Button
                      variant="ghost" size="xs" icon={<Pencil size={13} />}
                      onClick={() => openEdit(body)}
                    >
                      {t('agentEndpoint:edit')}
                    </Button>
                    <Button
                      variant="ghost" size="xs" icon={<Trash2 size={14} />}
                      onClick={() => revoke(body)}
                    >
                      {t('agentEndpoint:revoke')}
                    </Button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      {hasActive && (
        <section className="card p-4 space-y-1.5">
          <h3 className="text-sm font-semibold text-textPrimary">
            {t('agentEndpoint:ringTitle')}
          </h3>
          <p className="max-w-2xl text-xs leading-relaxed text-textSecondary">
            {t('agentEndpoint:ringDesc')}
          </p>
          <p className="max-w-2xl text-xs leading-relaxed text-textMuted">
            {t('agentEndpoint:ringHow')}
          </p>
        </section>
      )}

      {dialog && (
        <EndpointFormDialog
          agentId={agentId}
          endpointId={dialog.mode === 'edit' ? dialog.endpointId : null}
          onClose={() => setDialog(null)}
          onChanged={(kind) => {
            void load()
            if (kind === 'updated') setNotice(t('agentEndpoint:saved'))
          }}
        />
      )}
    </div>
  )
}
