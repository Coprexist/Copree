import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Copy, Loader2, Plus, Server, Trash2 } from 'lucide-react'
import { api, errorText } from '../api/client'
import { useLang, useT } from '../i18n/I18nContext'
import { Badge, Button, DialogFooter, EmptyState, Input, Modal, Select, confirmAsync } from './ui'
import { copyText } from '../utils/clipboard'
import { formatRelativeTime } from '../utils/time'

/**
 * 外驻本体（AI 详情页的一个页签）
 *
 * 这只 AI 可以不在平台跑：把本体驻到用户自己的运行时，那边拿着令牌驱动它。
 * 方向与「通道」相反——通道把外面的消息接进来，外驻把这只 AI 送出去。
 *
 * 这里只做展示与收集输入：令牌生成、作用域校验、工具准入都在平台侧
 * （app/services/agent_endpoint），前端不复制任何判定规则。
 */

interface RemoteBody {
  id: number
  name: string
  token_prefix: string
  scope_group_id: number | null
  scope_group_name?: string | null
  tool_scope: 'all' | 'minimal' | 'none'
  created_at: string | null
  last_seen_at: string | null
  revoked_at: string | null
  /** 响铃长连接在不在（加速器在线，不是「这只 AI 在不在」） */
  online?: boolean
}

interface ScopeGroup {
  id: number
  name: string
}

/** 创建响应比列表多一个明文令牌：它只在这一次出现 */
interface IssuedBody extends RemoteBody {
  token: string
}

const EMPTY_FORM = { name: '', groupId: '', scope: 'all' as RemoteBody['tool_scope'] }

function reasonOf(e: unknown, fallback: string): string {
  return errorText((e as { detail?: unknown })?.detail ?? e, fallback)
}

