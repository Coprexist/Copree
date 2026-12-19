/**
 * 外观协议类型与纯函数。
 *
 * 字段与 backend/app/utils/pure/appearance.py 保持一致；本文件不访问 DOM 与网络，
 * 组件、上下文与检查脚本共用同一份解析规则。
 */
import { normalizeHex } from './contrast'

export type Density = 'cozy' | 'compact'
export type ColorMode = 'default' | 'custom' | 'plugin'
export type ThemeMode = 'light' | 'dark'

/** 可绑定特效的事件：顺序与文档、i18n 文案一致。 */
export const APPEARANCE_EVENTS = [
  'message:appear',
  'message:reply',
  'message:mention',
  'message:revoke',
  'message:send',
  'unread:locate',
  'typing',
] as const
export type AppearanceEvent = typeof APPEARANCE_EVENTS[number]

/** 事件名称与说明的 i18n key。 */
export const EVENT_TEXT_KEYS: Record<AppearanceEvent, { label: string; desc: string }> = {
  'message:appear': { label: 'appearance:eventAppear', desc: 'appearance:eventAppearDesc' },
  'message:reply': { label: 'appearance:eventReply', desc: 'appearance:eventReplyDesc' },
  'message:mention': { label: 'appearance:eventMention', desc: 'appearance:eventMentionDesc' },
  'message:revoke': { label: 'appearance:eventRevoke', desc: 'appearance:eventRevokeDesc' },
  'message:send': { label: 'appearance:eventSend', desc: 'appearance:eventSendDesc' },
  'unread:locate': { label: 'appearance:eventUnread', desc: 'appearance:eventUnreadDesc' },
  'typing': { label: 'appearance:eventTyping', desc: 'appearance:eventTypingDesc' },
}

export const STRUCT_KEYS = [
  'canvas', 'surface', 'elevated', 'border',
  'text_primary', 'text_secondary', 'text_muted',
] as const

export const ROLE_KEYS = [
  'action_bg', 'action_hover', 'action_ink',
  'danger_bg', 'danger_hover', 'danger_ink',
  'success_bg', 'success_hover', 'success_ink',
  'accent_bg', 'accent_hover', 'accent_ink',
  'focus_ring',
] as const

export const MATERIAL_KEYS = [
  'bubble_face_bg', 'bubble_face_border', 'bubble_face_shadow', 'bubble_face_radius',
  'bubble_self_bg', 'bubble_self_border', 'bubble_self_shadow', 'bubble_self_radius',
  'elev_sm', 'elev_md', 'elev_lg', 'elev_xl', 'elev_2xl',
] as const

/** 排版字段：气泡文字色、字体、字号、字重与行高；按浅色与深色主题分别设置。 */
export const TYPOGRAPHY_KEYS = [
  'bubble_face_ink', 'bubble_self_ink',
  'bubble_font_family', 'bubble_font_size', 'bubble_font_weight', 'bubble_line_height',
] as const

export const ELEV_KEYS = ['elev_sm', 'elev_md', 'elev_lg', 'elev_xl', 'elev_2xl'] as const

/** 表面字段：按浅色与深色主题设置侧栏、列表与表格颜色；顺序与后端 appearance.py 一致。 */
export const SURFACE_KEYS = [
  'sidebar', 'chatlist', 'contacts',
  'list_hover', 'list_active', 'list_active_border', 'list_active_ink',
  'table_head', 'table_zebra', 'table_hover', 'table_border',
] as const

/** 表格字段使用深色主题值覆盖深色气泡内的表格，其余字段取当前主题。 */
export const TABLE_SURFACE_KEYS = ['table_head', 'table_zebra', 'table_hover', 'table_border'] as const

/** 形状字段：全局圆角覆盖，取值语法与气泡圆角一致。 */
export const SHAPE_KEYS = ['control_radius', 'card_radius', 'dialog_radius'] as const

/** 滚动条字段：按浅色与深色主题设置；顺序与后端 appearance.py 一致。 */
export const SCROLLBAR_KEYS = ['thumb', 'thumb_hover', 'track', 'width', 'thumb_radius'] as const

/** 列表字段：按浅色与深色主题设置行内边距、分隔线与选中指示条宽度；顺序与后端一致。 */
export const LIST_KEYS = ['row_padding_x', 'row_padding_y', 'divider', 'active_bar_width'] as const

const COLOR_GROUP_STEPS: Record<string, readonly number[]> = {
  primary: [50, 100, 200, 300, 400, 500, 600, 700, 800, 900],
  accent: [50, 100, 200, 300, 400, 500, 600, 700],
  mint: [50, 100, 200, 300, 400, 500, 600, 700, 800, 900],
  azure: [50, 100, 200, 300, 400, 500, 600, 700],
  cyan: [50, 100, 200, 300, 400, 500, 600, 700],
  rose: [50, 100, 200, 300, 400, 500, 600, 700, 800, 900],
}

