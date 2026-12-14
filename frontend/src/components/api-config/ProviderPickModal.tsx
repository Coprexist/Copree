/**
 * 「填厂商默认 Key」的厂商选择弹窗。
 *
 * 三级：协议族 → 协议分支 → 该分支下的厂商。族是接口形状与请求策略相同的
 * 一组协议，分支是族内只在个别点不同的变体；同一分支下的厂商只换地址、Key 与模型。
 * 这样「这个协议还有哪些厂商可选」可以一眼看完，而不是一长串名字并排。
 *
 * 单分支的族（当前只到「族」这一级）不显示分支标题，避免族名与分支名重复。
 *
 * 点其中一家只是「选中」，真正的写入仍在厂商编辑器的「保存」里。
 */
import { useT } from '../../i18n/I18nContext'
import { Button, Modal } from '../ui'
import KeyMark from './KeyMark'
import { groupProtocols } from './protocols'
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
  const families = groupProtocols(protocols)
    .map((family) => ({
      family,
      branches: family.branches
        .map((branch) => ({
          branch,
          rows: available.filter((preset) => preset.protocol === branch.key),
        }))
        .filter((item) => item.rows.length > 0),
    }))
    .filter((item) => item.branches.length > 0)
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

        {families.map(({ family, branches }) => (
          <div key={family.key} className="space-y-2">
            <div className="flex flex-wrap items-baseline gap-x-2">
              <span className="text-xs font-medium text-textSecondary">{family.label}</span>
              <span className="text-3xs text-textMuted">{family.summary}</span>
            </div>
            {branches.map(({ branch, rows }) => (
              <div key={branch.key} className="space-y-1.5">
                {branches.length > 1 && (
                  <span className="block text-3xs font-medium text-textMuted">
                    {branch.branch_label}
                  </span>
                )}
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
