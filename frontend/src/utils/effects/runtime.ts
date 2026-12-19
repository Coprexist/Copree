/**
 * 特效运行时：注入事件动画样式，按事件绑定播放，并驱动 CSS 滤镜类特效。
 *
 * 运行时约束：
 * - 只播放绑定到生效插件的事件；默认与关闭不在这里处理（核心默认由 .msg-enter 规则承担）。
 * - 系统开启减少动效、页面不可见、目标不可见时不播放。
 * - 同时播放的特效不超过 4 个；同一元素同一时刻只保留一个特效，优先级 send > mention > appear > reply > 其它。
 * - 同一消息的同一事件只播放一次；历史消息加载不触发事件，因此不会播放。
 */
import { FILTER_DEFS, apply as applyFilters, defaultPrefs, type MagicVisionPrefs, type MagicVisionScope } from '../cssFilters'
import { buildEffectStylesheet, compileBoundEffects } from './css'
import { on } from '../events'
import {
  normalizeEffectParams,
  type AppearancePrefs,
  type ConfigField,
  type EffectParams,
  type PluginView,
} from '../appearance/types'

const STYLE_ID = 'copree-effect-styles'
const MAX_CONCURRENT = 4
const MAX_SEEN = 400
const TYPING_MIN_INTERVAL = 1200

const PRIORITY: Record<string, number> = {
  'message:send': 5,
  'message:mention': 4,
  'message:appear': 3,
  'message:reply': 2,
  'message:revoke': 1,
  'unread:locate': 1,
  typing: 1,
}

export interface EffectsConfig {
  prefs: AppearancePrefs
  plugins: readonly PluginView[]
  effectParams: Record<string, EffectParams>
}

interface ActiveEffect {
  priority: number
  timer: number
  stop: () => void
}

let compiled = new Map<string, ReturnType<typeof compileBoundEffects>[number]>()
let unsubscribes: Array<() => void> = []
let started = false
let styleElement: HTMLStyleElement | null = null
let active = new Map<HTMLElement, ActiveEffect>()
let seen = new Set<string>()
let seenOrder: string[] = []
let lastTypingAt = 0
let lastFilterSignature = ''

function reducedMotion(): boolean {
  return typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
}

function isVisible(element: HTMLElement): boolean {
  if (document.visibilityState !== 'visible') return false
  const rect = element.getBoundingClientRect()
  if (rect.width <= 0 || rect.height <= 0) return false
  return rect.bottom > 0 && rect.top < window.innerHeight && rect.right > 0 && rect.left < window.innerWidth
}

function remember(key: string): void {
  seen.add(key)
  seenOrder.push(key)
  if (seenOrder.length > MAX_SEEN) {
    const oldest = seenOrder.shift()
    if (oldest) seen.delete(oldest)
  }
}

function clearEffect(element: HTMLElement): void {
  const item = active.get(element)
  if (!item) return
  window.clearTimeout(item.timer)
  item.stop()
  element.removeAttribute('data-fx-active')
  active.delete(element)
}

function startEffect(element: HTMLElement, key: string, durationMs: number, priority: number): void {
  clearEffect(element)
  // 强制一次样式计算，保证替换属性后动画从头播放。
  void element.getBoundingClientRect()
  element.setAttribute('data-fx-active', key)
  const onEnd = (event: AnimationEvent) => {
    if (event.target === element) clearEffect(element)
  }
  element.addEventListener('animationend', onEnd)
  const timer = window.setTimeout(() => clearEffect(element), durationMs + 150)
  active.set(element, {
    priority,
    timer,
    stop: () => element.removeEventListener('animationend', onEnd),
  })
}

function playMessageEvent(event: string, dedupeId: number, targetId: number): void {
  const effect = compiled.get(event)
  if (!effect) return
  const dedupeKey = event + ':' + dedupeId
  if (seen.has(dedupeKey)) return
  if (reducedMotion() || document.visibilityState !== 'visible') return
  if (active.size >= MAX_CONCURRENT) return
  const element = document.querySelector<HTMLElement>('[data-message-id="' + targetId + '"]')
  if (!element || !isVisible(element)) return
  const priority = PRIORITY[event] ?? 1
  const current = active.get(element)
  if (current && current.priority >= priority) return
  remember(dedupeKey)
  startEffect(element, effect.key, effect.durationMs, priority)
}

