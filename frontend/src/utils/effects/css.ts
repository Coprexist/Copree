/**
 * 特效样式编译：把 effect 插件声明的事件动画编译为带作用域的 CSS。
 *
 * 每条规则限定在 [data-fx-active="<插件 id>|<事件>"] 上，并包在 prefers-reduced-motion: no-preference 内。
 * keyframes 名称统一加 fx-<插件>-<事件>- 前缀，避免多个插件之间重名。
 */
import {
  APPEARANCE_EVENTS,
  resolveEventSource,
  type AppearancePrefs,
  type EffectEventDef,
  type EffectPayload,
  type PluginView,
} from '../appearance/types'

export function effectCssKey(pluginId: string, event: string): string {
  return pluginId + '|' + event
}

function sanitizeId(value: string): string {
  return value.replace(/[^a-zA-Z0-9_-]/g, '_')
}

export interface CompiledEffect {
  key: string
  pluginId: string
  event: string
  css: string
  durationMs: number
}

/** 编译单个事件的动画；动画名与关键帧名由插件 id 与事件名派生。 */
export function compileEffect(pluginId: string, event: string, def: EffectEventDef): CompiledEffect {
  const match = /^@keyframes\s+([a-zA-Z][a-zA-Z0-9_-]*)/.exec(def.keyframes.trim())
  const originalName = match ? match[1] : 'fx'
  const renamed = 'fx-' + sanitizeId(pluginId) + '-' + sanitizeId(event) + '-' + originalName
  const keyframes = def.keyframes.trim().replace(
    /^@keyframes\s+[a-zA-Z][a-zA-Z0-9_-]*/,
    '@keyframes ' + renamed,
  )
  const animation = def.animation.trim().replace(/^[a-zA-Z][a-zA-Z0-9_-]*/, renamed)
  const key = effectCssKey(pluginId, event)
  const css = '@media (prefers-reduced-motion: no-preference) { ' +
    keyframes + ' [data-fx-active="' + key + '"] { animation: ' + animation + '; } }'
  return { key, pluginId, event, css, durationMs: def.duration_ms }
}

/** 按当前绑定解析每个事件生效的特效并编译；被停用或未声明事件的绑定不编译。 */
export function compileBoundEffects(
  prefs: AppearancePrefs,
  plugins: readonly PluginView[],
): CompiledEffect[] {
  const compiled: CompiledEffect[] = []
  for (const event of APPEARANCE_EVENTS) {
    const { plugin } = resolveEventSource(event, prefs, plugins)
    if (!plugin || !plugin.effect || plugin.category !== 'effect') continue
    const def = plugin.effect.events[event]
    if (!def) continue
    compiled.push(compileEffect(plugin.id, event, def))
  }
  return compiled
}

/** 生成注入到页面的完整样式表。 */
export function buildEffectStylesheet(effects: readonly CompiledEffect[]): string {
  return effects.map((effect) => effect.css).join('\n')
}

/** 读取插件某个事件的效果定义；不存在时返回 null。 */
export function getEffectDef(effect: EffectPayload | null | undefined, event: string): EffectEventDef | null {
  if (!effect || !Array.isArray(effect.errors) || effect.errors.length > 0) return null
  return effect.events[event] || null
}
