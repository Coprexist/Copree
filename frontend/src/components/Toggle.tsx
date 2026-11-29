import React from 'react'

interface ToggleProps {
  /** 当前是否开启 */
  checked: boolean
  /** 切换回调 */
  onChange: (checked: boolean) => void
  /** 禁用状态 */
  disabled?: boolean
  /** 标签文本（可选，显示在开关左侧） */
  label?: string
  /** 尺寸：md=设置页等常规位置（48×24）；sm=挤满小控件的工具条（32×16） */
  size?: 'md' | 'sm'
  /** 无文字标签时的可访问名称（列表行里的开关靠它说明"开的是什么"） */
  ariaLabel?: string
}

/**
 * 统一开关/Toggle 组件
 *
 * 形态对齐 iOS UISwitch / Material 3 的做法：**两态都是实心轨道 + 白色滑块，轨道不描边**。
 *
 * 之前的关闭态是 `bg-canvas` + `border-2 border-border`：近白底、灰描边、白滑块三层叠在
 * 一起，滑块直接融进背景里，只剩一个灰圈——这就是"关闭态难看"的根因。描边还让轨道的
 * 可用宽度凭空缩掉 4px，位移得跟着手算。
 *
 * 现在的规格：
 * - 轨道 md 48×24 / sm 32×16，两态都填充：开 `mint-400`，关 `border/60`（深色 white/15）
 * - 滑块 md 20 / sm 12，内距恒为 2px——上下各留 2，滑到两端也各留 2
 * - 滑块用两层柔和阴影浮起（不是硬投影），位移 200ms + iOS 那条缓动曲线
 * - 位移按 px 算，不由百分比推：轨道宽度变了自己会跟着对
 *
 * 加 size 而不是让调用方各写一个开关：轨道/滑块/位移必须成套改，
 * 复制出去迟早出现"有个地方的开关看起来不一样"。
 */
const Toggle: React.FC<ToggleProps> = ({ checked, onChange, disabled = false, label, size = 'md', ariaLabel }) => {
  const small = size === 'sm'
  const width = small ? 32 : 48
  const thumb = small ? 12 : 20
  const inset = 2
  const radius = (small ? 16 : 24) / 2

  const track = (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={ariaLabel || label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      style={{ borderRadius: radius }}
      className={`relative shrink-0 transition-colors duration-200 ${small ? 'w-8 h-4' : 'w-12 h-6'} ${
        disabled ? 'opacity-40 cursor-not-allowed' : ''
      } ${checked ? 'bg-mint-400' : 'bg-border/60 dark:bg-white/15'}`}
    >
      <span
        style={{
          width: thumb,
          height: thumb,
          transform: `translate(${checked ? width - thumb - inset : inset}px, -50%)`,
        }}
        className="pointer-events-none absolute left-0 top-1/2 rounded-full bg-white shadow-[0_1px_2px_rgb(0_0_0_/_0.2),0_2px_6px_rgb(0_0_0_/_0.12)] transition-transform duration-200 ease-[cubic-bezier(0.32,0.72,0,1)]"
      />
    </button>
  )

  if (label) {
    return (
      <div className="flex items-center gap-3">
        <span className="text-sm font-medium text-textPrimary">{label}</span>
        {track}
      </div>
    )
  }

  return track
}

export default Toggle