/** 颜色组键：与 tailwind.config.js 的色板键一致，另加气泡三键。 */
export const COLOR_GROUP_KEYS: readonly string[] = [
  ...Object.entries(COLOR_GROUP_STEPS).flatMap(([family, steps]) => steps.map((step) => family + '_' + step)),
  'bubble', 'bubble_ink', 'bubble_glow',
]
export const COLOR_GROUP_KEY_SET: ReadonlySet<string> = new Set(COLOR_GROUP_KEYS)

/** 调色台编辑的 9 个关键色；其他色阶由主题推荐配色或核心默认值补齐。 */
export const PALETTE_EDITOR_KEYS = [
  'primary_400', 'primary_500', 'primary_600',
  'accent_400', 'accent_500',
  'mint_400', 'mint_500',
  'rose_400', 'rose_500',
] as const
export type PaletteEditorKey = typeof PALETTE_EDITOR_KEYS[number]

/** 调色台每个关键色的候选色；标签只用于 title 属性，不显示为文案。 */
export const PALETTE_CANDIDATES: Record<PaletteEditorKey, readonly string[]> = {
  primary_400: ['#8B5CF6', '#7C3AED', '#A78BFA', '#9B7BFA', '#7E69EA', '#6D28D9', '#6366F1'],
  primary_500: ['#8B5CF6', '#7C3AED', '#A78BFA', '#9B7BFA', '#7E69EA', '#6D28D9', '#6366F1'],
  primary_600: ['#6D28D9', '#7C3AED', '#8B5CF6', '#5B21B6'],
  accent_400: ['#F59E0B', '#FBBF24', '#F0A020', '#E8972C', '#D97706', '#FACC15'],
  accent_500: ['#B45309', '#D97706', '#F59E0B', '#E8972C', '#C2710A'],
  mint_400: ['#22C55E', '#10B981', '#34D399', '#14B8A6', '#059669', '#2DD4BF'],
  mint_500: ['#34D399', '#059669', '#10B981', '#047857', '#0D9488'],
  rose_400: ['#C9364F', '#E84A69', '#E11D48', '#DC2626', '#F26D8D', '#A8283F'],
  rose_500: ['#E84A69', '#E11D48', '#BE123C', '#A8283F', '#DC2626', '#C9364F'],
}

/** 内置配色预设：平台默认紫。我的预设在 ui_prefs.theme_presets 中维护。 */
export const BUILTIN_PALETTE_PRESETS: { id: string; nameKey: string; colors: Record<PaletteEditorKey, string> }[] = [
  {
    id: 'platform-default',
    nameKey: 'settings:themePresetPlatform',
    colors: {
      primary_400: '#6D28D9', primary_500: '#8B5CF6', primary_600: '#6D28D9',
      accent_400: '#FBBF24', accent_500: '#B45309',
      mint_400: '#10B981', mint_500: '#34D399',
      rose_400: '#C9364F', rose_500: '#E84A69',
    },
  },
]

/** 核心默认主题的结构色（与 index.css 的 :root 与 .dark 一致，check-appearance.mjs 校验）。 */
export const CORE_TOKENS: Record<ThemeMode, Record<string, string>> = {
  light: {
    canvas: '#F8FAFC', surface: '#FFFFFF', elevated: '#F3F3F5', border: '#CBD5E1',
    text_primary: '#111827', text_secondary: '#4B5563', text_muted: '#6B7280',
  },
  dark: {
    canvas: '#0C0A14', surface: '#151223', elevated: '#1E1A30', border: '#2A2540',
    text_primary: '#EDE9F6', text_secondary: '#9CA3AF', text_muted: '#6B7280',
  },
}

