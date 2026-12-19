/**
 * 气泡排版：字体枚举对应的字体栈，以及气泡内部配色的明暗判定。
 *
 * 本模块只包含纯常量与纯函数，不访问 DOM 与网络。判定规则：取当前生效的气泡文字色
 * （样式 typography 声明的值，或默认的 $text-primary 与 $bubble-ink），计算 WCAG 相对亮度；
 * 高于阈值时气泡内部使用深色底配色，否则使用浅色底配色。
 */
import { normalizeHex, relativeLuminance } from './contrast'
import {
  CORE_COLOR_GROUPS,
  CORE_TOKENS,
  resolveColorGroups,
  styleUsable,
  type ColorMode,
  type PalettePayload,
  type StylePayload,
  type ThemeMode,
} from './types'

/** 字体枚举对应的字体栈；值由前端写入 CSS 变量，插件不能提供任意字体栈。 */
export const BUBBLE_FONT_FAMILIES: Record<string, string> = {
  inherit: 'inherit',
  sans: 'Inter, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Noto Sans SC", "PingFang SC", "Microsoft YaHei", sans-serif',
  serif: '"Noto Serif SC", "Songti SC", SimSun, Georgia, "Times New Roman", serif',
  mono: '"JetBrains Mono", "SF Mono", Fira Code, Consolas, "Liberation Mono", monospace',
  rounded: '"SF Pro Rounded", "Hiragino Maru Gothic ProN", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif',
}

/** 文字色相对亮度高于该值时，气泡内部使用深色底配色。 */
export const BUBBLE_INK_LIGHT_THRESHOLD = 0.5

const DEFAULT_FACE_INK = '$text-primary'
const DEFAULT_SELF_INK = '$bubble-ink'

export interface BubbleInkMode {
  /** true 表示浅色文字（内部使用深色底配色）；null 表示文字色无法解析，调用方回退默认明暗。 */
  face: boolean | null
  self: boolean | null
}

/** 由当前生效的气泡文字色判断内部配色应按深色底还是浅色底。 */
export function resolveBubbleInkIsLight(
  style: StylePayload | null,
  theme: ThemeMode,
  colorMode: ColorMode,
  palette: PalettePayload | null,
  customColors: Record<string, string>,
): BubbleInkMode {
  const activeStyle = styleUsable(style) ? style! : null
  const typography = activeStyle?.typography?.[theme]
  const tokens = { ...CORE_TOKENS[theme], ...(activeStyle?.tokens[theme] ?? {}) }
  const groups = resolveColorGroups({ theme, colorMode, style: activeStyle, palette, customColors })
  const resolveHex = (value: string | undefined, fallback: string): string => {
    const text = (value || fallback).trim()
    if (text.startsWith('$')) {
      const key = text.slice(1).replace(/-/g, '_')
      return normalizeHex(tokens[key] || groups[key] || CORE_COLOR_GROUPS[theme][key] || '') || ''
    }
    return normalizeHex(text) || ''
  }
  const isLight = (value: string | undefined, fallback: string): boolean | null => {
    const hex = resolveHex(value, fallback)
    if (!hex) return null
    return relativeLuminance(hex) > BUBBLE_INK_LIGHT_THRESHOLD
  }
  return {
    face: isLight(typography?.bubble_face_ink, DEFAULT_FACE_INK),
    self: isLight(typography?.bubble_self_ink, DEFAULT_SELF_INK),
  }
}
