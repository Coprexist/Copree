/**
 * 外观应用：把当前主题、配色与密度写入根元素，并计算页面级主题变量。
 *
 * 本模块是外观 CSS 变量的唯一写入者。每次应用先移除上一次写入的全部变量，
 * 再写入本次的值；核心默认值由 index.css 的 :root 与 .dark 提供。
 * 页面级变量由 computePageVars 计算，Layout 写入带 [data-page] 的节点。
 */
import { hexToRgbTriplet, normalizeHex } from './contrast'
import { BUBBLE_FONT_FAMILIES } from './bubble'
import {
  ART_KEY_RE,
  ART_PATH_RE,
  COLOR_GROUP_KEY_SET,
  COLOR_GROUP_KEYS,
  CORE_COLOR_GROUPS,
  CORE_LISTS,
  CORE_MATERIAL,
  CORE_SCROLLBAR,
  CORE_TOKENS,
  CORE_TYPOGRAPHY,
  MATERIAL_KEYS,
  ROLE_KEYS,
  SHAPE_KEYS,
  STRUCT_KEYS,
  SURFACE_KEYS,
  TABLE_SURFACE_KEYS,
  expandColorRef,
  expandCssValue,
  resolveColorGroups,
  styleUsable,
  type AppearancePrefs,
  type PalettePayload,
  type StylePayload,
  type ThemeMode,
} from './types'
import { saveAppliedVars } from './storage'
import { PAGE_SURFACE_KEYS, PAGE_TOKEN_KEYS, type PageId } from './pages'

const TYPOGRAPHY_VAR_KEYS = [
  'bubble_face_ink_rgb', 'bubble_self_ink_rgb',
  'bubble_font_family', 'bubble_font_size', 'bubble_font_weight', 'bubble_line_height',
] as const

const TABLE_SURFACE_SET: ReadonlySet<string> = new Set(TABLE_SURFACE_KEYS)
const SURFACE_CURRENT_KEYS = SURFACE_KEYS.filter((key) => !TABLE_SURFACE_SET.has(key))
const SURFACE_TABLE_VAR_KEYS = TABLE_SURFACE_KEYS.flatMap((key) => [key + '_light', key + '_dark'])

/** 形状字段到全局圆角变量的映射；核心默认值在 index.css 的 --r-* 定义。 */
const SHAPE_VAR_NAMES: Record<string, string> = {
  control_radius: '--r-control',
  card_radius: '--r-card',
  dialog_radius: '--r-dialog',
}

const MANAGED_VARS: readonly string[] = [
  ...[
    ...STRUCT_KEYS, ...ROLE_KEYS, ...MATERIAL_KEYS, ...COLOR_GROUP_KEYS, ...TYPOGRAPHY_VAR_KEYS,
    ...SURFACE_CURRENT_KEYS, ...SURFACE_TABLE_VAR_KEYS,
  ].map((key) => '--tw-' + key.replace(/_/g, '-')),
  ...Object.values(SHAPE_VAR_NAMES),
  '--tw-scrollbar-thumb', '--tw-scrollbar-thumb-hover', '--tw-scrollbar-track', '--tw-scrollbar-radius', '--scrollbar-w',
  '--tw-list-row-px', '--tw-list-row-py', '--tw-list-divider', '--tw-list-active-bar-w',
]

const STRUCT_SET: ReadonlySet<string> = new Set(STRUCT_KEYS)
const ROLE_SET: ReadonlySet<string> = new Set(ROLE_KEYS)
const MATERIAL_SET: ReadonlySet<string> = new Set(MATERIAL_KEYS)
const SHAPE_SET: ReadonlySet<string> = new Set(SHAPE_KEYS)

function cssVarName(key: string): string {
  return '--tw-' + key.replace(/_/g, '-')
}

export interface AppearanceInput {
  theme: ThemeMode
  appearance: AppearancePrefs
  style: StylePayload | null
  palette: PalettePayload | null
  customColors: Record<string, string>
  /** 主题插件 id：用于拼装 --theme-art-* 资源地址；缺省时不写入美术变量。 */
  stylePluginId?: string
  /** 主题美术资源的 API 基地址，默认 /api；预览 iframe 传入绝对地址。 */
  artBase?: string
}