/** 核心默认颜色组（与 index.css 的 :root 与 .dark 一致，check-appearance.mjs 校验）。 */
export const CORE_COLOR_GROUPS: Record<ThemeMode, Record<string, string>> = {
  light: {
    primary_50: '#F5F3FF', primary_100: '#EDE9FE', primary_200: '#DDD6FE', primary_300: '#C4B5FD', primary_400: '#6D28D9',
    primary_500: '#8B5CF6', primary_600: '#6D28D9', primary_700: '#5B21B6', primary_800: '#4C1D95', primary_900: '#2E1065',
    accent_50: '#FFFBEB', accent_100: '#FEF3C7', accent_200: '#FDE68A', accent_300: '#FCD34D', accent_400: '#FBBF24',
    accent_500: '#B45309', accent_600: '#B45309', accent_700: '#92400E', mint_50: '#ECFDF5', mint_100: '#D1FAE5',
    mint_200: '#A7F3D0', mint_300: '#6EE7B7', mint_400: '#10B981', mint_500: '#34D399', mint_600: '#047857',
    mint_700: '#065F46', mint_800: '#064E3B', mint_900: '#052E2A', azure_50: '#F0F9FF', azure_100: '#E0F2FE',
    azure_200: '#BAE6FD', azure_300: '#7DD3FC', azure_400: '#0284C7', azure_500: '#0EA5E9', azure_600: '#075985',
    azure_700: '#0C4A6E', cyan_50: '#F0F9FB', cyan_100: '#DBF0F5', cyan_200: '#BBE2EB', cyan_300: '#8FCDDC',
    cyan_400: '#2C7387', cyan_500: '#3E97B0', cyan_600: '#29697C', cyan_700: '#205261', rose_50: '#FFF1F2',
    rose_100: '#FFE4E6', rose_200: '#FECDD3', rose_300: '#FDA4AF', rose_400: '#C9364F', rose_500: '#E84A69',
    rose_600: '#BE123C', rose_700: '#9F1239', rose_800: '#881337', rose_900: '#4C0519', bubble: '#8B5CF6',
    bubble_ink: '#FFFFFF', bubble_glow: '#A78BFA',
  },
  dark: {
    primary_50: '#F5F3FF', primary_100: '#EDE9FE', primary_200: '#DDD6FE', primary_300: '#C4B5FD', primary_400: '#A78BFA',
    primary_500: '#8B5CF6', primary_600: '#7C3AED', primary_700: '#6D28D9', primary_800: '#5B21B6', primary_900: '#4C1D95',
    accent_50: '#FFFBEB', accent_100: '#FEF3C7', accent_200: '#FDE68A', accent_300: '#FCD34D', accent_400: '#FBBF24',
    accent_500: '#F59E0B', accent_600: '#D97706', accent_700: '#B45309', mint_50: '#ECFDF5', mint_100: '#D1FAE5',
    mint_200: '#A7F3D0', mint_300: '#6EE7B7', mint_400: '#34D399', mint_500: '#10B981', mint_600: '#059669',
    mint_700: '#047857', mint_800: '#065F46', mint_900: '#064E3B', azure_50: '#F0F9FF', azure_100: '#E0F2FE',
    azure_200: '#BAE6FD', azure_300: '#7DD3FC', azure_400: '#7DD3FC', azure_500: '#38BDF8', azure_600: '#0EA5E9',
    azure_700: '#0284C7', cyan_50: '#F0F9FB', cyan_100: '#DBF0F5', cyan_200: '#BBE2EB', cyan_300: '#8FCDDC',
    cyan_400: '#8FD3E8', cyan_500: '#6FC2DA', cyan_600: '#4E98AF', cyan_700: '#3A768A', rose_50: '#FDF2F4',
    rose_100: '#FBE4E8', rose_200: '#F6C9D1', rose_300: '#F5A5B7', rose_400: '#F26D8D', rose_500: '#E84A69',
    rose_600: '#D63655', rose_700: '#B22C46', rose_800: '#8C2236', rose_900: '#5A1622', bubble: '#4C2E82',
    bubble_ink: '#FFFFFF', bubble_glow: '#A78BFA',
  },
}

