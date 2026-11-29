import type { ReactNode } from 'react'

interface DialogFooterProps {
  /** 主操作整宽（手机端表单弹窗）；不传则右对齐 */
  block?: boolean
  className?: string
  children: ReactNode
}

/**
 * 弹窗底部操作条：内边距、刘海屏安全区、对齐方式只在这里定义。
 *
 * 背景走 .modal-footer（与弹窗同一底色，故意不挂 bg-elevated——那条浅色内描边规则
 * 不该套在整条面上）。手机端只留安全区，不留底部导航的高度：弹窗盖在导航之上。
 */
export default function DialogFooter({ block = false, className = '', children }: DialogFooterProps) {
  return (
    <div
      className={`modal-footer shrink-0 px-5 pt-3 pb-[calc(env(safe-area-inset-bottom)+1rem)] md:pb-3 flex gap-2 ${
        block ? 'flex-col [&>*]:w-full' : 'items-center justify-end'
      } ${className}`}
    >
      {children}
    </div>
  )
}
