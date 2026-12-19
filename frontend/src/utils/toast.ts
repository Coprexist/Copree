/**
 * 全局轻提示队列（纯逻辑，ToastHost 与 scripts/check-notify.mjs 共用）
 *
 * 队列一次最多保留 maxItems 条提示。同文案同 tone 的重复提示复用已有条目并重置过期计时。
 * 新提示超过上限时移除最早的一条。宿主卸载时由 dispose() 清空条目与计时器。
 */
export type ToastTone = 'info' | 'success' | 'error'

export interface ToastItem {
  id: number
  text: string
  tone: ToastTone
}

export interface ToastStoreOptions {
  /** 同时展示的提示上限，默认 4 */
  maxItems?: number
  /** 每条提示的自动消失时间（毫秒），默认 3200 */
  durationMs?: number
  /** 计时器注入点：浏览器用 setTimeout，断言脚本用假计时器 */
  schedule?: (callback: () => void, ms: number) => unknown
  /** 取消注入的计时器：浏览器用 clearTimeout */
  cancel?: (handle: unknown) => void
}

export interface ToastStore {
  /** 新增提示。同文案同 tone 已在展示时复用已有条目并重置计时器，返回条目 id；空文案返回 null */
  notify(text: string, tone?: ToastTone): number | null
  /** 按 id 关闭提示 */
  dismiss(id: number): void
  /** 当前展示的提示快照 */
  getItems(): ToastItem[]
  /** 订阅变化，返回取消订阅函数 */
  subscribe(listener: () => void): () => void
  /** 宿主卸载：清空全部条目与计时器 */
  dispose(): void
}

export function createToastStore(options: ToastStoreOptions = {}): ToastStore {
  const maxItems = Math.max(1, options.maxItems ?? 4)
  const durationMs = Math.max(0, options.durationMs ?? 3200)
  const schedule = options.schedule ?? ((callback: () => void, ms: number) => setTimeout(callback, ms))
  const cancel = options.cancel ?? ((handle: unknown) => clearTimeout(handle as ReturnType<typeof setTimeout>))

  let items: ToastItem[] = []
  const listeners = new Set<() => void>()
  const timers = new Map<number, unknown>()
  let seq = 0

  const emit = () => {
    listeners.forEach((fn) => fn())
  }

  const clearTimer = (id: number) => {
    if (!timers.has(id)) return
    cancel(timers.get(id))
    timers.delete(id)
  }

  const remove = (id: number) => {
    clearTimer(id)
    const next = items.filter((item) => item.id !== id)
    if (next.length === items.length) return false
    items = next
    return true
  }

  const armTimer = (id: number) => {
    clearTimer(id)
    const handle = schedule(() => {
      timers.delete(id)
      if (remove(id)) emit()
    }, durationMs)
    timers.set(id, handle)
  }

  return {
    notify(text, tone = 'info') {
      if (typeof text !== 'string' || text.length === 0) return null
      const existing = items.find((item) => item.text === text && item.tone === tone)
      if (existing) {
        armTimer(existing.id)
        return existing.id
      }
      seq += 1
      const item: ToastItem = { id: seq, text, tone }
      items = [...items, item]
      if (items.length > maxItems) {
        const overflow = items.slice(0, items.length - maxItems)
        for (const old of overflow) clearTimer(old.id)
        items = items.slice(items.length - maxItems)
      }
      armTimer(item.id)
      emit()
      return item.id
    },

    dismiss(id) {
      if (remove(id)) emit()
    },

    getItems() {
      return [...items]
    },

    subscribe(listener) {
      listeners.add(listener)
      return () => { listeners.delete(listener) }
    },

    dispose() {
      for (const id of [...timers.keys()]) clearTimer(id)
      const hadItems = items.length > 0
      items = []
      if (hadItems) emit()
    },
  }
}

/** 全局唯一提示队列：Layout 的 ToastHost 订阅它 */
export const toastStore = createToastStore()

/** 展示普通提示 */
export function notify(text: string, tone: ToastTone = 'info'): number | null {
  return toastStore.notify(text, tone)
}

/** 展示成功提示 */
export function notifyOk(text: string): number | null {
  return toastStore.notify(text, 'success')
}

/** 展示失败提示 */
export function notifyFail(text: string): number | null {
  return toastStore.notify(text, 'error')
}
