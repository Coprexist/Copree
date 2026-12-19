/**
 * 插件图标：manifest 的 icon 字段是图标名称，前端按映射表渲染为图标组件。
 *
 * 未登记的名称（包括历史插件中的字符图标）回退为 Puzzle，界面不直接显示字符。
 */
import {
  Activity, Contrast, Download, Feather, Flower2, Layers, Leaf, MessageSquare,
  MessageSquareReply, Minus, Paintbrush, Palette, Play, Puzzle, ScrollText,
  SlidersHorizontal, Smile, Sparkles, Stamp, Terminal, Wand2, Waves, Zap,
  type LucideIcon,
} from 'lucide-react'

export const PLUGIN_ICON_COMPONENTS: Record<string, LucideIcon> = {
  Activity, Contrast, Download, Feather, Flower2, Layers, Leaf, MessageSquare,
  MessageSquareReply, Minus, Paintbrush, Palette, Play, Puzzle, ScrollText,
  SlidersHorizontal, Smile, Sparkles, Stamp, Terminal, Wand2, Waves, Zap,
}

export const PLUGIN_ICON_NAMES = Object.keys(PLUGIN_ICON_COMPONENTS).sort()

export function isPluginIconName(name: string | null | undefined): boolean {
  return !!name && Object.prototype.hasOwnProperty.call(PLUGIN_ICON_COMPONENTS, name)
}

export default function PluginIcon({ name, size = 14, className }: {
  name?: string | null
  size?: number
  className?: string
}) {
  const Icon = (isPluginIconName(name) ? PLUGIN_ICON_COMPONENTS[name as string] : Puzzle)
  return <Icon size={size} className={className} aria-hidden="true" />
}
