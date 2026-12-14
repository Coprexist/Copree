/**
 * 凭据字段表单：按后端协议的认证方案渲染字段。
 *
 * 密钥字段不回显明文：已保存时在提示里给末四位，留空表示保持不变。
 * 普通字段（地域、AppID 等）回显原值；清空整组凭据走单独的按钮，提交 clear_credentials。
 */
import { useT } from '../../i18n/I18nContext'
import { Button, Input, SecretInput } from '../ui'
import type { AuthSchemeInfo, CredentialState } from './types'

/** 按方案与已保存状态给出初始输入值：普通字段回显，密钥字段始终为空。 */
export function initialCredentialInputs(
  scheme: AuthSchemeInfo | null | undefined,
  state?: CredentialState,
  { defaults = false }: { defaults?: boolean } = {},
): Record<string, string> {
  const out: Record<string, string> = {}
  for (const field of scheme?.fields || []) {
    if (field.type === 'secret') continue
    const saved = state?.[field.key]?.value
    out[field.key] = saved !== undefined ? saved : (defaults ? (field.default || '') : '')
  }
  return out
}

export default function CredentialFields({
  scheme,
  values,
  state,
  onChange,
  onClear,
  clearPending,
  scope = 'profile',
}: {
  scheme?: AuthSchemeInfo | null
  values: Record<string, string>
  state?: CredentialState
  onChange: (key: string, value: string) => void
  onClear?: () => void
  clearPending?: boolean
  /** provider = 厂商级默认凭据：整组可留空，标题写明「默认…（可选）」；profile = 配置档自己的凭据 */
  scope?: 'provider' | 'profile'
}) {
  const t = useT()
  const fields = scheme?.fields || []
  if (fields.length === 0) return null
  const hasSaved = fields.some((field) => state?.[field.key]?.has)
  // 厂商级默认凭据整组可留空：标题写明「默认…（可选）」；配置档字段保持字段名
  const fieldLabel = (label: string) =>
    scope === 'provider' ? t('apiConfig:credentialDefaultLabel', { label }) : label
  return (
    <div className="space-y-3">
      {fields.map((field) => {
        const saved = state?.[field.key]
        const hints = [field.hint]
        if (field.type === 'secret' && saved?.has) {
          hints.push(t('apiConfig:credentialSaved', { last4: saved.last4 ?? '' }))
        }
        const hint = hints.filter(Boolean).join('；')
        if (field.type === 'secret') {
          return (
            <SecretInput
              key={field.key}
              label={fieldLabel(field.label)}
              fieldSize="sm"
              hint={hint}
              placeholder={saved?.has ? t('apiConfig:providerKeyKeep') : undefined}
              value={values[field.key] ?? ''}
              onChange={(e) => onChange(field.key, e.target.value)}
            />
          )
        }
        return (
          <Input
            key={field.key}
            label={fieldLabel(field.label)}
            fieldSize="sm"
            hint={hint}
            placeholder={field.default || undefined}
            value={values[field.key] ?? ''}
            onChange={(e) => onChange(field.key, e.target.value)}
          />
        )
      })}
      {onClear && hasSaved && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-3xs text-textMuted">
            {clearPending ? t('apiConfig:credentialClearPending') : ''}
          </span>
          {!clearPending && (
            <Button variant="ghost" size="sm" onClick={onClear}>
              {t('apiConfig:credentialClear')}
            </Button>
          )}
        </div>
      )}
    </div>
  )
}
