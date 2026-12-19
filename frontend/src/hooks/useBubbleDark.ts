import { useTheme } from '../context/ThemeContext'
import { useBubbleInk } from '../context/AppearanceContext'

/**
 * 气泡内部配色按深色底还是浅色底：采用当前生效气泡文字色的明暗判定。
 *
 * 文字色来自样式 typography，未声明时取默认值（对方 $text-primary，自己 $bubble-ink）；
 * 颜色无法解析时回退为：自己气泡按深色底，对方气泡跟随页面主题。
 * 表格的 CSS 变量与正文彩色文字都要用它，避免同一气泡里两套深浅判定。
 */
export function useBubbleDark(isMine: boolean): boolean {
  const { theme } = useTheme()
  const ink = useBubbleInk()
  const declared = ink ? (isMine ? ink.self : ink.face) : null
  if (declared !== null) return declared
  return isMine || theme === 'dark'
}
