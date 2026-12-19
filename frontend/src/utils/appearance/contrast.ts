/**
 * 颜色换算与对比度：hex 与 rgb 三元组互转、WCAG 相对亮度与对比度、从根元素读取当前色值。
 *
 * 纯计算函数不访问 DOM；读取函数只在浏览器组件中调用。
 */

/** 把 #RGB 或 #RRGGBB 规范为小写 #rrggbb；非法值返回 null。 */
export function normalizeHex(value: unknown): string | null {
  if (typeof value !== 'string') return null
  const text = value.trim()
  if (/^#[0-9a-fA-F]{3}$/.test(text)) {
    return ('#' + text.slice(1).split('').map((ch) => ch + ch).join('')).toLowerCase()
  }
  if (/^#[0-9a-fA-F]{6}$/.test(text)) return text.toLowerCase()
  return null
}

/** hex (#RRGGBB) 转 CSS 变量使用的 "r g b" 三元组；非法值返回空字符串。 */
export function hexToRgbTriplet(hex: string): string {
  const normalized = normalizeHex(hex)
  if (!normalized) return ''
  const raw = normalized.slice(1)
  return (
    parseInt(raw.slice(0, 2), 16) + ' ' +
    parseInt(raw.slice(2, 4), 16) + ' ' +
    parseInt(raw.slice(4, 6), 16)
  )
}

/** rgb 三元组转 hex；非法值返回空字符串。 */
export function rgbTripletToHex(rgb: string): string {
  const parts = rgb.trim().split(/\s+/).map(Number)
  if (parts.length < 3 || parts.some((n) => !Number.isFinite(n))) return ''
  return '#' + parts.slice(0, 3).map((n) => {
    const c = Math.max(0, Math.min(255, Math.round(n))).toString(16)
    return c.length === 1 ? '0' + c : c
  }).join('').toUpperCase()
}

function channelLuminance(channel: number): number {
  const c = channel / 255
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
}

/** WCAG 2.x 相对亮度；非法 hex 返回 NaN。 */
export function relativeLuminance(hex: string): number {
  const normalized = normalizeHex(hex)
  if (!normalized) return NaN
  const raw = normalized.slice(1)
  const r = channelLuminance(parseInt(raw.slice(0, 2), 16))
  const g = channelLuminance(parseInt(raw.slice(2, 4), 16))
  const b = channelLuminance(parseInt(raw.slice(4, 6), 16))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

/** WCAG 对比度（1 到 21）；任一颜色非法时返回 0。 */
export function contrastRatio(foreground: string, background: string): number {
  const first = relativeLuminance(foreground)
  const second = relativeLuminance(background)
  if (!Number.isFinite(first) || !Number.isFinite(second)) return 0
  const lighter = Math.max(first, second)
  const darker = Math.min(first, second)
  return (lighter + 0.05) / (darker + 0.05)
}

/** 从根元素读取一个 --tw-* 变量的当前 hex；变量缺失或不是三元组时返回空字符串。 */
export function readThemeVarHex(variable: string): string {
  if (typeof document === 'undefined') return ''
  const value = getComputedStyle(document.documentElement).getPropertyValue(variable).trim()
  return value ? rgbTripletToHex(value) : ''
}

/** 读取当前生效的一组色组 hex；未定义的键不返回。 */
export function readThemeColorGroups(keys: readonly string[]): Record<string, string> {
  const out: Record<string, string> = {}
  for (const key of keys) {
    const hex = readThemeVarHex('--tw-' + key.replace(/_/g, '-'))
    if (hex) out[key] = hex
  }
  return out
}
