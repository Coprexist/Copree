/**
 * 「填厂商默认 Key」的厂商选择弹窗。
 *
 * 两级：先按接入协议分组，再列该协议下的厂商。
 * 为什么按协议分组：同一协议下的多家厂商只换地址与 Key，请求形状相同；
 * 分组之后「这个协议还有哪些厂商可选」一眼能看完，而不是一长串名字并排。
 *
 * 点其中一家只是「选中」，真正的写入仍在厂商编辑器的「保存」里。
 */
import { useT } from '../../i18n/I18nContext'
import { Button, Modal } from '../ui'
import KeyMark from './KeyMark'
import type { ApiProtocol, ApiProvider, BuiltinPreset } from './types'

export default function ProviderPickModal({
  open,
  providers,
  presets,
  protocols,
  onClose,
  onPick,
}: {
  open: boolean
  providers: ApiProvider[]
  presets: BuiltinPreset[]
  protocols: ApiProtocol[]
  onClose: () => void
  onPick: (target: { id?: number; presetKey?: string }) => void
}) {
  const t = useT()
  const taken = new Set(providers.map((p) => p.preset_key).filter(Boolean) as string[])
  const available = presets.filter((p) => !taken.has(p.key))

  const knownKeys = new Set(protocols.map((p) => p.key))
  const groups = protocols
    .map((protocol) => ({
      protocol,
      rows: available.filter((preset) => preset.protocol === protocol.key),
    }))
    .filter((group) => group.rows.length > 0)
  // 老预设可能没有协议字段：归入「其他」，不隐藏它们
  const others = available.filter((preset) => !knownKeys.has(preset.protocol))

  return (
    <Modal open={open} onClose={onClose} size="md" title={t('apiConfig:fillProviderKeyTitle')}>
      <div className="space-y-4">
        <p className="text-3xs text-textMuted">{t('apiConfig:keyPickerHint')}</p>

        <div className="space-y-1.5">
          <span className="text-xs font-medium text-textSecondary">{t('apiConfig:myProviders')}</span>
          <div className="flex flex-wrap gap-1.5">
            {providers.map((p) => (
              <Button key={p.id} variant="outline" size="sm"
                onClick={() => onPick({ id: p.id })}>
                {p.name}
                {p.has_key && <KeyMark last4={p.key_last4} />}
              </Button>
            ))}
            {providers.length === 0 && (
              <span className="text-3xs text-textMuted">{t('apiConfig:emptyTitle')}</span>
            )}
          </div>
        </div>

        {groups.map(({ protocol, rows }) => (
          <div key={protocol.key} className="space-y-1.5">
            <div className="flex flex-wrap items-baseline gap-x-2">
              <span className="text-xs font-medium text-textSecondary">{protocol.label}</span>
              <span className="text-3xs text-textMuted">{protocol.summary}</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {rows.map((preset) => (
                <Button key={preset.key} variant="outline" size="sm"
                  onClick={() => onPick({ presetKey: preset.key })}>
                  {preset.label}
                </Button>
              ))}
            </div>
          </div>
        ))}

        {others.length > 0 && (
          <div className="space-y-1.5">
            <span className="text-xs font-medium text-textSecondary">
              {t('apiConfig:protocolOther')}
            </span>
            <div className="flex flex-wrap gap-1.5">
              {others.map((preset) => (
                <Button key={preset.key} variant="outline" size="sm"
                  onClick={() => onPick({ presetKey: preset.key })}>
                  {preset.label}
                </Button>
              ))}
            </div>
          </div>
        )}
      </div>
    </Modal>
  )
}
