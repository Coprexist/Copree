/**
 * 外观本地缓存与首屏引导。
 *
 * 缓存只用于首屏提速与离线回退；云端 ui_prefs 到达后以云端为准。
 * 引导函数在 React 渲染前执行，写入主题类、密度与上一次已应用的 CSS 变量，避免刷新闪烁。
 */
import { normalizeAppearance, type AppearancePrefs, type EffectParams } from './types'

export const APPEARANCE_STORAGE_KEY = 'copree-appearance'
export const APPLIED_VARS_STORAGE_KEY = 'copree-appearance-vars'
export const STUDIO_DRAFT_STORAGE_KEY = 'copree-appearance-studio'
export const LEGACY_THEME_STORAGE_KEY = 'copree-theme'
export const LEGACY_THEME_STORAGE_KEY_OLD = 'aischat-theme'

export interface AppearanceCache {
  appearance: AppearancePrefs
  customColors: Record<string, string>
  effectParams: Record<string, EffectParams>
}

/** 首屏主题判定：读取缓存主题，缺失时跟随系统偏好。 */
export function getInitialTheme(): 'light' | 'dark' {
  try {
    const stored = localStorage.getItem(LEGACY_THEME_STORAGE_KEY) ?? localStorage.getItem(LEGACY_THEME_STORAGE_KEY_OLD)
    if (stored === 'light' || stored === 'dark') return stored
  } catch { /* 存储不可用时跟随系统 */ }
  if (typeof window !== 'undefined' && window.matchMedia?.('(prefers-color-scheme: light)').matches) return 'light'
  return 'dark'
}

function readJson(key: string): unknown {
  try {
    const raw = localStorage.getItem(key)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

function readString(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

/** 读取旧版聊天样式，用作外观偏好缺失时的密度回退。 */
export function readLegacyDensity(): string | null {
  return readString('chat_style')
}

function normalizeColorMap(raw: unknown): Record<string, string> {
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) return {}
  const out: Record<string, string> = {}
  for (const [key, value] of Object.entries(raw as Record<string, unknown>)) {
    if (typeof value === 'string' && /^#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?$/.test(value.trim())) out[key] = value.trim()
  }
  return out
}

function normalizeParamsMap(raw: unknown): Record<string, EffectParams> {
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) return {}
  const out: Record<string, EffectParams> = {}
  for (const [key, value] of Object.entries(raw as Record<string, unknown>)) {
    if (typeof value === 'object' && value !== null && !Array.isArray(value)) {
      out[key] = value as EffectParams
    }
  }
  return out
}

/** 读取本地外观缓存；无缓存时由旧 chat_style 迁移密度。 */
export function loadAppearanceCache(): AppearanceCache {
  const raw = readJson(APPEARANCE_STORAGE_KEY)
  const source = typeof raw === 'object' && raw !== null ? raw as Record<string, unknown> : {}
  return {
    appearance: normalizeAppearance(source.appearance, readLegacyDensity()),
    customColors: normalizeColorMap(source.customColors),
    effectParams: normalizeParamsMap(source.effectParams),
  }
}

export function saveAppearanceCache(cache: AppearanceCache): void {
  try {
    localStorage.setItem(APPEARANCE_STORAGE_KEY, JSON.stringify(cache))
  } catch { /* 存储不可用时只在本次会话生效 */ }
}

export interface AppliedVarsSnapshot {
  theme: 'light' | 'dark'
  vars: Record<string, string>
}

/** 保存上一次已应用的 CSS 变量，供下一轮首屏引导直接写入。 */
export function saveAppliedVars(theme: 'light' | 'dark', vars: Record<string, string>): void {
  try {
    localStorage.setItem(APPLIED_VARS_STORAGE_KEY, JSON.stringify({ theme, vars } satisfies AppliedVarsSnapshot))
  } catch { /* 存储不可用时忽略 */ }
}

export function loadAppliedVars(): AppliedVarsSnapshot | null {
  const raw = readJson(APPLIED_VARS_STORAGE_KEY)
  if (typeof raw !== 'object' || raw === null) return null
  const source = raw as Record<string, unknown>
  if (source.theme !== 'light' && source.theme !== 'dark') return null
  const out: Record<string, string> = {}
  if (typeof source.vars === 'object' && source.vars !== null) {
    for (const [name, value] of Object.entries(source.vars as Record<string, unknown>)) {
      if ((name.startsWith('--tw-') || name.startsWith('--theme-art-')) && typeof value === 'string') {
        out[name] = value
      }
    }
  }
  if (!Object.keys(out).length) return null
  return { theme: source.theme, vars: out }
}

/** 渲染前引导：写入主题类、密度、外观属性与上一次已应用的变量。 */
export function bootstrapAppearance(): void {
  if (typeof document === 'undefined') return
  const root = document.documentElement
  const theme = getInitialTheme()
  if (theme === 'dark') root.classList.add('dark')
  else root.classList.remove('dark')
  const cache = loadAppearanceCache()
  root.dataset.uiDensity = cache.appearance.density
  root.dataset.colorMode = cache.appearance.color_mode
  root.dataset.effectAppear = 'default'
  const applied = loadAppliedVars()
  if (applied && applied.theme === theme) {
    for (const [name, value] of Object.entries(applied.vars)) root.style.setProperty(name, value)
  }
}

/** 读取旧版魔视界本地缓存，供首次迁移使用。 */
export function readLegacyMagicVision(): unknown {
  return readJson('magic_vision_prefs')
}
