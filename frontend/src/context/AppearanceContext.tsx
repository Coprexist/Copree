/**
 * 外观上下文：统一管理外观偏好、插件列表、自定义配色与特效参数，并把状态应用到页面。
 *
 * 职责边界：
 * - 云端 ui_prefs 是持久来源；本地缓存只用于首屏与离线回退。
 * - 主题、配色与特效切换先更新本地状态并立即生效，再串行提交插件偏好；失败时回滚。
 * - 同一时刻只保留一个插件列表请求与一个提交队列，轮询与设置页共享进行中的请求。
 * - 插件启停走 /plugins/{id}/pref；主题与配色插件同类别互斥由后端保证。
 */
import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { api } from '../api/client'
import { getApiBaseUrl } from '../api/baseUrl'
import { notifyFail } from '../utils/toast'
import { useT } from '../i18n/I18nContext'
import { useAuth } from './AuthContext'
import { useTheme } from './ThemeContext'
import { on } from '../utils/events'
import { applyAppearanceState } from '../utils/appearance/apply'
import { clearThemeCss, syncThemeCss } from '../utils/appearance/themeCss'
import { configureEffects, disposeEffects } from '../utils/effects/runtime'
import {
  normalizeAppearance,
  normalizeEffectParams,
  migrateMagicVision,
  effectiveStylePlugin,
  effectivePalettePlugin,
  resolveAppearMode,
  mergeEffectBindings,
  samePluginList,
  applyPluginPref,
  disableStylePlugins,
  type AppearanceEvent,
  type AppearancePrefs,
  type ColorMode,
  type Density,
  type EffectParams,
  type PluginView,
} from '../utils/appearance/types'
import { resolveBubbleInkIsLight, type BubbleInkMode } from '../utils/appearance/bubble'
import {
  loadAppearanceCache,
  readLegacyDensity,
  readLegacyMagicVision,
  saveAppearanceCache,
} from '../utils/appearance/storage'

/** 正在提交的插件偏好操作；id 为 null 表示切回经典主题。 */
export interface PendingPluginOp {
  kind: 'style' | 'palette' | 'effect'
  id: string | null
}

interface AppearanceContextValue {
  appearance: AppearancePrefs
  plugins: PluginView[]
  pluginsLoading: boolean
  /** 当前提交中的插件偏好操作；队列清空后恢复为 null。 */
  pendingPluginOp: PendingPluginOp | null
  customColors: Record<string, string>
  /** 当前生效的自定义色覆盖（包含调色台未保存的预览值）。 */
  appliedColors: Record<string, string>
  effectParams: Record<string, EffectParams>
  refreshPlugins: () => Promise<void>
  setDensity: (density: Density) => void
  selectStyle: (pluginId: string | null) => Promise<void>
  setColorMode: (mode: ColorMode) => void
  selectPalette: (pluginId: string) => Promise<void>
  stopPalette: (pluginId: string) => Promise<void>
  previewCustomColors: (colors: Record<string, string> | null) => void
  saveCustomColors: (colors: Record<string, string>) => void
  resetCustomColors: () => void
  setEffectBinding: (event: AppearanceEvent, source: string) => void
  applyEffectPlugin: (pluginId: string, mode: 'all' | 'pick', events: string[]) => Promise<void>
  disableEffectPlugin: (pluginId: string) => Promise<void>
  setEffectParams: (pluginId: string, params: EffectParams) => void
}

const AppearanceContext = createContext<AppearanceContextValue | null>(null)

// 气泡排版明暗只影响气泡内部配色；单独成 context，普通气泡只在明暗变化时重渲染。
const BubbleInkContext = createContext<BubbleInkMode | null>(null)

const PLUGIN_POLL_MS = 60_000
// 列表只取外观与工具类别；表情包、服务与技能目录由各自入口按需读取。
const APPEARANCE_PLUGIN_QUERY = '/plugins?category=skin,palette,effect,tool'
const CALIBRATION_DELAY_MS = 80

function sanitizeCustomColors(raw: unknown): Record<string, string> {
  const out: Record<string, string> = {}
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) return out
  for (const [key, value] of Object.entries(raw as Record<string, unknown>)) {
    if (typeof value === 'string' && /^#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?$/.test(value.trim())) out[key] = value.trim()
  }
  return out
}