/** 核心默认材质（与 index.css 的 :root 与 .dark 一致，check-appearance.mjs 校验）。 */
export const CORE_MATERIAL: Record<ThemeMode, Record<string, string>> = {
  light: {
    bubble_face_bg: 'linear-gradient(to bottom, rgb(var(--tw-surface)), rgb(var(--tw-surface)) 50%, rgb(var(--tw-elevated)))',
    bubble_face_border: '1px solid rgb(var(--tw-primary-500) / 0.2)',
    bubble_face_shadow: 'inset 0 1px 0 rgb(255 255 255 / 0.9), 0 8px 22px -8px rgb(0 0 0 / 0.32)',
    bubble_face_radius: 'var(--r-control) var(--r-dialog) var(--r-dialog) var(--r-dialog)',
    bubble_self_bg: 'linear-gradient(to bottom right, rgb(var(--tw-primary-500)), rgb(var(--tw-primary-500)) 50%, rgb(var(--tw-bubble-glow)))',
    bubble_self_border: '1px solid rgb(255 255 255 / 0.2)',
    bubble_self_shadow: '0 4px 18px -8px rgb(var(--tw-primary-500) / 0.45)',
    bubble_self_radius: 'var(--r-dialog) var(--r-control) var(--r-dialog) var(--r-dialog)',
    elev_sm: '0 1px 2px 0 rgb(0 0 0 / 0.05)',
    elev_md: '0 4px 6px -1px rgb(0 0 0 / 0.1), 0 2px 4px -2px rgb(0 0 0 / 0.1)',
    elev_lg: '0 10px 15px -3px rgb(0 0 0 / 0.1), 0 4px 6px -4px rgb(0 0 0 / 0.1)',
    elev_xl: '0 20px 25px -5px rgb(0 0 0 / 0.1), 0 8px 10px -6px rgb(0 0 0 / 0.1)',
    elev_2xl: '0 25px 50px -12px rgb(0 0 0 / 0.25)',
  },
  dark: {
    bubble_face_bg: 'linear-gradient(to bottom, rgb(var(--tw-surface)), rgb(var(--tw-surface)) 50%, rgb(var(--tw-elevated)))',
    bubble_face_border: '1px solid rgb(var(--tw-primary-400) / 0.25)',
    bubble_face_shadow: 'inset 0 1px 0 rgb(255 255 255 / 0.10), 0 4px 16px -4px rgb(255 255 255 / 0.10), 0 14px 32px -14px rgb(255 255 255 / 0.06)',
    bubble_face_radius: 'var(--r-control) var(--r-dialog) var(--r-dialog) var(--r-dialog)',
    bubble_self_bg: 'linear-gradient(to bottom, rgb(0 0 0 / 0.12), rgb(255 255 255 / 0.06)), linear-gradient(rgb(var(--tw-bubble)), rgb(var(--tw-bubble)))',
    bubble_self_border: '1px solid rgb(var(--tw-primary-400) / 0.25)',
    bubble_self_shadow: 'inset 0 1px 0 rgb(255 255 255 / 0.16), 0 4px 18px -8px rgb(var(--tw-primary-500) / 0.45)',
    bubble_self_radius: 'var(--r-dialog) var(--r-control) var(--r-dialog) var(--r-dialog)',
    elev_sm: '0 1px 2px 0 rgb(0 0 0 / 0.05)',
    elev_md: '0 4px 6px -1px rgb(0 0 0 / 0.1), 0 2px 4px -2px rgb(0 0 0 / 0.1)',
    elev_lg: '0 10px 15px -3px rgb(0 0 0 / 0.1), 0 4px 6px -4px rgb(0 0 0 / 0.1)',
    elev_xl: '0 20px 25px -5px rgb(0 0 0 / 0.1), 0 8px 10px -6px rgb(0 0 0 / 0.1)',
    elev_2xl: '0 25px 50px -12px rgb(0 0 0 / 0.25)',
  },
}

// ── 后端视图类型 ────────────────────────────────────────────────────────

export type LocalizedText = string | { zh: string; en: string; ja: string }

export interface TypographyValues {
  bubble_face_ink?: string
  bubble_self_ink?: string
  bubble_font_family?: string
  bubble_font_size?: number
  bubble_font_weight?: number
  bubble_line_height?: number
}

/** 核心默认排版：与 index.css 的 :root 气泡变量一致；主题未声明的字段回退这些值。 */
export const CORE_TYPOGRAPHY: TypographyValues = {
  bubble_face_ink: '$text-primary',
  bubble_self_ink: '$bubble-ink',
  bubble_font_family: 'inherit',
  bubble_font_size: 14,
  bubble_font_weight: 400,
  bubble_line_height: 1.625,
}

export interface ScrollbarValues {
  thumb?: string
  thumb_hover?: string
  track?: string
  width?: string
  thumb_radius?: string
}

export interface ListValues {
  row_padding_x?: string
  row_padding_y?: string
  divider?: string
  active_bar_width?: string
}

/** 单个页面的浅色与深色覆盖；键为结构色或表面色。 */
export interface PageThemeValues {
  light?: Record<string, string>
  dark?: Record<string, string>
}

/** 核心默认滚动条：与 index.css 的 :root 与 .dark 一致，用于主题缩略预览的变量隔离。 */
export const CORE_SCROLLBAR: Record<ThemeMode, Required<Pick<ScrollbarValues, 'thumb' | 'thumb_hover' | 'track' | 'width' | 'thumb_radius'>>> = {
  light: { thumb: '#CBD5E1', thumb_hover: '#94A3B8', track: 'transparent', width: '5px', thumb_radius: 'calc(var(--scrollbar-w) / 2)' },
  dark: { thumb: '#4A4270', thumb_hover: '#665C94', track: 'transparent', width: '5px', thumb_radius: 'calc(var(--scrollbar-w) / 2)' },
}

