import { useCallback, useEffect, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { api, errorText } from '../../api/client'
import { useT } from '../../i18n/I18nContext'
import { mcpEndpointUrl } from '../../utils/agentEndpoint'
import { Button, Modal } from '../ui'
import CopyValueField from './CopyValueField'
import EndpointFields, { EMPTY_ENDPOINT_FORM, endpointFormFrom, type EndpointFormState } from './EndpointFields'
import type { AgentEndpointCreated, AgentEndpointRow, ScopeGroup } from './types'

/**
 * 外驻配置弹窗：创建与编辑共用同一个表单。
 *
 * 打开时读取这个 AI 的全部外驻与可作为作用群的群。创建成功后弹窗内切换到令牌展示；
 * 编辑成功后关闭并刷新列表。令牌与协议族不在修改范围内，换配置不换凭证。
 */
interface EndpointFormDialogProps {
  agentId: number
  /** null = 创建；数字 = 修改对应的外驻 */
  endpointId: number | null
  onClose: () => void
  /** 创建或保存成功后通知父级刷新列表；创建成功后弹窗保持打开以展示令牌 */
  onChanged: (kind: 'created' | 'updated') => void
}

function reasonOf(e: unknown, fallback: string): string {
  return errorText((e as { detail?: unknown })?.detail ?? e, fallback)
}

export default function EndpointFormDialog({
  agentId,
  endpointId,
  onClose,
  onChanged,
}: EndpointFormDialogProps) {
  const t = useT()
  const editing = endpointId !== null
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [groups, setGroups] = useState<ScopeGroup[]>([])
  const [current, setCurrent] = useState<AgentEndpointRow | null>(null)
  const [form, setForm] = useState<EndpointFormState>(EMPTY_ENDPOINT_FORM)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [issued, setIssued] = useState<AgentEndpointCreated | null>(null)
  const mcpUrl = mcpEndpointUrl(window.location.origin)

  const load = useCallback(async () => {
    setLoading(true)
    setLoadError('')
    setError('')
    try {
      const res = await api.get<{ endpoints: AgentEndpointRow[]; groups: ScopeGroup[] }>(
        `/agents/${agentId}/endpoints`,
      )
      setGroups(res.groups || [])
      if (endpointId === null) {
        setCurrent(null)
        setForm(EMPTY_ENDPOINT_FORM)
        return
      }
      const row = (res.endpoints || []).find((item) => item.id === endpointId)
      if (!row || row.revoked_at) {
        setCurrent(null)
        setLoadError(t('agentEndpoint:editMissing'))
        return
      }
      setCurrent(row)
      setForm(endpointFormFrom(row))
    } catch (e) {
      setLoadError(t('agentEndpoint:editLoadFailed', { msg: reasonOf(e, t('common:error')) }))
    } finally {
      setLoading(false)
    }
  }, [agentId, endpointId, t])

  useEffect(() => { void load() }, [load])

  const close = () => {
    if (!saving) onClose()
  }

  const submit = async () => {
    const name = form.name.trim()
    if (!name || saving || loading || loadError) return
    setSaving(true)
    setError('')
    const payload = {
      name,
      scope_group_id: form.groupId ? Number(form.groupId) : null,
      tool_scope: form.scope,
    }
    try {
      if (editing && endpointId !== null) {
        await api.patch(`/agents/${agentId}/endpoints/${endpointId}`, payload)
        onChanged('updated')
        onClose()
      } else {
        const created = await api.post<AgentEndpointCreated>(`/agents/${agentId}/endpoints`, payload)
        setIssued(created)
        onChanged('created')
      }
    } catch (e) {
      const msg = reasonOf(e, t('common:error'))
      setError(editing
        ? t('agentEndpoint:editFailed', { msg })
        : t('agentEndpoint:createFailed', { msg }))
    } finally {
      setSaving(false)
    }
  }

  const title = issued
    ? t('agentEndpoint:tokenTitle')
    : editing
      ? t('agentEndpoint:editTitle')
      : t('agentEndpoint:createTitle')

  const footer = issued ? (
    <div className="flex justify-end">
      <Button onClick={onClose}>{t('agentEndpoint:close')}</Button>
    </div>
  ) : (
    <div className="flex justify-end gap-2">
      <Button variant="outline" onClick={close}>{t('common:cancel')}</Button>
      {!loading && !loadError && (
        <Button
          onClick={() => void submit()}
          loading={saving}
          disabled={!form.name.trim()}
        >
          {saving
            ? (editing ? t('agentEndpoint:saving') : t('agentEndpoint:creating'))
            : (editing ? t('agentEndpoint:save') : t('agentEndpoint:create'))}
        </Button>
      )}
    </div>
  )

  return (
    <Modal open onClose={close} title={title} footer={footer} size="md">
      {issued ? (
        <div className="space-y-3">
          <p className="text-xs text-accent-500 dark:text-accent-300">{t('agentEndpoint:tokenWarn')}</p>
          <CopyValueField label={t('agentEndpoint:token')} value={issued.token} />
          <CopyValueField label={t('agentEndpoint:mcpUrl')} value={mcpUrl} />
          <p className="text-xs leading-relaxed text-textMuted">{t('agentEndpoint:usage')}</p>
        </div>
      ) : loading ? (
        <div className="flex items-center justify-center py-8 text-textMuted">
          <Loader2 size={18} className="animate-spin" />
        </div>
      ) : loadError ? (
        <div className="space-y-3">
          <p className="text-xs text-rose-400">{loadError}</p>
          <Button variant="outline" size="xs" onClick={() => void load()}>
            {t('common:retry')}
          </Button>
        </div>
      ) : (
        <div className="space-y-3">
          <EndpointFields
            form={form}
            onChange={setForm}
            groups={groups}
            staleGroup={current?.scope_group_id != null
              ? {
                id: current.scope_group_id,
                name: current.scope_group_name || `#${current.scope_group_id}`,
              }
              : null}
          />
          {error && <p className="text-xs text-rose-400">{error}</p>}
        </div>
      )}
    </Modal>
  )
}