const ART_VAR_PREFIX = '--theme-art-'

/** 拼装主题美术资源地址：路径逐段编码，内容哈希作为版本参数。 */
function artUrl(base: string, pluginId: string, path: string, hash: string): string {
  const prefix = base.replace(/\/+$/, '')
  const encoded = path.split('/').map(encodeURIComponent).join('/')
  const version = hash ? '?v=' + encodeURIComponent(hash) : ''
  return prefix + '/plugins/' + encodeURIComponent(pluginId) + '/art/' + encoded + version
}

/** 主题未声明表格表面时，按该模式的色阶推导表头、斑马纹与悬停色。 */
function tableSurfaceDefaults(mode: ThemeMode, groups: Record<string, string>): Record<string, string> {
  const pick = (key: string): string => hexToRgbTriplet(groups[key] || CORE_COLOR_GROUPS[mode][key] || '')
  const light = mode === 'light'
  const head = pick(light ? 'primary_100' : 'primary_900')
  const zebra = pick(light ? 'primary_50' : 'primary_800')
  const hover = pick(light ? 'primary_100' : 'primary_600')
  return {
    table_head: head ? 'rgb(' + head + ')' : '',
    table_zebra: zebra ? 'rgb(' + zebra + (light ? ')' : ' / 0.5)') : '',
    table_hover: hover ? 'rgb(' + hover + (light ? ')' : ' / 0.8)') : '',
  }
}

