import { useCallback, useEffect, useState } from 'react'
import { Key, Loader2, RotateCcw } from 'lucide-react'
import { api } from '../../api/client'
import { useT } from '../../i18n/I18nContext'
import { NOTICE_BOX_CLASS, useNotice } from '../../hooks/useNotice'
import { fmtDateTime } from '../../utils/time'
import { Button, EmptyState, Modal, PasswordInput } from '../ui'

/**
 * 设置页「访问令牌」标签：两类令牌混排 + 撤销。
 *
 * 样式全部走 index.css 的语义类（.card 由外层给、.chip 标状态、.btn 走 Button 组件、
 * .field 走 PasswordInput），页面里不拼第二套外观。
 *
 * 撤销必须重新验密码：先 `POST /tokens/reauth` 换一张 5 分钟票据，再带
 * `X-Confirm-Ticket` 调 DELETE。票据只活在这个组件的 state 里，用完即弃，
 * 不写 localStorage——写进去等于把「能撤销令牌」这件事变成一段可被 XSS 读走的字符串。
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

export default function TokensSection() {
  const t = useT()
  const { notice, ok, fail } = useNotice()
  const [tokens, setTokens] = useState<TokenItem[] | null>(null)
  const [loading, setLoading] = useState(true)
  const [target, setTarget] = useState<TokenItem | null>(null)
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)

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

  return (
    <div>
      <div className="flex items-center gap-2 mb-1">
        <Key size={18} className="text-primary-400" />
        <h2 className="font-semibold text-textPrimary">{t('tokens:title')}</h2>
      </div>
      <p className="text-xs text-textMuted mb-4">{t('tokens:desc')}</p>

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
        <EmptyState icon={Key} title={t('tokens:emptyTitle')} description={t('tokens:emptyDesc')} />
      )}

      {!loading && (tokens?.length ?? 0) > 0 && (
        <div className="space-y-2">
          {tokens!.map((token) => (
            <div
              key={`${token.type}-${token.id}`}
              className="flex flex-wrap items-center gap-x-4 gap-y-1 p-3 rounded-card border border-border bg-canvas/50"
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

              {token.type === 'endpoint' && token.status === 'active' && (
                <Button
                  variant="outline-danger"
                  size="xs"
                  className="ml-auto"
                  icon={<RotateCcw size={12} />}
                  onClick={() => setTarget(token)}
                >
                  {t('tokens:revoke')}
                </Button>
              )}
            </div>
          ))}
        </div>
      )}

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
    </div>
  )
}