function playTyping(): void {
  const effect = compiled.get('typing')
  if (!effect) return
  const now = Date.now()
  if (now - lastTypingAt < TYPING_MIN_INTERVAL) return
  if (reducedMotion() || document.visibilityState !== 'visible') return
  if (active.size >= MAX_CONCURRENT) return
  const element = document.querySelector<HTMLElement>('[data-effect-typing]')
  if (!element || !isVisible(element)) return
  lastTypingAt = now
  startEffect(element, effect.key, effect.durationMs, PRIORITY.typing)
}

function ensureStarted(): void {
  if (started || typeof window === 'undefined') return
  started = true
  unsubscribes = [
    on('message:appear', (payload) => playMessageEvent('message:appear', payload.messageId, payload.messageId)),
    on('message:send', (payload) => playMessageEvent('message:send', payload.messageId, payload.messageId)),
    on('message:mention', (payload) => playMessageEvent('message:mention', payload.messageId, payload.messageId)),
    on('message:revoke', (payload) => playMessageEvent('message:revoke', payload.messageId, payload.messageId)),
    on('message:reply', (payload) => playMessageEvent('message:reply', payload.messageId, payload.targetMessageId)),
    on('unread:locate', (payload) => playMessageEvent('unread:locate', payload.messageId, payload.messageId)),
    on('typing', (payload) => { if (payload.phase === 'start') playTyping() }),
  ]
}

function filterPrefs(schema: Record<string, ConfigField>, params: EffectParams): MagicVisionPrefs {
  const scope = params.scope === 'all' || params.scope === 'images' || params.scope === 'ui'
    ? params.scope as MagicVisionScope
    : 'ui'
  const filters: MagicVisionPrefs['filters'] = {}
  for (const def of FILTER_DEFS) {
    const field = schema[def.id]
    const raw = params[def.id]
    if (!field || field.type !== 'filter') continue
    if (raw && typeof raw === 'object') {
      const value = typeof raw.value === 'number' && Number.isFinite(raw.value)
        ? Math.min(field.max, Math.max(field.min, raw.value))
        : field.default
      filters[def.id] = { enabled: raw.enabled === true, value }
    }
  }
  return { enabled: true, scope, filters }
}

function syncFilters(config: EffectsConfig): void {
  const plugin = config.plugins
    .filter((p) =>
      p.category === 'effect' && p.effective && p.effect &&
      p.effect.errors.length === 0 && p.effect.runtime === 'css-filters' &&
      Object.keys(p.effect.config_schema || {}).length > 0,
    )
    .sort((a, b) => a.id.localeCompare(b.id))[0]
  let prefs: MagicVisionPrefs = defaultPrefs()
  let signature = ''
  if (plugin && plugin.effect) {
    const schema = plugin.effect.config_schema
    const params = normalizeEffectParams(schema, config.effectParams[plugin.id])
    prefs = filterPrefs(schema, params)
    signature = plugin.id + ':' + JSON.stringify(params)
  }
  if (signature === lastFilterSignature) return
  lastFilterSignature = signature
  applyFilters(prefs)
}

function syncStylesheet(): void {
  if (typeof document === 'undefined') return
  if (!styleElement) {
    styleElement = document.getElementById(STYLE_ID) as HTMLStyleElement | null
    if (!styleElement) {
      styleElement = document.createElement('style')
      styleElement.id = STYLE_ID
      document.head.appendChild(styleElement)
    }
  }
  styleElement.textContent = buildEffectStylesheet([...compiled.values()])
}

/** 应用当前绑定、插件与配置；重复调用会重新编译样式并同步滤镜。 */
export function configureEffects(config: EffectsConfig): void {
  compiled = new Map(compileBoundEffects(config.prefs, config.plugins).map((effect) => [effect.event, effect]))
  if (typeof document === 'undefined') return
  ensureStarted()
  syncStylesheet()
  syncFilters(config)
}

/** 清理运行时：取消订阅、移除样式、停止活动特效并清除滤镜。 */
export function disposeEffects(): void {
  for (const element of [...active.keys()]) clearEffect(element)
  for (const unsubscribe of unsubscribes) unsubscribe()
  unsubscribes = []
  started = false
  compiled = new Map()
  styleElement?.remove()
  styleElement = null
  if (lastFilterSignature !== '') {
    lastFilterSignature = ''
    applyFilters(defaultPrefs())
  }
  seen = new Set()
  seenOrder = []
  lastTypingAt = 0
}
