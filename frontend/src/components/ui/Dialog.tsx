import { ReactNode, useEffect, useRef } from 'react'
import { createPortal } from 'react-dom'
import { createDialogStack } from '../../utils/dialogStack'

/**
 * 无壳弹窗底座（只有遮罩 + 行为，不带卡片样式）
 *
 * 单一来源：全站所有「固定遮罩 + 自定义卡片」的弹窗都用它，
 * 统一拿到：ESC 关闭 · 打开时锁背景滚动 · 点遮罩关闭 · 层级令牌。
 * 需要标准卡片（标题栏 + 内容 + 底部操作区）时用 Modal（= Dialog + 卡片）。
 *
 * 滚动锁、body.dataset.modalOpen 与 ESC 栈由模块级 dialogStack 管理。
 * 引用计数大于 0 时锁定 body 滚动，归零时恢复进入前的 overflow。
 * ESC 只由栈顶弹窗响应，点遮罩只关闭当前弹窗。
 */
const dialogStack = createDialogStack({
  getBody: () => (typeof document !== 'undefined' ? document.body : null),
})

let escapeListenerInstalled = false
/** 单点监听：一次 keydown 只调用一次 dialogStack.handleEscape */
function ensureEscapeListener() {
  if (escapeListenerInstalled || typeof window === 'undefined') return
  escapeListenerInstalled = true
  window.addEventListener('keydown', (e) => { dialogStack.handleEscape(e) })
}

type Layer = 'overlay' | 'drawer' | 'modal' | 'toast' | 'max'

const LAYER_CLASS: Record<Layer, string> = {
  overlay: 'z-overlay',
  drawer: 'z-drawer',
  modal: 'z-modal',
  toast: 'z-toast',
  max: 'z-max',
}

interface DialogProps {
  /** 关闭动作（ESC 与点遮罩用）。不传则 ESC 与点遮罩都不关闭 */
  onClose?: () => void
  /** 点击遮罩是否关闭，默认 true */
  closeOnOverlay?: boolean
  layer?: Layer
  /** 遮罩外观，默认 bg-black/60 */
  backdrop?: string
  /** 定位与布局类（flex items-center justify-center p-4 …） */
  className?: string
  /** 标题元素 id，透传到 role="dialog" 的 aria-labelledby */
  ariaLabelledBy?: string
  children: ReactNode
}

export default function Dialog({
  onClose,
  closeOnOverlay = true,
  layer = 'modal',
  backdrop = 'bg-black/60',
  className = 'flex items-center justify-center p-4',
  ariaLabelledBy,
  children,
}: DialogProps) {
  const onCloseRef = useRef(onClose)
  onCloseRef.current = onClose

  // 打开期间锁背景滚动并注册到弹窗栈，与是否能关闭无关（强制审批弹窗也要锁）。
  // 关闭回调经 ref 取最新值。未传 onClose 时该回调为空操作，ESC 不穿透到下层。
  useEffect(() => {
    ensureEscapeListener()
    return dialogStack.open(() => { onCloseRef.current?.() })
  }, [])

  // 必须挂到 body：弹窗写在自己页面里时，任何祖先只要建了层叠上下文
  //（overflow/transform/filter，或页面内部的 z-index），它的 z-modal 就只在那块里有效，
  // 页面自己的浮层（比如内容列的宽度拖条）反而会盖在弹窗上（2026-11-22 设置页实测）。
  // portal 之后弹窗永远在 body 下比较层级，z-modal 的含义才是真的。
  return createPortal(
    <div
      className={`fixed inset-0 ${LAYER_CLASS[layer]} ${backdrop} ${className}`}
      role="dialog"
      aria-modal="true"
      aria-labelledby={ariaLabelledBy}
      onClick={closeOnOverlay && onClose ? (e) => { if (e.target === e.currentTarget) onClose() } : undefined}
    >
      {children}
    </div>,
    document.body,
  )
}