/** 核心默认列表：与 index.css 的 :root 一致，用于主题缩略预览的变量隔离。 */
export const CORE_LISTS: Record<ThemeMode, Required<Pick<ListValues, 'row_padding_x' | 'row_padding_y' | 'divider' | 'active_bar_width'>>> = {
  light: { row_padding_x: '12px', row_padding_y: '8px', divider: 'rgb(var(--tw-border) / 0.5)', active_bar_width: '2px' },
  dark: { row_padding_x: '12px', row_padding_y: '8px', divider: 'rgb(var(--tw-border) / 0.5)', active_bar_width: '2px' },
}

/** 主题美术资源：后端校验后返回文件路径、字节数与内容哈希。 */
export interface ArtAsset {
  path: string
  bytes?: number
  hash?: string
}

/** 浅色与深色各自的美术资源表：键名对应 --theme-art-<key> 变量。 */
export interface StyleArt {
  light: Record<string, ArtAsset>
  dark: Record<string, ArtAsset>
}

/** 主题美术协议：键名、资源路径、数量与体积限制，与后端 appearance.py 一致。 */
export const ART_KEY_RE = /^[a-z][a-z0-9_-]{0,31}$/
export const ART_PATH_RE = /^assets\/[A-Za-z0-9][A-Za-z0-9._-]*(?:\/[A-Za-z0-9][A-Za-z0-9._-]*)*\.(?:webp|png|jpg|jpeg)$/
export const ART_MAX_KEYS = 24
export const ART_MAX_FILE_BYTES = 2 * 1024 * 1024
export const ART_MAX_TOTAL_BYTES = 16 * 1024 * 1024
export const ART_ASSET_SUFFIXES = ['.webp', '.png', '.jpg', '.jpeg'] as const

export interface StylePayload {
  tokens: { light: Record<string, string>; dark: Record<string, string> }
  roles: { light: Record<string, string>; dark: Record<string, string> }
  material: { light: Record<string, string>; dark: Record<string, string> }
  colors: { light: Record<string, string>; dark: Record<string, string> }
  typography?: { light: TypographyValues; dark: TypographyValues }
  surfaces?: { light: Record<string, string>; dark: Record<string, string> }
  shapes?: Record<string, string>
  scrollbar?: { light: ScrollbarValues; dark: ScrollbarValues }
  lists?: { light: ListValues; dark: ListValues }
  pages?: Record<string, PageThemeValues>
  art?: StyleArt
  errors: string[]
}

export interface PalettePayload {
  light: Record<string, string>
  dark: Record<string, string>
  errors: string[]
}

export interface EffectEventDef {
  keyframes: string
  animation: string
  duration_ms: number
}

export interface SelectOption {
  value: string
  label: LocalizedText
}

export interface SelectField {
  type: 'select'
  title: LocalizedText
  default: string
  options: SelectOption[]
}

export interface FilterField {
  type: 'filter'
  title: LocalizedText
  default: number
  min: number
  max: number
  step: number
  unit: string
}

export type ConfigField = SelectField | FilterField

export interface EffectPayload {
  events: Record<string, EffectEventDef>
  runtime: string
  config_schema: Record<string, ConfigField>
  errors: string[]
}

/** service 插件的配置字段（后端 config_schema 的 JSON Schema 子集） */
export interface PluginConfigField {
  type?: string
  title?: string
  description?: string
  required?: boolean
  /** true = 机密项：后端加密落库、接口只回"有没有填"，前端用 password 输入 */
  secret?: boolean
  /** JSON Schema 的 format（'textarea' = 明确要多行；长文本不靠这个也能自动升格） */
  format?: string
  items?: { type?: string }
}

/** service 插件的一个实例：一份配置 + 它的运行态（多实例插件每份配置一条） */
export interface PluginServiceInstance {
  /** 实例名（单实例为空串） */
  instance: string
  /** 非机密配置值（机密永不下发，只在 secrets 里标"有没有填"） */
  values: Record<string, string>
  secrets: Record<string, boolean>
  running: boolean
  /** schema 里必填但还没填的键 */
  missing_required: string[]
  /** 插件自己报的运行细节 */
  detail: Record<string, any>
  desired_running: boolean
}

/** service 插件的配置与运行态（仅 category=service 时后端才返回） */
export interface PluginServiceState {
  multi_instance: boolean
  config_schema: Record<string, PluginConfigField>
  instances: PluginServiceInstance[]
}

export type PluginCategory = 'skin' | 'palette' | 'effect' | 'tool' | 'skill' | 'emojipack' | 'world' | 'service' | 'other'