/** 计算本次应写入的变量表；不访问 DOM，供应用函数与检查脚本共用。 */
export function computeAppearanceVars(input: AppearanceInput): Record<string, string> {
  const vars: Record<string, string> = {}
  const set = (key: string, value: string) => {
    if (value) vars[cssVarName(key)] = value
  }
  const groups = resolveColorGroups({
    theme: input.theme,
    colorMode: input.appearance.color_mode,
    style: input.style,
    palette: input.palette,
    customColors: input.customColors,
  })
  if (styleUsable(input.style)) {
    const tokens = input.style.tokens[input.theme] || {}
    for (const key of STRUCT_KEYS) {
      if (!STRUCT_SET.has(key)) continue
      const hex = normalizeHex(tokens[key])
      if (hex) set(key, hexToRgbTriplet(hex))
    }
    const roles = input.style.roles?.[input.theme] || {}
    for (const [key, value] of Object.entries(roles)) {
      if (!ROLE_SET.has(key)) continue
      set(key, expandColorRef(value))
    }
    const material = input.style.material?.[input.theme] || {}
    for (const [key, value] of Object.entries(material)) {
      if (!MATERIAL_SET.has(key)) continue
      set(key, expandCssValue(value))
    }
    const typography = input.style.typography?.[input.theme]
    if (typography) {
      const rgbRef = (value: string): string => {
        const text = value.trim()
        if (text.startsWith('$')) {
          return 'var(--tw-' + text.slice(1).replace(/_/g, '-') + ')'
        }
        const hex = normalizeHex(text)
        return hex ? hexToRgbTriplet(hex) : ''
      }
      if (typography.bubble_face_ink) set('bubble_face_ink_rgb', rgbRef(typography.bubble_face_ink))
      if (typography.bubble_self_ink) set('bubble_self_ink_rgb', rgbRef(typography.bubble_self_ink))
      const family = typography.bubble_font_family
      if (family && BUBBLE_FONT_FAMILIES[family]) set('bubble_font_family', BUBBLE_FONT_FAMILIES[family])
      if (typeof typography.bubble_font_size === 'number') set('bubble_font_size', typography.bubble_font_size + 'px')
      if (typeof typography.bubble_font_weight === 'number') set('bubble_font_weight', String(typography.bubble_font_weight))
      if (typeof typography.bubble_line_height === 'number') set('bubble_line_height', String(typography.bubble_line_height))
    }
    const surfaces = input.style.surfaces
    // 表格字段始终写两套：未声明时按该模式色阶推导；当前主题变量由 index.css 选择，深色气泡直接取深色套。
    for (const mode of ['light', 'dark'] as const) {
      const values = surfaces?.[mode] || {}
      const modeGroups = mode === input.theme
        ? groups
        : resolveColorGroups({
          theme: mode,
          colorMode: input.appearance.color_mode,
          style: input.style,
          palette: input.palette,
          customColors: input.customColors,
        })
      const defaults = tableSurfaceDefaults(mode, modeGroups)
      for (const key of TABLE_SURFACE_KEYS) {
        const value = values[key]
        const expanded = typeof value === 'string' ? expandColorRef(value) : ''
        const resolved = expanded || defaults[key] || ''
        if (resolved) set(key + '_' + mode, resolved)
      }
    }
    if (surfaces) {
      const current = surfaces[input.theme] || {}
      for (const key of SURFACE_CURRENT_KEYS) {
        const value = current[key]
        const expanded = typeof value === 'string' ? expandColorRef(value) : ''
        if (expanded) set(key, expanded)
      }
    }
    const shapes = input.style.shapes
    if (shapes) {
      for (const [key, value] of Object.entries(shapes)) {
        const name = SHAPE_VAR_NAMES[key]
        if (!name || !SHAPE_SET.has(key) || typeof value !== 'string' || !value.trim()) continue
        vars[name] = value.trim()
      }
    }
    const scrollbar = input.style.scrollbar?.[input.theme]
    if (scrollbar) {
      // 滑块颜色以 RGB 三元组写入；未声明悬停色时沿用滑块色，避免回退到核心色。
      const thumb = normalizeHex(scrollbar.thumb || '')
      if (thumb) set('scrollbar-thumb', hexToRgbTriplet(thumb))
      const hover = normalizeHex(scrollbar.thumb_hover || '') || thumb
      if (hover) set('scrollbar-thumb-hover', hexToRgbTriplet(hover))
      const track = typeof scrollbar.track === 'string' ? expandColorRef(scrollbar.track) : ''
      if (track) set('scrollbar-track', track)
      if (typeof scrollbar.width === 'string' && scrollbar.width.trim()) {
        vars['--scrollbar-w'] = scrollbar.width.trim()
      }
      if (typeof scrollbar.thumb_radius === 'string' && scrollbar.thumb_radius.trim()) {
        vars['--tw-scrollbar-radius'] = scrollbar.thumb_radius.trim()
      }
    }
    const lists = input.style.lists?.[input.theme]
    if (lists) {
      if (typeof lists.row_padding_x === 'string' && lists.row_padding_x.trim()) {
        vars['--tw-list-row-px'] = lists.row_padding_x.trim()
      }
      if (typeof lists.row_padding_y === 'string' && lists.row_padding_y.trim()) {
        vars['--tw-list-row-py'] = lists.row_padding_y.trim()
      }
      const divider = typeof lists.divider === 'string' ? expandColorRef(lists.divider) : ''
      if (divider) vars['--tw-list-divider'] = divider
      if (typeof lists.active_bar_width === 'string' && lists.active_bar_width.trim()) {
        vars['--tw-list-active-bar-w'] = lists.active_bar_width.trim()
      }
    }
    const art = input.style.art?.[input.theme]
    const pluginId = input.stylePluginId || ''
    if (art && pluginId) {
      const base = input.artBase || '/api'
      for (const [key, value] of Object.entries(art)) {
        if (!ART_KEY_RE.test(key)) continue
        if (typeof value !== 'object' || value === null) continue
        const asset = value as { path?: unknown; hash?: unknown }
        if (typeof asset.path !== 'string' || !ART_PATH_RE.test(asset.path)) continue
        const hash = typeof asset.hash === 'string' ? asset.hash : ''
        vars[ART_VAR_PREFIX + key] = 'url("' + artUrl(base, pluginId, asset.path, hash) + '")'
      }
    }
  }
  for (const [key, value] of Object.entries(groups)) {
    if (!COLOR_GROUP_KEY_SET.has(key)) continue
    const hex = normalizeHex(value)
    if (hex) set(key, hexToRgbTriplet(hex))
  }
  return vars
}

/**
 * 计算主题预览变量：把主题缺省的材质、排版、滚动条、列表与配色补齐为核心默认值，
 * 再复用根变量计算。预览容器设置这些变量后只依赖自身，不继承当前生效主题的变量。
 */