function sanitizeEffectParams(raw: unknown): Record<string, EffectParams> {
  const out: Record<string, EffectParams> = {}
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) return out
  for (const [key, value] of Object.entries(raw as Record<string, unknown>)) {
    if (typeof value === 'object' && value !== null && !Array.isArray(value)) out[key] = value as EffectParams
  }
  return out
}

export function AppearanceProvider({ children }: { children: ReactNode }) {
  const t = useT()
  const { user } = useAuth()
  const { theme } = useTheme()
  const tRef = useRef(t)
  tRef.current = t

  const initialCacheRef = useRef(loadAppearanceCache())
  const [appearance, setAppearance] = useState<AppearancePrefs>(() => initialCacheRef.current.appearance)
  const [customColors, setCustomColors] = useState<Record<string, string>>(() => initialCacheRef.current.customColors)
  const [effectParams, setEffectParamsState] = useState<Record<string, EffectParams>>(() => initialCacheRef.current.effectParams)
  const [previewColors, setPreviewColors] = useState<Record<string, string> | null>(null)
  const [plugins, setPlugins] = useState<PluginView[]>([])
  const [pluginsLoading, setPluginsLoading] = useState(false)
  const [pendingPluginOp, setPendingPluginOp] = useState<PendingPluginOp | null>(null)

  // 云端状态只在用户切换时同步；同一用户的后续刷新不覆盖本地操作结果。
  const syncedUserRef = useRef<number | null | undefined>(undefined)
  const saveQueueRef = useRef<Promise<void>>(Promise.resolve())
  const effectParamsTimerRef = useRef<number | null>(null)
  const pendingEffectParamsRef = useRef<Record<string, EffectParams> | null>(null)

  // 渲染时同步最新状态到 ref，供串行插件任务读取；任务内的更新函数会立即写入 ref。
  const pluginsRef = useRef<PluginView[]>(plugins)
  const appearanceRef = useRef(appearance)
  const effectParamsRef = useRef(effectParams)
  const fetchInflightRef = useRef<Promise<PluginView[] | null> | null>(null)
  // 本地乐观更新会递增 epoch；旧请求的响应不得覆盖新状态。
  const fetchEpochRef = useRef(0)
  const pendingCountRef = useRef(0)
  const pendingOpSeqRef = useRef(0)
  const pluginQueueRef = useRef<Promise<void>>(Promise.resolve())
  const calibrationTimerRef = useRef<number | null>(null)
  const bubbleInkRef = useRef<BubbleInkMode | null>(null)
  pluginsRef.current = plugins
  appearanceRef.current = appearance
  effectParamsRef.current = effectParams

  const commitAppearance = (next: AppearancePrefs) => {
    appearanceRef.current = next
    setAppearance(next)
  }
  const commitEffectParams = (next: Record<string, EffectParams>) => {
    effectParamsRef.current = next
    setEffectParamsState(next)
  }
  const commitPlugins = (next: PluginView[]) => {
    pluginsRef.current = next
    setPlugins((prev) => (samePluginList(prev, next) ? prev : next))
  }

  const queueSave = (patch: Record<string, unknown>) => {
    saveQueueRef.current = saveQueueRef.current.then(async () => {
      try {
        await api.put('/user/settings', { ui_prefs: patch })
      } catch {
        notifyFail(tRef.current('appearance:saveFailed'))
      }
    })
  }

  /**
   * 拉取外观相关的插件列表。只采用最后一次请求的响应；内容未变化时保持状态引用不变。
   * 进行中的请求由调用方共享；轮询、设置页刷新与提交后的校准不会并发拉取。
   */
  const fetchPlugins = (showLoading = false): Promise<PluginView[] | null> => {
    if (!user) return Promise.resolve(null)
    if (showLoading) setPluginsLoading(true)
    let request = fetchInflightRef.current
    if (!request) {
      const epoch = fetchEpochRef.current
      request = (async () => {
        try {
          const res = await api.safe.get<{ plugins: PluginView[] }>(APPEARANCE_PLUGIN_QUERY)
          if (!res.ok) return null
          const next = res.value.plugins || []
          // 提交队列非空时保留乐观状态；旧 epoch 的响应不得覆盖本地操作结果。
          if (pendingCountRef.current === 0 && epoch === fetchEpochRef.current) {
            commitPlugins(next)
          }
          return next
        } catch {
          return null // 网络失败时保留现有插件列表
        } finally {
          fetchInflightRef.current = null
        }
      })()
      fetchInflightRef.current = request
    }
    return request.finally(() => {
      if (showLoading) setPluginsLoading(false)
    })
  }

  useEffect(() => {
    if (!user) {
      if (syncedUserRef.current !== null) {
        syncedUserRef.current = null
        fetchEpochRef.current += 1
        fetchInflightRef.current = null
        pluginsRef.current = []
        setPlugins([])
        setCustomColors({})
        commitEffectParams({})
        setPreviewColors(null)
        commitAppearance(normalizeAppearance(null, readLegacyDensity()))
      }
      return
    }
    if (syncedUserRef.current === user.id) return
    syncedUserRef.current = user.id
    const prefs = user.ui_prefs || {}
    const legacyDensity = prefs.chat_style ?? readLegacyDensity()
    const cloudAppearance = prefs.appearance
    const savedColors = sanitizeCustomColors(prefs.theme_colors)
    let nextAppearance = normalizeAppearance(cloudAppearance, legacyDensity)
    if (!cloudAppearance && Object.keys(savedColors).length > 0) {
      nextAppearance = { ...nextAppearance, color_mode: 'custom' }
    }
    let nextParams = sanitizeEffectParams(prefs.effect_params)
    const persistPatch: Record<string, unknown> = {}
    let migrateMagicVisionEnabled = false
    if (!cloudAppearance) {
      persistPatch.appearance = nextAppearance
      persistPatch.chat_style = nextAppearance.density
    }
    if (!nextParams['effect-magic-vision']) {
      const legacyMagic = prefs.magic_vision ?? readLegacyMagicVision()
      const migrated = migrateMagicVision(legacyMagic)
      if (migrated) {
        nextParams = { ...nextParams, 'effect-magic-vision': migrated.params }
        persistPatch.effect_params = nextParams
        migrateMagicVisionEnabled = migrated.enabled
      }
    }
    commitAppearance(nextAppearance)
    setCustomColors(savedColors)
    commitEffectParams(nextParams)
    setPreviewColors(null)
    if (Object.keys(persistPatch).length > 0) {
      api.put('/user/settings', { ui_prefs: persistPatch }).catch(() => {})
    }
    if (migrateMagicVisionEnabled) {
      api.post('/plugins/effect-magic-vision/pref', { enabled: true })
        .catch(() => { /* 插件不存在或管理员已关闭时只保留参数，不启用 */ })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id])

  useEffect(() => {
    if (!user) return
    void fetchPlugins(true)
    const poll = window.setInterval(() => {
      if (document.visibilityState === 'visible') void fetchPlugins(false)
    }, PLUGIN_POLL_MS)
    const onVisible = () => { if (document.visibilityState === 'visible') void fetchPlugins(false) }
    const offChanged = on('plugins:changed', () => { void fetchPlugins(false) })
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      window.clearInterval(poll)
      document.removeEventListener('visibilitychange', onVisible)
      offChanged()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id])

  useEffect(() => {
    saveAppearanceCache({ appearance, customColors, effectParams })
  }, [appearance, customColors, effectParams])

  const activeStyle = effectiveStylePlugin(plugins)
  const activePalette = effectivePalettePlugin(plugins)
  const appearMode = resolveAppearMode(appearance, plugins)
  const appliedColors = previewColors ?? customColors
  const rawBubbleInk = useMemo(
    () => resolveBubbleInkIsLight(
      activeStyle?.style ?? null,
      theme,
      appearance.color_mode,
      activePalette?.palette ?? null,
      appliedColors,
    ),
    [activeStyle, activePalette, appearance.color_mode, theme, appliedColors],
  )
  // 插件列表更新但文字明暗未变时复用同一对象，避免全部气泡重渲染。
  const bubbleInk = useMemo(() => {
    const prev = bubbleInkRef.current
    if (prev && prev.face === rawBubbleInk.face && prev.self === rawBubbleInk.self) return prev
    bubbleInkRef.current = rawBubbleInk
    return rawBubbleInk
  }, [rawBubbleInk])

  useEffect(() => {
    applyAppearanceState({
      theme,
      // 预览自定义颜色时临时按自定义来源解析，使未保存的修改立即显示。
      appearance: previewColors ? { ...appearance, color_mode: 'custom' } : appearance,
      style: activeStyle?.style ?? null,
      palette: activePalette?.palette ?? null,
      customColors: appliedColors,
      appearMode,
      themeId: activeStyle?.id ?? null,
      artBase: getApiBaseUrl(),
    })
  }, [theme, appearance, previewColors, activeStyle, activePalette, appliedColors, appearMode])

  // 主题 CSS 只在主题生效且提供哈希时加载；切换或停用时移除，不预加载其它主题。
  const activeThemeId = activeStyle?.id ?? ''
  const activeThemeCssHash = activeStyle?.theme_css_hash ?? ''
  useEffect(() => {
    syncThemeCss(activeThemeId && activeThemeCssHash ? { id: activeThemeId, hash: activeThemeCssHash } : null)
  }, [activeThemeId, activeThemeCssHash])

  useEffect(() => {
    configureEffects({ prefs: appearance, plugins, effectParams })
  }, [appearance, plugins, effectParams])

  useEffect(() => () => {
    disposeEffects()
    clearThemeCss()
    if (effectParamsTimerRef.current !== null) {
      window.clearTimeout(effectParamsTimerRef.current)
      effectParamsTimerRef.current = null
      if (pendingEffectParamsRef.current) queueSave({ effect_params: pendingEffectParamsRef.current })
    }
    if (calibrationTimerRef.current !== null) {
      window.clearTimeout(calibrationTimerRef.current)
      calibrationTimerRef.current = null
    }
  }, [])

  const updateAppearance = (next: AppearancePrefs, extra: Record<string, unknown> = {}) => {
    commitAppearance(next)
    queueSave({ appearance: next, chat_style: next.density, ...extra })
  }

  const setDensity = (density: Density) => {
    updateAppearance({ ...appearanceRef.current, density })
  }

  const postPluginPref = async (pluginId: string, enabled: boolean): Promise<boolean> => {
    try {
      await api.post('/plugins/' + pluginId + '/pref', { enabled })
      return true
    } catch {
      notifyFail(tRef.current('appearance:saveFailed'))
      return false
    }
  }

  /** 队列清空后延迟校准一次：合并本轮多次点击，不阻塞点击后的即时反馈。 */
  const scheduleCalibration = () => {
    if (calibrationTimerRef.current !== null) return
    calibrationTimerRef.current = window.setTimeout(() => {
      calibrationTimerRef.current = null
      if (pendingCountRef.current === 0) void fetchPlugins(false)
    }, CALIBRATION_DELAY_MS)
  }

  // 插件偏好按调用顺序串行提交；快速连点时后端互斥与本地状态保持一致。
  const runPluginTask = (task: () => Promise<void>, op?: PendingPluginOp): Promise<void> => {
    const seq = op ? ++pendingOpSeqRef.current : 0
    if (op) setPendingPluginOp(op)
    pendingCountRef.current += 1
    const run = pluginQueueRef.current.then(task, task)
    pluginQueueRef.current = run.then(() => undefined, () => undefined)
    return run.finally(() => {
      pendingCountRef.current -= 1
      if (seq && pendingOpSeqRef.current === seq) setPendingPluginOp(null)
      if (pendingCountRef.current === 0) scheduleCalibration()
    })
  }

  const refreshPlugins = async (): Promise<void> => {
    await fetchPlugins(true)
  }

  const selectStyle = (pluginId: string | null): Promise<void> => {
    const before = pluginsRef.current
    if (pluginId !== null && !before.some((plugin) => plugin.id === pluginId)) {
      notifyFail(tRef.current('appearance:saveFailed'))
      return Promise.resolve()
    }
    const optimistic = pluginId === null
      ? disableStylePlugins(before)
      : applyPluginPref(before, pluginId, true)
    fetchEpochRef.current += 1
    commitPlugins(optimistic)
    return runPluginTask(async () => {
      if (pluginId === null) {
        let activeSkins = before.filter((plugin) => plugin.category === 'skin' && plugin.effective)
        if (before.length === 0) {
          const listed = (await fetchPlugins(false)) ?? []
          activeSkins = listed.filter((plugin) => plugin.category === 'skin' && plugin.effective)
        }
        let failed = false
        for (const skin of activeSkins) {
          if (!(await postPluginPref(skin.id, false))) {
            failed = true
            break
          }
        }
        if (failed && pluginsRef.current === optimistic) {
          fetchEpochRef.current += 1
          commitPlugins(before)
        }
        return
      }
      const ok = await postPluginPref(pluginId, true)
      if (!ok && pluginsRef.current === optimistic) {
        fetchEpochRef.current += 1
        commitPlugins(before)
      }
    }, { kind: 'style', id: pluginId })
  }

  const setColorMode = (mode: ColorMode) => {
    updateAppearance({ ...appearanceRef.current, color_mode: mode })
  }

  const selectPalette = (pluginId: string): Promise<void> => {
    const before = pluginsRef.current
    if (!before.some((plugin) => plugin.id === pluginId)) {
      notifyFail(tRef.current('appearance:saveFailed'))
      return Promise.resolve()
    }
    const beforeAppearance = appearanceRef.current
    const optimisticAppearance = beforeAppearance.color_mode === 'plugin'
      ? beforeAppearance
      : { ...beforeAppearance, color_mode: 'plugin' as ColorMode }
    const optimistic = applyPluginPref(before, pluginId, true)
    fetchEpochRef.current += 1
    commitPlugins(optimistic)
    if (optimisticAppearance !== beforeAppearance) commitAppearance(optimisticAppearance)
    return runPluginTask(async () => {
      const ok = await postPluginPref(pluginId, true)
      if (ok) {
        if (appearanceRef.current === optimisticAppearance) {
          updateAppearance({ ...optimisticAppearance, color_mode: 'plugin' })
        }
        return
      }
      if (pluginsRef.current === optimistic) {
        fetchEpochRef.current += 1
        commitPlugins(before)
        if (appearanceRef.current === optimisticAppearance) commitAppearance(beforeAppearance)
      }
    }, { kind: 'palette', id: pluginId })
  }

  const stopPalette = (pluginId: string): Promise<void> => {
    const before = pluginsRef.current
    const beforeAppearance = appearanceRef.current
    const optimisticAppearance = beforeAppearance.color_mode === 'plugin'
      ? { ...beforeAppearance, color_mode: 'default' as ColorMode }
      : beforeAppearance
    const optimistic = applyPluginPref(before, pluginId, false)
    fetchEpochRef.current += 1
    commitPlugins(optimistic)
    if (optimisticAppearance !== beforeAppearance) commitAppearance(optimisticAppearance)
    return runPluginTask(async () => {
      const ok = await postPluginPref(pluginId, false)
      if (ok) {
        if (appearanceRef.current === optimisticAppearance && optimisticAppearance !== beforeAppearance) {
          updateAppearance({ ...optimisticAppearance, color_mode: 'default' })
        }
        return
      }
      if (pluginsRef.current === optimistic) {
        fetchEpochRef.current += 1
        commitPlugins(before)
        if (appearanceRef.current === optimisticAppearance) commitAppearance(beforeAppearance)
      }
    }, { kind: 'palette', id: pluginId })
  }

  const previewCustomColors = (colors: Record<string, string> | null) => {
    setPreviewColors(colors ? sanitizeCustomColors(colors) : null)
  }

  const saveCustomColors = (colors: Record<string, string>) => {
    const clean = sanitizeCustomColors(colors)
    const next = { ...appearanceRef.current, color_mode: 'custom' as ColorMode }
    setCustomColors(clean)
    setPreviewColors(null)
    commitAppearance(next)
    queueSave({ appearance: next, chat_style: next.density, theme_colors: clean })
  }

  const resetCustomColors = () => {
    const next = { ...appearanceRef.current, color_mode: 'default' as ColorMode }
    setCustomColors({})
    setPreviewColors(null)
    commitAppearance(next)
    queueSave({ appearance: next, chat_style: next.density, theme_colors: {} })
  }

  const setEffectBinding = (event: AppearanceEvent, source: string) => {
    const current = appearanceRef.current
    const effects = { ...current.effects }
    if (source === 'default') delete effects[event]
    else effects[event] = source
    updateAppearance({ ...current, effects })
  }

  const applyEffectPlugin = (
    pluginId: string, mode: 'all' | 'pick', events: string[],
  ): Promise<void> => runPluginTask(async () => {
    const plugin = pluginsRef.current.find((item) => item.id === pluginId)
    const declared = plugin?.effect ? Object.keys(plugin.effect.events || {}) : []
    const ok = await postPluginPref(pluginId, true)
    if (!ok) return
    const current = appearanceRef.current
    const nextEffects = mergeEffectBindings(current.effects, pluginId, mode, events, declared)
    const schema = plugin?.effect?.config_schema
    const currentParams = effectParamsRef.current
    let nextParams = currentParams
    if (plugin && schema && Object.keys(schema).length > 0 && !currentParams[plugin.id]) {
      nextParams = { ...currentParams, [plugin.id]: normalizeEffectParams(schema, null) }
      commitEffectParams(nextParams)
    }
    updateAppearance({ ...current, effects: nextEffects })
    if (nextParams !== currentParams) queueSave({ effect_params: nextParams })
  }, { kind: 'effect', id: pluginId })

  const disableEffectPlugin = (pluginId: string): Promise<void> => runPluginTask(async () => {
    const before = pluginsRef.current
    const optimistic = applyPluginPref(before, pluginId, false)
    fetchEpochRef.current += 1
    commitPlugins(optimistic)
    const ok = await postPluginPref(pluginId, false)
    if (!ok && pluginsRef.current === optimistic) {
      fetchEpochRef.current += 1
      commitPlugins(before)
    }
  }, { kind: 'effect', id: pluginId })

  const setEffectParams = (pluginId: string, params: EffectParams) => {
    const plugin = pluginsRef.current.find((item) => item.id === pluginId)
    const normalized = plugin?.effect
      ? normalizeEffectParams(plugin.effect.config_schema, params)
      : params
    const next = { ...effectParamsRef.current, [pluginId]: normalized }
    commitEffectParams(next)
    pendingEffectParamsRef.current = next
    // 滑杆拖动会连续触发更新，合并为一次保存。
    if (effectParamsTimerRef.current !== null) window.clearTimeout(effectParamsTimerRef.current)
    effectParamsTimerRef.current = window.setTimeout(() => {
      effectParamsTimerRef.current = null
      pendingEffectParamsRef.current = null
      queueSave({ effect_params: next })
    }, 400)
  }

  const value: AppearanceContextValue = {
    appearance,
    plugins,
    pluginsLoading,
    pendingPluginOp,
    customColors,
    appliedColors,
    effectParams,
    refreshPlugins,
    setDensity,
    selectStyle,
    setColorMode,
    selectPalette,
    stopPalette,
    previewCustomColors,
    saveCustomColors,
    resetCustomColors,
    setEffectBinding,
    applyEffectPlugin,
    disableEffectPlugin,
    setEffectParams,
  }

  return (
    <AppearanceContext.Provider value={value}>
      <BubbleInkContext.Provider value={bubbleInk}>{children}</BubbleInkContext.Provider>
    </AppearanceContext.Provider>
  )
}

/** 气泡排版明暗：face 与 self 各自为 true（浅色文字）、false（深色文字）或 null（文字色无法解析）。 */
export function useBubbleInk(): BubbleInkMode | null {
  return useContext(BubbleInkContext)
}

export function useAppearance(): AppearanceContextValue {
  const context = useContext(AppearanceContext)
  if (!context) throw new Error('useAppearance 必须在 AppearanceProvider 内使用')
  return context
}
