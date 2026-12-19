/**
 * 主题选择：经典（核心默认）与可用主题插件卡片。
 *
 * 点击卡片即切换主题；卡片只展示预览与名称，描述与元信息放在详情弹窗。
 * 同一时刻只生效一个主题插件，互斥由后端保证。
 */
import { useState } from 'react'
import { Check, Info, Loader2 } from 'lucide-react'
import { useAppearance } from '../../context/AppearanceContext'
import { useT } from '../../i18n/I18nContext'
import { effectiveStylePlugin, styleUsable, type PluginView } from '../../utils/appearance/types'
import { IconButton } from '../ui'
import StyleDetailDialog from './StyleDetailDialog'
import StyleThumb from './StyleThumb'

export default function StylePicker() {
  const t = useT()
  const { plugins, selectStyle, pendingPluginOp } = useAppearance()
  // undefined 表示详情弹窗关闭；null 表示经典主题；字符串表示主题插件 id。
  const [detailId, setDetailId] = useState<string | null | undefined>(undefined)
  const activeId = effectiveStylePlugin(plugins)?.id ?? null
  const styles = plugins
    .filter((p): p is PluginView => p.category === 'skin' && p.global_enabled && styleUsable(p.style))
    .sort((a, b) => a.id.localeCompare(b.id))
  const cards: { id: string | null; name: string; plugin: PluginView | null }[] = [
    { id: null, name: t('appearance:styleDefault'), plugin: null },
    ...styles.map((plugin) => ({ id: plugin.id, name: plugin.name, plugin })),
  ]
  const stylePending = pendingPluginOp?.kind === 'style' ? pendingPluginOp : null
  const pick = (pluginId: string | null) => { void selectStyle(pluginId) }
  const detailPlugin = detailId === undefined || detailId === null
    ? null
    : styles.find((plugin) => plugin.id === detailId) ?? null
  const detailOpen = detailId !== undefined && (detailId === null || detailPlugin !== null)

  return (
    <>
      <div className="grid grid-cols-2 gap-2 sm:gap-3 lg:grid-cols-3">
        {cards.map((card) => {
          const pending = stylePending !== null && stylePending.id === card.id
          const active = activeId === card.id
          return (
            <div
              key={card.id ?? 'classic'}
              className={`relative rounded-card border p-2.5 transition-colors ${
                active
                  ? 'border-primary-400 bg-primary-500/10'
                  : 'border-border bg-surface hover:border-primary-400/50'
              }`}
            >
              <button
                type="button"
                onClick={() => pick(card.id)}
                disabled={pending}
                aria-pressed={active}
                aria-busy={pending}
                className={`block w-full text-left ${pending ? 'cursor-wait' : ''}`}
              >
                <div className="relative">
                  <StyleThumb style={card.plugin?.style ?? null} plugin={card.plugin} animate={active} compact />
                  {pending ? (
                    <span
                      role="status"
                      aria-label={t('appearance:switching')}
                      className="absolute top-1.5 right-1.5 w-5 h-5 rounded-full bg-surface border border-border flex items-center justify-center elev-sm"
                    >
                      <Loader2 size={12} className="animate-spin text-primary-500" />
                    </span>
                  ) : active && (
                    <span className="absolute top-1.5 right-1.5 w-5 h-5 rounded-full bg-primary-500 text-[color:var(--tw-action-ink)] flex items-center justify-center elev-sm">
                      <Check size={12} />
                    </span>
                  )}
                </div>
                <span className="mt-2 block text-sm font-medium text-textPrimary truncate pr-8">{card.name}</span>
              </button>
              <IconButton
                icon={<Info size={14} />}
                label={t('appearance:styleDetail').replace('{name}', card.name)}
                size="sm"
                onClick={() => setDetailId(card.id)}
                className="absolute right-1 bottom-1 text-textMuted"
              />
            </div>
          )
        })}
      </div>
      {detailOpen && (
        <StyleDetailDialog plugin={detailPlugin} onClose={() => setDetailId(undefined)} />
      )}
    </>
  )
}
