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
  autoFocusKey,
}: {
  scheme?: AuthSchemeInfo | null
  values: Record<string, string>
  state?: CredentialState
  onChange: (key: string, value: string) => void
  onClear?: () => void
  clearPending?: boolean
  autoFocusKey?: boolean
}) {
  const t = useT()
  const fields = scheme?.fields || []
  if (fields.length === 0) return null
  const hasSaved = fields.some((field) => state?.[field.key]?.has)
  return (
    <div className="space-y-3">
      {fields.map((field, index) => {
        const saved = state?.[field.key]
        const hints = [field.hint]
        if (field.type === 'secret' && saved?.has) {
          hints.push(t('apiConfig:credentialSaved', { last4: saved.last4 ?? '' }))
        }
        const hint = hints.filter(Boolean).join('；')
        const focus = !!autoFocusKey && index === 0
        if (field.type === 'secret') {
          return (
            <SecretInput
              key={field.key}
              label={field.label}
              fieldSize="sm"
              hint={hint}
              autoFocus={focus}
              placeholder={saved?.has ? t('apiConfig:providerKeyKeep') : undefined}
              value={values[field.key] ?? ''}
              onChange={(e) => onChange(field.key, e.target.value)}
            />
          )
        }
        return (
          <Input
            key={field.key}
            label={field.label}
            fieldSize="sm"
            hint={hint}
            autoFocus={focus}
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
