import { useState, type ReactNode } from 'react'
import { ChevronDown } from 'lucide-react'

/**
 * 折叠块 —— 全站唯一的「点开看详情」形态。
 *
 * 形态取自 API 配置页的厂商卡（2026-11 定为默认样式）：
 *   箭头在左、展开时 chevron 转 180°；整行标题可点；右侧操作按钮独立于点击区。
 *
 * 之所以要一个组件而不是让各处自己拼：同样的交互现在至少有四副长相——
 * 原生 <details> 的三角、手写 ▶ 字符、ChevronUp/ChevronDown 两套切换、
 * 以及每处各写一遍的间距。同一个动作在不同页面长得不一样，用户每换一页都要重新认。
 *
 * 容器默认 .card；浅底下沉（弹窗里的表单分区）把 className 换成 bg-canvas/50 + 边框即可。
 */
export default function Disclosure({
  open: controlledOpen,
  defaultOpen = false,
  onToggle,
  title,
  desc,
  meta,
  actions,
  children,
  className = 'card',
  titleClassName = 'text-sm font-medium text-textPrimary',
  divided = false,
}: {
  /** 受控开合；不传则由组件自己管（class 组件、一次性折叠块用） */
  open?: boolean
  defaultOpen?: boolean
  onToggle?: () => void
  /** 标题行（名称、分区名） */
  title: ReactNode
  /** 标题下一行的补充说明 */
  desc?: ReactNode
  /** 标题同行的灰字（数量、状态这类） */
  meta?: ReactNode
  /** 右侧操作区：不参与「点标题展开」的点击区 */
  actions?: ReactNode
  children?: ReactNode
  className?: string
  titleClassName?: string
  /** 内容区是否带顶部分隔线 */
  divided?: boolean
}) {
  // 受控 / 非受控两种用法：传了 open 就完全听外部的，没传就自己记住开合
  const [innerOpen, setInnerOpen] = useState(defaultOpen)
  const isControlled = controlledOpen !== undefined
  const open = isControlled ? controlledOpen : innerOpen
  const toggle = () => {
    if (!isControlled) setInnerOpen((v) => !v)
    onToggle?.()
  }

  return (
    <div className={'overflow-hidden ' + className}>
      <div className="flex items-center gap-2 pr-3">
        <button
          type="button"
          onClick={toggle}
          aria-expanded={open}
          className="flex-1 min-w-0 flex items-center gap-3 text-left py-2.5 pl-3 transition-colors"
        >
          <ChevronDown
            size={14}
            className={'shrink-0 text-textMuted transition-transform ' + (open ? 'rotate-180' : '')}
          />
          <span className="min-w-0 flex-1">
            <span className={'block truncate ' + titleClassName}>{title}</span>
            {desc && <span className="block text-3xs text-textMuted mt-0.5 truncate">{desc}</span>}
          </span>
          {meta && <span className="text-3xs text-textMuted truncate shrink-0">{meta}</span>}
        </button>
        {actions && <div className="shrink-0 flex items-center gap-1">{actions}</div>}
      </div>
      {open && (
        <div className={divided ? 'px-4 pb-4 pt-3 border-t border-border/50' : 'px-4 pb-4'}>
          {children}
        </div>
      )}
    </div>
  )
}