export function computeStylePreviewVars(input: AppearanceInput): Record<string, string> {
  const usable = styleUsable(input.style) ? input.style : null
  const complete: StylePayload = {
    tokens: {
      light: { ...CORE_TOKENS.light, ...(usable?.tokens.light || {}) },
      dark: { ...CORE_TOKENS.dark, ...(usable?.tokens.dark || {}) },
    },
    roles: {
      light: { ...(usable?.roles.light || {}) },
      dark: { ...(usable?.roles.dark || {}) },
    },
    material: {
      light: { ...CORE_MATERIAL.light, ...(usable?.material?.light || {}) },
      dark: { ...CORE_MATERIAL.dark, ...(usable?.material?.dark || {}) },
    },
    colors: {
      light: { ...CORE_COLOR_GROUPS.light, ...(usable?.colors?.light || {}) },
      dark: { ...CORE_COLOR_GROUPS.dark, ...(usable?.colors?.dark || {}) },
    },
    typography: {
      light: { ...CORE_TYPOGRAPHY, ...(usable?.typography?.light || {}) },
      dark: { ...CORE_TYPOGRAPHY, ...(usable?.typography?.dark || {}) },
    },
    surfaces: usable?.surfaces || { light: {}, dark: {} },
    shapes: usable?.shapes || {},
    scrollbar: {
      light: { ...CORE_SCROLLBAR.light, ...(usable?.scrollbar?.light || {}) },
      dark: { ...CORE_SCROLLBAR.dark, ...(usable?.scrollbar?.dark || {}) },
    },
    lists: {
      light: { ...CORE_LISTS.light, ...(usable?.lists?.light || {}) },
      dark: { ...CORE_LISTS.dark, ...(usable?.lists?.dark || {}) },
    },
    pages: usable?.pages,
    art: usable?.art,
    errors: [],
  }
  return computeAppearanceVars({ ...input, style: complete })
}

/**
 * 计算页面级主题变量：取主题 pages 中该页当前主题的结构色与表面色，
 * 转换为 --tw-* 变量；无页面标识、无主题或载荷无效时返回空对象。
 */
export function computePageVars(
  pageId: PageId | null | undefined,
  theme: ThemeMode,
  style: StylePayload | null | undefined,
): Record<string, string> {
  const vars: Record<string, string> = {}
  if (!pageId || !style || !styleUsable(style)) return vars
  const values = style.pages?.[pageId]?.[theme]
  if (!values) return vars
  for (const [key, raw] of Object.entries(values)) {
    if (typeof raw !== 'string') continue
    const name = '--tw-' + key.replace(/_/g, '-')
    if ((PAGE_TOKEN_KEYS as readonly string[]).includes(key)) {
      const hex = normalizeHex(raw)
      if (hex) vars[name] = hexToRgbTriplet(hex)
    } else if ((PAGE_SURFACE_KEYS as readonly string[]).includes(key)) {
      const value = expandColorRef(raw)
      if (value) vars[name] = value
    }
  }
  return vars
}

/** 应用变量与根属性，并保存首屏快照。 */
export function applyAppearanceState(
  input: AppearanceInput & { appearMode: 'default' | 'off' | 'plugin'; themeId?: string | null },
): void {
  if (typeof document === 'undefined') return
  const root = document.documentElement
  for (const name of MANAGED_VARS) root.style.removeProperty(name)
  // 美术变量键名随主题变化，按前缀清理上一次写入的全部键。
  for (let index = root.style.length - 1; index >= 0; index -= 1) {
    const name = root.style[index]
    if (name && name.startsWith(ART_VAR_PREFIX)) root.style.removeProperty(name)
  }
  const vars = computeAppearanceVars({
    ...input,
    stylePluginId: input.stylePluginId || input.themeId || undefined,
  })
  for (const [name, value] of Object.entries(vars)) root.style.setProperty(name, value)
  root.dataset.uiDensity = input.appearance.density
  root.dataset.colorMode = input.appearance.color_mode
  root.dataset.effectAppear = input.appearMode
  if (input.themeId) root.dataset.theme = input.themeId
  else root.removeAttribute('data-theme')
  saveAppliedVars(input.theme, vars)
}
