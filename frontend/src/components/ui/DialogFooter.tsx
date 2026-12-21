import type { ReactNode } from 'react'

interface DialogFooterProps {
  /** 主操作整宽（手机端表单弹窗）；不传则右对齐 */
  block?: boolean
  /**
   * 不铺底色：让按钮直接浮在下方的内容/光影上（头像预览这种整幅画面用）。
   * 用内联 style 覆盖，而不是让调用方写 bg-transparent——
   * .modal-footer 的底色是未分层的普通规则，utilities 层压不过它（未分层 > 分层）。
   */
  bare?: boolean
  className?: string
  children: ReactNode
}

/**
 * 弹窗底部操作条：内边距、刘海屏安全区、底部圆角、对齐方式只在这里定义。
 *
 * 所有弹窗共用这一份：Modal 的 footer 槽、Dialog 的卡片底栏、多按钮操作区。
 * 底栏放在卡片内部并与底部圆角贴合，按钮始终在弹窗范围内。
 * 背景走 .modal-footer（与弹窗同一底色，故意不挂 bg-elevated——那条浅色内描边规则
 * 不该套在整条面上）。手机端只留安全区，不留底部导航的高度：弹窗盖在导航之上；
 * 手机全屏时圆角取消。
 */
export default function DialogFooter({ block = false, bare = false, className = '', children }: DialogFooterProps) {
  return (
    <div
      className={`shrink-0 px-5 pt-3 pb-[calc(env(safe-area-inset-bottom)+1rem)] md:pb-3 flex gap-2 ${
        block ? 'flex-col [&>*]:w-full' : 'items-center justify-end'
      } ${bare ? '' : 'modal-footer rounded-b-dialog max-md:rounded-none'} ${className}`}
      style={bare ? { background: 'transparent' } : undefined}
    >
      {children}
    </div>
  )
}