export interface PluginView {
  id: string
  name: string
  description: string
  category: PluginCategory | string
  version: string
  author: string
  icon: string
  builtin: boolean
  global_enabled: boolean
  user_enabled: boolean
  effective: boolean
  is_admin: boolean
  users_count?: number | null
  style?: StylePayload | null
  palette?: PalettePayload | null
  effect?: EffectPayload | null
  /** 主题 CSS（theme.css）的内容哈希；为空表示该插件未提供有效主题 CSS。 */
  theme_css_hash?: string
  tool_key?: string
  emoji_pack?: Record<string, unknown>
  service?: PluginServiceState
}

// ── 外观偏好 ────────────────────────────────────────────────────────────

export interface AppearancePrefs {
  density: Density
  color_mode: ColorMode
  /** 事件 → 'off' 或特效插件 id；缺省表示默认。 */
  effects: Record<string, string>
}

export const DEFAULT_APPEARANCE: AppearancePrefs = {
  density: 'cozy',
  color_mode: 'default',
  effects: {},
}

const PLUGIN_ID_RE = /^[a-z0-9][a-z0-9_.-]{0,39}$/

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** 归一化外观偏好：忽略未知字段与非法值，缺失密度时回退旧 chat_style。 */
export function normalizeAppearance(raw: unknown, legacyDensity?: unknown): AppearancePrefs {
  const source = isRecord(raw) ? raw : {}
  const densityValue = source.density === 'compact' || source.density === 'cozy'
    ? source.density
    : legacyDensity === 'compact' || legacyDensity === 'cozy' ? legacyDensity : 'cozy'
  const colorMode = source.color_mode === 'custom' || source.color_mode === 'plugin' || source.color_mode === 'default'
    ? source.color_mode
    : 'default'
  const effects: Record<string, string> = {}
  if (isRecord(source.effects)) {
    for (const event of APPEARANCE_EVENTS) {
      const value = source.effects[event]
      if (typeof value !== 'string' || value === 'default') continue
      if (value === 'off' || PLUGIN_ID_RE.test(value)) effects[event] = value
    }
  }
  return { density: densityValue, color_mode: colorMode, effects }
}

/** 读取事件上保存的原始绑定：'default'、'off' 或插件 id。 */
export function rawEventBinding(event: AppearanceEvent, prefs: AppearancePrefs): string {
  return prefs.effects[event] ?? 'default'
}

export function styleUsable(style: StylePayload | null | undefined): style is StylePayload {
  if (!style || !Array.isArray(style.errors) || style.errors.length > 0) return false
  return STRUCT_KEYS.every((key) =>
    typeof style.tokens?.light?.[key] === 'string' && typeof style.tokens?.dark?.[key] === 'string',
  )
}

export function paletteUsable(palette: PalettePayload | null | undefined): palette is PalettePayload {
  if (!palette || !Array.isArray(palette.errors) || palette.errors.length > 0) return false
  return Object.keys(palette.light || {}).length > 0 || Object.keys(palette.dark || {}).length > 0
}

export function effectUsable(effect: EffectPayload | null | undefined): effect is EffectPayload {
  return !!effect && Array.isArray(effect.errors) && effect.errors.length === 0
}

/** 当前生效的主题插件；多个时按插件 id 排序取第一个，无效载荷不生效。 */
export function effectiveStylePlugin(plugins: readonly PluginView[]): PluginView | null {
  return plugins
    .filter((p) => p.category === 'skin' && p.effective && styleUsable(p.style))
    .sort((a, b) => a.id.localeCompare(b.id))[0] ?? null
}

/** 当前生效的配色插件；无效载荷不生效。 */
export function effectivePalettePlugin(plugins: readonly PluginView[]): PluginView | null {
  return plugins
    .filter((p) => p.category === 'palette' && p.effective && paletteUsable(p.palette))
    .sort((a, b) => a.id.localeCompare(b.id))[0] ?? null
}

/**
 * 本地应用一个插件偏好：立即更新目标插件的生效状态。
 *
 * 启用主题或配色插件时，同类别其它插件的本地生效状态同时置为 false，
 * 与服务端的同类别互斥规则一致。全局关闭的插件不因本地偏好变为生效。
 */
export function applyPluginPref(
  plugins: readonly PluginView[],
  pluginId: string,
  enabled: boolean,
): PluginView[] {
  const target = plugins.find((plugin) => plugin.id === pluginId)
  return plugins.map((plugin) => {
    if (plugin.id === pluginId) {
      return {
        ...plugin,
        user_enabled: enabled,
        effective: Boolean(enabled && plugin.global_enabled),
      }
    }
    if (
      enabled
      && target
      && (target.category === 'skin' || target.category === 'palette')
      && plugin.category === target.category
    ) {
      return { ...plugin, user_enabled: false, effective: false }
    }
    return plugin
  })
}

