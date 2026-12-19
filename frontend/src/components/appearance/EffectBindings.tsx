/**
 * 事件绑定与特效插件列表：每个事件只有一个来源，可在默认、关闭与已启用的特效插件之间切换。
 *
 * 插件停用或被卸载后，指向它的绑定回退默认表现；事件表会标注该情况，原绑定在再次启用后恢复。
 */
import { useState } from 'react'
import { ChevronDown, ChevronUp } from 'lucide-react'
import { useAppearance } from '../../context/AppearanceContext'
import PluginIcon from '../PluginIcon'
import { useT } from '../../i18n/I18nContext'
import {
  APPEARANCE_EVENTS,
  EVENT_TEXT_KEYS,
  pluginDeclaresEvent,
  rawEventBinding,
  resolveEventSource,
  selectableEffectPlugins,
  type AppearanceEvent,
  type PluginView,
} from '../../utils/appearance/types'
import Toggle from '../Toggle'
import { Button } from '../ui'
import EffectConfigForm from './EffectConfigForm'
import PluginApplyDialog from './PluginApplyDialog'

export default function EffectBindings() {
  const t = useT()
  const { appearance, plugins, setEffectBinding, applyEffectPlugin, disableEffectPlugin } = useAppearance()
  const [dialogPlugin, setDialogPlugin] = useState<PluginView | null>(null)
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set())

  const effectPlugins = plugins
    .filter((p) => p.category === 'effect' && p.global_enabled)
    .sort((a, b) => a.id.localeCompare(b.id))

  const declaredEvents = (plugin: PluginView) =>
    APPEARANCE_EVENTS.filter((event) => pluginDeclaresEvent(plugin, event))

  const boundCount = (plugin: PluginView) =>
    declaredEvents(plugin).filter((event) => appearance.effects[event] === plugin.id).length

  const toggleCollapsed = (pluginId: string) => {
    setCollapsed((prev) => {
      const next = new Set(prev)
      if (next.has(pluginId)) next.delete(pluginId)
      else next.add(pluginId)
      return next
    })
  }

  const onTogglePlugin = (plugin: PluginView, next: boolean) => {
    if (next) {
      if (declaredEvents(plugin).length > 0) {
        setDialogPlugin(plugin)
        return
      }
      void applyEffectPlugin(plugin.id, 'all', [])
    } else {
      void disableEffectPlugin(plugin.id)
    }
  }

  const renderEventRow = (event: AppearanceEvent) => {
    const raw = rawEventBinding(event, appearance)
    const resolved = resolveEventSource(event, appearance, plugins)
    const options = selectableEffectPlugins(plugins, event)
    const invalid = raw !== 'default' && raw !== 'off' && resolved.source === 'default'
    const rawPlugin = invalid ? plugins.find((p) => p.id === raw) : null
    const value = raw === 'off' ? 'off' : resolved.plugin ? raw : 'default'
    return (
      <div key={event} className="flex items-start justify-between gap-3 py-2.5 border-b border-border/60 last:border-b-0">
        <div className="min-w-0">
          <div className="text-sm text-textPrimary">{t(EVENT_TEXT_KEYS[event].label)}</div>
          <div className="text-2xs text-textMuted mt-0.5 leading-relaxed">{t(EVENT_TEXT_KEYS[event].desc)}</div>
        </div>
        <div className="flex flex-col items-end gap-1 shrink-0">
          <select
            className="field h-8 text-xs w-44 sm:w-52"
            value={value}
            aria-label={t(EVENT_TEXT_KEYS[event].label)}
            onChange={(e) => setEffectBinding(event, e.target.value)}
          >
            <option value="default">{t('appearance:bindingDefault')}</option>
            <option value="off">{t('appearance:bindingOff')}</option>
            {options.map((plugin) => (
              <option key={plugin.id} value={plugin.id}>{plugin.name}</option>
            ))}
          </select>
          {invalid && (
            <span className="text-3xs text-textMuted">
              {rawPlugin?.name || raw} · {t('appearance:bindingFallback')}
            </span>
          )}
        </div>
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-5">
      <div>
        <p className="text-2xs font-medium text-textSecondary mb-1">{t('appearance:eventsTitle')}</p>
        <div className="rounded-card border border-border bg-surface px-3">
          {APPEARANCE_EVENTS.map(renderEventRow)}
        </div>
      </div>

      <div>
        <p className="text-2xs font-medium text-textSecondary">{t('appearance:effectPluginsTitle')}</p>
        <p className="text-2xs text-textMuted mt-0.5 mb-2">{t('appearance:effectPluginsDesc')}</p>
        {effectPlugins.length === 0 ? (
          <p className="text-2xs text-textMuted">{t('appearance:effectPluginsEmpty')}</p>
        ) : (
          <div className="flex flex-col gap-2">
            {effectPlugins.map((plugin) => {
              const events = declaredEvents(plugin)
              const schema = plugin.effect?.config_schema || {}
              const hasConfig = plugin.effective && Object.keys(schema).length > 0
              const open = !collapsed.has(plugin.id)
              return (
                <div key={plugin.id} className="rounded-card border border-border bg-surface p-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-start gap-2.5 min-w-0">
                      <PluginIcon name={plugin.icon} size={16} className="text-textMuted mt-0.5 shrink-0" />
                      <div className="min-w-0">
                        <div className="text-sm font-medium text-textPrimary">{plugin.name}</div>
                        <div className="text-2xs text-textMuted mt-0.5 leading-relaxed">{plugin.description}</div>
                      </div>
                    </div>
                    <Toggle
                      size="sm"
                      checked={plugin.effective}
                      ariaLabel={t('appearance:effectEnableLabel').replace('{name}', plugin.name)}
                      onChange={(next) => onTogglePlugin(plugin, next)}
                    />
                  </div>

                  {plugin.effective && events.length > 0 && (
                    <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2">
                      <span className="text-2xs text-textMuted">
                        {t('appearance:effectBoundEvents').replace('{count}', String(boundCount(plugin)))}
                      </span>
                      <Button size="xs" variant="secondary" onClick={() => setDialogPlugin(plugin)}>
                        {t('appearance:effectAdjust')}
                      </Button>
                    </div>
                  )}

                  {hasConfig && (
                    <div className="mt-2.5">
                      <Button
                        size="xs"
                        variant="ghost"
                        icon={open ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                        onClick={() => toggleCollapsed(plugin.id)}
                      >
                        {t('appearance:effectConfigure')}
                      </Button>
                      {open && <EffectConfigForm pluginId={plugin.id} schema={schema} />}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </div>

      {dialogPlugin && (
        <PluginApplyDialog plugin={dialogPlugin} onClose={() => setDialogPlugin(null)} />
      )}
    </div>
  )
}
