import { useT } from '../../i18n/I18nContext'
import { Input, Select } from '../ui'
import type { AgentEndpointRow, EndpointToolScope, ScopeGroup } from './types'

/**
 * 外驻配置字段：名称、作用群与工具范围。
 *
 * 创建与编辑、AI 详情页与访问令牌页都渲染这一个组件，控件统一取自公共 Input / Select，
 * 标签、提示与错误对齐由公共组件负责，不在业务页另拼一套表单外观。
 * 工具范围说明里的最小集工具名与 backend/app/tools/base.py 的 MINIMAL_TOOL_NAMES 保持一致。
 */

export interface EndpointFormState {
  name: string
  groupId: string
  scope: EndpointToolScope
}

export const EMPTY_ENDPOINT_FORM: EndpointFormState = { name: '', groupId: '', scope: 'all' }

export function endpointFormFrom(row: AgentEndpointRow): EndpointFormState {
  return {
    name: row.name,
    groupId: row.scope_group_id === null ? '' : String(row.scope_group_id),
    scope: row.tool_scope,
  }
}

interface EndpointFieldsProps {
  form: EndpointFormState
  onChange: (next: EndpointFormState) => void
  groups: readonly ScopeGroup[]
  /** 当前绑定但已不在可选列表里的群：保留在选项中，避免下拉显示成未选择。 */
  staleGroup?: ScopeGroup | null
}

export default function EndpointFields({
  form,
  onChange,
  groups,
  staleGroup = null,
}: EndpointFieldsProps) {
  const t = useT()

  const groupOptions: { value: string; label: string }[] = [
    { value: '', label: t('agentEndpoint:groupNone') },
    ...groups.map((group) => ({ value: String(group.id), label: group.name })),
  ]
  const groupMissing = !!form.groupId && !groupOptions.some((option) => option.value === form.groupId)
  if (groupMissing) {
    groupOptions.push({
      value: form.groupId,
      label: staleGroup?.name || `#${form.groupId}`,
    })
  }

  const groupHint = (
    <>
      <span className="block">{t('agentEndpoint:groupHint')}</span>
      {groups.length === 0 && !staleGroup && (
        <span className="mt-1 block">{t('agentEndpoint:groupEmptyHint')}</span>
      )}
      {groupMissing && (
        <span className="mt-1 block">{t('agentEndpoint:groupStaleHint')}</span>
      )}
    </>
  )

  const scopeOptions: { value: string; label: string }[] = [
    { value: 'all', label: t('agentEndpoint:scopeAll') },
    { value: 'minimal', label: t('agentEndpoint:scopeMinimal') },
  ]
  // none 只能通过接口设置；已有外驻为 none 时保留该选项，避免编辑时显示成其他范围
  if (form.scope === 'none') {
    scopeOptions.push({ value: 'none', label: t('agentEndpoint:scopeNone') })
  }

  const scopeHint = (
    <>
      <span className="block">
        {form.scope === 'minimal'
          ? t('agentEndpoint:scopeMinimalHint')
          : form.scope === 'none'
            ? t('agentEndpoint:scopeNoneHint')
            : t('agentEndpoint:scopeAllHint')}
      </span>
      {form.scope === 'minimal' && (
        <span className="mt-1 block text-textSecondary">{t('agentEndpoint:scopeMinimalTools')}</span>
      )}
      <span className="mt-1 block">{t('agentEndpoint:scopeProtocolNote')}</span>
    </>
  )

  return (
    <>
      <Input
        label={t('agentEndpoint:name')}
        placeholder={t('agentEndpoint:namePlaceholder')}
        hint={t('agentEndpoint:nameHint')}
        value={form.name}
        maxLength={60}
        autoFocus
        onChange={(e) => onChange({ ...form, name: e.target.value })}
      />
      <Select
        label={t('agentEndpoint:group')}
        hint={groupHint}
        value={form.groupId}
        options={groupOptions}
        onChange={(e) => onChange({ ...form, groupId: e.target.value })}
      />
      <Select
        label={t('agentEndpoint:scope')}
        hint={scopeHint}
        value={form.scope}
        options={scopeOptions}
        onChange={(e) => onChange({ ...form, scope: e.target.value as EndpointToolScope })}
      />
    </>
  )
}