/** 切回经典主题：本地停用全部主题插件，等待服务端确认。 */
export function disableStylePlugins(plugins: readonly PluginView[]): PluginView[] {
  return plugins.map((plugin) => (
    plugin.category === 'skin'
      ? { ...plugin, user_enabled: false, effective: false }
      : plugin
  ))
}

/** 插件是否声明了某个事件特效。 */
export function pluginDeclaresEvent(plugin: PluginView, event: string): boolean {
  return plugin.category === 'effect' && effectUsable(plugin.effect) && !!plugin.effect.events[event]
}

/** 可用于某事件的插件：已生效且声明该事件。 */
export function selectableEffectPlugins(plugins: readonly PluginView[], event: string): PluginView[] {
  return plugins.filter((p) => p.effective && pluginDeclaresEvent(p, event))
}

export interface ResolvedEventSource {
  /** 'default'、'off' 或生效的插件 id。 */
  source: string
  plugin: PluginView | null
}

/** 解析事件的生效来源：绑定的插件未生效或未声明事件时回退默认。 */
export function resolveEventSource(
  event: AppearanceEvent,
  prefs: AppearancePrefs,
  plugins: readonly PluginView[],
): ResolvedEventSource {
  const raw = prefs.effects[event]
  if (!raw || raw === 'default') return { source: 'default', plugin: null }
  if (raw === 'off') return { source: 'off', plugin: null }
  const plugin = plugins.find((p) => p.id === raw && p.effective && pluginDeclaresEvent(p, event)) || null
  return plugin ? { source: raw, plugin } : { source: 'default', plugin: null }
}

/** message:appear 的模式：控制核心 .msg-enter 动画是否启用。 */
export function resolveAppearMode(prefs: AppearancePrefs, plugins: readonly PluginView[]): 'default' | 'off' | 'plugin' {
  const resolved = resolveEventSource('message:appear', prefs, plugins)
  if (resolved.source === 'default') return 'default'
  if (resolved.source === 'off') return 'off'
  return 'plugin'
}

/** 生成启用特效插件后的绑定表：all 绑定其全部事件，pick 只绑定勾选事件。 */
export function mergeEffectBindings(
  current: Record<string, string>,
  pluginId: string,
  mode: 'all' | 'pick',
  selectedEvents: readonly string[],
  declaredEvents: readonly string[],
): Record<string, string> {
  const next: Record<string, string> = { ...current }
  if (mode === 'all') {
    for (const event of declaredEvents) next[event] = pluginId
    return next
  }
  const selected = new Set(selectedEvents)
  for (const event of declaredEvents) {
    if (selected.has(event)) {
      next[event] = pluginId
    } else if (next[event] === pluginId) {
      delete next[event]
    }
  }
  return next
}

/** 多语言文案解析：字符串原样返回，对象按当前语言取，缺语言时回退中文。 */
export function localizedText(text: LocalizedText | undefined, lang: string): string {
  if (typeof text === 'string') return text
  if (!text) return ''
  if (lang === 'en' || lang === 'ja') return text[lang] || text.zh || ''
  return text.zh || text.en || ''
}

// ── 颜色组与配色来源 ────────────────────────────────────────────────────

export interface ColorSourceInput {
  theme: ThemeMode
  colorMode: ColorMode
  style: StylePayload | null
  palette: PalettePayload | null
  customColors: Record<string, string>
}

/**
 * 解析当前生效的颜色组：主题推荐配色作为底，自定义色或配色插件在其上覆盖。
 *
 * 自定义色不区分明暗主题，这与 ui_prefs.theme_colors 的既有语义一致。
 */
export function resolveColorGroups(input: ColorSourceInput): Record<string, string> {
  const { theme, colorMode, style, palette, customColors } = input
  const out: Record<string, string> = {}
  if (styleUsable(style)) {
    const base = style.colors?.[theme] || {}
    for (const [key, value] of Object.entries(base)) {
      const hex = normalizeHex(value)
      if (hex && COLOR_GROUP_KEY_SET.has(key)) out[key] = hex
    }
  }
  if (colorMode === 'custom') {
    for (const [key, value] of Object.entries(customColors)) {
      const hex = normalizeHex(value)
      if (hex && COLOR_GROUP_KEY_SET.has(key)) out[key] = hex
    }
  }
  if (colorMode === 'plugin' && paletteUsable(palette)) {
    for (const [key, value] of Object.entries(palette[theme] || {})) {
      const hex = normalizeHex(value)
      if (hex && COLOR_GROUP_KEY_SET.has(key)) out[key] = hex
    }
  }
  return out
}

