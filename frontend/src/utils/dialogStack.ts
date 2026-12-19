/**
 * 弹窗栈与背景滚动锁（纯逻辑，Dialog 与 scripts/check-dialog.mjs 共用）
 *
 * 单一来源：滚动锁、body.dataset.modalOpen 标记与 ESC 栈顶判定都在这里，
 * Dialog 只负责注册自己并在卸载时调用释放函数。
 *
 * 滚动锁按引用计数工作：第一次打开时记录进入前的 overflow 并锁定，最后一个弹窗关闭时恢复。
 * 打开与关闭顺序任意时，滚动锁的状态只取决于引用计数。
 */
export interface DialogBodyLike {
  style: { overflow: string }
  dataset: Record<string, string | undefined>
}

export interface DialogStackOptions {
  /** 取 body 的注入点：浏览器传 document.body，断言脚本传假 body */
  getBody: () => DialogBodyLike | null
}

export interface DialogEscapeEvent {
  key: string
  isComposing?: boolean
}

export interface DialogStack {
  /**
   * 打开一层弹窗：引用计数加一并入栈，返回幂等释放函数。
   * onClose 缺省时该层仍占栈顶，ESC 由该层消费。
   */
  open(onClose?: () => void): () => void
  /**
   * 处理一次 keydown：只取栈顶元素调用 onClose。
   * 同一个事件对象只消费一次，同一次 keydown 被多个监听器收到时只关闭一层。
   * 输入法合成中的 ESC 不处理。
   */
  handleEscape(event: DialogEscapeEvent): boolean
  /** 当前打开层数 */
  count(): number
  /** 当前栈顶弹窗 id；空栈返回 null */
  topId(): number | null
}

export function createDialogStack(options: DialogStackOptions): DialogStack {
  const { getBody } = options
  const stack: { id: number; onClose?: () => void }[] = []
  const handledEvents = new WeakSet<object>()
  let openCount = 0
  let savedOverflow: string | null = null
  let nextId = 1

  return {
    open(onClose) {
      const id = nextId
      nextId += 1
      stack.push({ id, onClose })
      openCount += 1
      const body = getBody()
      if (body) {
        if (openCount === 1) {
          savedOverflow = body.style.overflow
          body.style.overflow = 'hidden'
        }
        body.dataset.modalOpen = '1'
      }
      let released = false
      return () => {
        if (released) return
        released = true
        const index = stack.findIndex((entry) => entry.id === id)
        if (index >= 0) stack.splice(index, 1)
        openCount = Math.max(0, openCount - 1)
        if (openCount > 0) return
        const current = getBody()
        if (!current) return
        current.style.overflow = savedOverflow ?? ''
        savedOverflow = null
        delete current.dataset.modalOpen
      }
    },

    handleEscape(event) {
      if (event.key !== 'Escape' || event.isComposing) return false
      if (handledEvents.has(event)) return false
      const top = stack[stack.length - 1]
      if (!top) return false
      handledEvents.add(event)
      top.onClose?.()
      return true
    },

    count() {
      return openCount
    },

    topId() {
      return stack.length > 0 ? stack[stack.length - 1].id : null
    },
  }
}