export default function AgentEndpointPanel({ agentId }: { agentId: number }) {
  const t = useT()
  const lang = useLang()
  const [bodies, setBodies] = useState<RemoteBody[]>([])
  const [groups, setGroups] = useState<ScopeGroup[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [createOpen, setCreateOpen] = useState(false)
  const [form, setForm] = useState(EMPTY_FORM)
  const [creating, setCreating] = useState(false)
  const [issued, setIssued] = useState<IssuedBody | null>(null)
  const [copied, setCopied] = useState<'token' | 'url' | null>(null)
  const copyTimer = useRef<number | null>(null)

  const mcpUrl = useMemo(() => `${window.location.origin}/agent-endpoint/mcp`, [])

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const res = await api.get<{ endpoints: RemoteBody[]; groups: ScopeGroup[] }>(
        `/agents/${agentId}/endpoints`,
      )
      setBodies(res.endpoints || [])
      setGroups(res.groups || [])
    } catch (e) {
      setError(t('agentEndpoint:loadFailed', { msg: reasonOf(e, t('common:error')) }))
    } finally {
      setLoading(false)
    }
  }, [agentId, t])

  useEffect(() => {
    load()
  }, [load])

  useEffect(() => () => {
    if (copyTimer.current) window.clearTimeout(copyTimer.current)
  }, [])

  const hasActive = bodies.some((body) => !body.revoked_at)

  const openCreate = useCallback(() => {
    if (hasActive) return          // 一个 AI 同时只有一个生效外驻（后端的条件唯一索引同一条规矩）
    setForm(EMPTY_FORM)
    setError('')
    setCreateOpen(true)
  }, [hasActive])

  const submit = useCallback(async () => {
    const name = form.name.trim()
    if (!name || creating) return
    setCreating(true)
    setError('')
    try {
      const created = await api.post<IssuedBody>(`/agents/${agentId}/endpoints`, {
        name,
        scope_group_id: form.groupId ? Number(form.groupId) : null,
        tool_scope: form.scope,
      })
      setCreateOpen(false)
      setIssued(created)
      await load()
    } catch (e) {
      setError(t('agentEndpoint:createFailed', { msg: reasonOf(e, t('common:error')) }))
    } finally {
      setCreating(false)
    }
  }, [agentId, creating, form, load, t])

  const revoke = useCallback(async (body: RemoteBody) => {
    const ok = await confirmAsync({
      title: t('agentEndpoint:revokeTitle'),
      message: t('agentEndpoint:revokeConfirm', { name: body.name }),
      danger: true,
    })
    if (!ok) return
    try {
      await api.delete(`/agents/${agentId}/endpoints/${body.id}`)
      await load()
    } catch (e) {
      setError(t('agentEndpoint:loadFailed', { msg: reasonOf(e, t('common:error')) }))
    }
  }, [agentId, load, t])

  const copy = useCallback(async (kind: 'token' | 'url', value: string) => {
    if (!value) return
    if (!(await copyText(value))) return
    setCopied(kind)
    if (copyTimer.current) window.clearTimeout(copyTimer.current)
    copyTimer.current = window.setTimeout(() => setCopied(null), 2000)
  }, [])

  const scopeLabel = (scope: RemoteBody['tool_scope']) => {
    if (scope === 'minimal') return t('agentEndpoint:scopeMinimal')
    // none 只能从 API 创建出来（界面不提供）：列表要如实显示，不能假装是"全部工具"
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
                  <div className="flex items-center gap-2">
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
                  <Button
                    variant="ghost" size="xs" icon={<Trash2 size={14} />}
                    onClick={() => revoke(body)}
                  >
                    {t('agentEndpoint:revoke')}
                  </Button>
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

      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title={t('agentEndpoint:createTitle')}
        size="sm"
        footer={(
          <DialogFooter>
            <Button variant="outline" onClick={() => setCreateOpen(false)}>
              {t('common:cancel')}
            </Button>
            <Button onClick={submit} loading={creating} disabled={!form.name.trim()}>
              {creating ? t('agentEndpoint:creating') : t('agentEndpoint:create')}
            </Button>
          </DialogFooter>
        )}
      >
        <div className="space-y-3">
          <Input
            label={t('agentEndpoint:name')}
            placeholder={t('agentEndpoint:namePlaceholder')}
            hint={t('agentEndpoint:nameHint')}
            value={form.name}
            maxLength={60}
            autoFocus
            onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
          />
          <Select
            label={t('agentEndpoint:group')}
            hint={t('agentEndpoint:groupHint')}
            value={form.groupId}
            options={[
              { value: '', label: t('agentEndpoint:groupNone') },
              ...groups.map((group) => ({ value: String(group.id), label: group.name })),
            ]}
            onChange={(e) => setForm((f) => ({ ...f, groupId: e.target.value }))}
          />
          <Select
            label={t('agentEndpoint:scope')}
            value={form.scope}
            options={[
              { value: 'all', label: t('agentEndpoint:scopeAll') },
              { value: 'minimal', label: t('agentEndpoint:scopeMinimal') },
            ]}
            onChange={(e) => setForm((f) => ({ ...f, scope: e.target.value as RemoteBody['tool_scope'] }))}
          />
          {form.scope === 'minimal' && (
            <p className="text-xs text-textMuted">{t('agentEndpoint:scopeMinimalHint')}</p>
          )}
        </div>
      </Modal>

      {issued && (
        <Modal
          open
          onClose={() => setIssued(null)}
          title={t('agentEndpoint:tokenTitle')}
          size="sm"
          footer={(
            <DialogFooter>
              <Button onClick={() => setIssued(null)}>{t('agentEndpoint:close')}</Button>
            </DialogFooter>
          )}
        >
          <div className="space-y-3">
            <p className="text-xs text-accent-500 dark:text-accent-300">
              {t('agentEndpoint:tokenWarn')}
            </p>
            {([
              { kind: 'token' as const, label: t('agentEndpoint:token'), value: issued.token },
              { kind: 'url' as const, label: t('agentEndpoint:mcpUrl'), value: mcpUrl },
            ]).map((row) => (
              <div key={row.kind} className="space-y-1">
                <p className="text-xs text-textMuted">{row.label}</p>
                <div className="flex items-center gap-2">
                  <code className="min-w-0 flex-1 break-all rounded-card border border-border bg-canvas px-2 py-1.5 font-mono text-xs text-textPrimary">
                    {row.value}
                  </code>
                  <Button
                    variant="outline" size="xs" icon={<Copy size={13} />}
                    onClick={() => copy(row.kind, row.value)}
                  >
                    {copied === row.kind ? t('agentEndpoint:copied') : t('agentEndpoint:copy')}
                  </Button>
                </div>
              </div>
            ))}
            <p className="text-xs leading-relaxed text-textMuted">{t('agentEndpoint:usage')}</p>
          </div>
        </Modal>
      )}
    </div>
  )
}