/** 把 $css-key 或 hex 解析为 hex；未知引用返回空字符串。 */
export function resolveColorRef(
  value: string,
  tokens: Record<string, string>,
  colorGroups: Record<string, string>,
): string {
  const text = value.trim()
  if (text.startsWith('$')) {
    const key = text.slice(1).replace(/-/g, '_')
    return tokens[key] || colorGroups[key] || ''
  }
  return normalizeHex(text) || ''
}

/** 把主题里的颜色引用展开为 CSS 颜色：$text-primary → rgb(var(--tw-text-primary))。 */
export function expandColorRef(value: string): string {
  const text = value.trim()
  if (text.startsWith('$')) {
    const ref = text.slice(1).replace(/_/g, '-')
    return 'rgb(var(--tw-' + ref + '))'
  }
  return normalizeHex(text) || text
}

/** 把材质值中的 $key 占位展开为 rgb(var(--tw-key))；var(--tw-*) 原样保留。 */
export function expandCssValue(value: string): string {
  return value.trim().replace(/\$([a-z0-9_-]+)/g, (_match, ref: string) =>
    'rgb(var(--tw-' + ref.replace(/_/g, '-') + '))',
  )
}

// ── 特效配置字段 ────────────────────────────────────────────────────────

export interface FilterParam {
  enabled: boolean
  value: number
}

export type EffectParams = Record<string, string | FilterParam>

/** 按配置字段定义构造默认参数。 */
export function defaultEffectParams(schema: Record<string, ConfigField> | null | undefined): EffectParams {
  const out: EffectParams = {}
  for (const [key, field] of Object.entries(schema || {})) {
    if (field.type === 'select') out[key] = field.default
    else out[key] = { enabled: false, value: field.default }
  }
  return out
}

/** 归一化特效参数：select 值不在选项内回退默认，滤镜数值夹在上下限之间。 */
export function normalizeEffectParams(
  schema: Record<string, ConfigField> | null | undefined,
  raw: unknown,
): EffectParams {
  const out = defaultEffectParams(schema)
  if (!isRecord(raw)) return out
  for (const [key, field] of Object.entries(schema || {})) {
    const value = raw[key]
    if (field.type === 'select') {
      if (typeof value === 'string' && field.options.some((option) => option.value === value)) out[key] = value
      continue
    }
    if (isRecord(value)) {
      const enabled = value.enabled === true
      const numeric = typeof value.value === 'number' && Number.isFinite(value.value)
        ? Math.min(field.max, Math.max(field.min, value.value))
        : field.default
      out[key] = { enabled, value: numeric }
    }
  }
  return out
}

export interface MagicVisionMigration {
  params: EffectParams
  enabled: boolean
}

/** 把旧版魔视界设置（ui_prefs.magic_vision 或 localStorage）转换为特效插件参数。 */
export function migrateMagicVision(raw: unknown): MagicVisionMigration | null {
  if (!isRecord(raw)) return null
  const params: EffectParams = {}
  const scope = raw.scope === 'all' || raw.scope === 'images' || raw.scope === 'ui' ? raw.scope : 'ui'
  params.scope = scope
  if (isRecord(raw.filters)) {
    for (const [key, value] of Object.entries(raw.filters)) {
      if (!isRecord(value)) continue
      params[key] = {
        enabled: value.enabled === true,
        value: typeof value.value === 'number' && Number.isFinite(value.value) ? value.value : 0,
      }
    }
  }
  return { params, enabled: raw.enabled === true }
}

/** 滤镜字段到 CSS 滤镜函数的映射：与 utils/cssFilters.ts 的 FILTER_DEFS 一致。 */
export function filterCssValue(id: string, value: number): string {
  switch (id) {
    case 'blur': return 'blur(' + value + 'px)'
    case 'brightness': return 'brightness(' + value + '%)'
    case 'contrast': return 'contrast(' + value + '%)'
    case 'drop-shadow': return 'drop-shadow(' + value + 'px ' + value + 'px ' + (value * 0.5) + 'px rgba(0,0,0,.5))'
    case 'grayscale': return 'grayscale(' + value + '%)'
    case 'hue-rotate': return 'hue-rotate(' + value + 'deg)'
    case 'invert': return 'invert(' + value + '%)'
    case 'opacity': return 'opacity(' + value + '%)'
    case 'saturate': return 'saturate(' + value + '%)'
    case 'sepia': return 'sepia(' + value + '%)'
    default: return ''
  }
}

/** 比较两份插件视图列表是否一致；轮询在内容未变化时跳过状态更新，避免触发订阅者重渲染。 */
export function samePluginList(a: readonly PluginView[], b: readonly PluginView[]): boolean {
  if (a === b) return true
  if (a.length !== b.length) return false
  try {
    return JSON.stringify(a) === JSON.stringify(b)
  } catch {
    return false
  }
}
