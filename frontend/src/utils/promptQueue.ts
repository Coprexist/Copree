/**
 * 全局输入弹窗队列（纯逻辑，PromptHost 与 scripts/check-notify.mjs 共用）
 *
 * 一次只展示一个输入弹窗。展示中或排队中的显式同 key 请求复用同一个 Promise，
 * 已有条目不会被新请求覆盖。未给 key 的请求各自分配唯一键。
 * 宿主卸载时由 dispose() 将当前与排队中的请求全部 resolve(null)。
 */
export interface PromptOptions {
  title: string
  message?: string
  defaultValue?: string
  placeholder?: string
  confirmLabel?: string
  cancelLabel?: string
  /** 去重键：展示中或排队中的同 key 请求合并为一个 */
  key?: string
}

export interface PromptEntry {
  id: number
  key: string
  options: PromptOptions
  resolve: (value: string | null) => void
  promise: Promise<string | null>
}

export interface PromptQueue {
  /** 发起输入请求；显式同 key 复用已有 Promise */
  request(options: PromptOptions): Promise<string | null>
  /** 结束当前输入并推进队列；value 为 null 表示取消 */
  resolveCurrent(value: string | null): void
  /** 当前展示中的输入请求 */
  getCurrent(): PromptEntry | null
  /** 订阅队列变化，返回取消订阅函数 */
  subscribe(listener: () => void): () => void
  /** 宿主卸载：将当前与排队中的请求全部 resolve(null) 后清空队列 */
  dispose(): void
}

export function createPromptQueue(): PromptQueue {
  const queue: PromptEntry[] = []
  let current: PromptEntry | null = null
  const listeners = new Set<() => void>()
  let seq = 0

  const notify = () => {
    listeners.forEach((fn) => fn())
  }

  const next = () => {
    current = queue.shift() ?? null
    notify()
  }

  return {
    request(options) {
      seq += 1
      const id = seq
      const key = options.key !== undefined ? 'key:' + options.key : 'auto:' + id
      const dup = current?.key === key ? current : queue.find((entry) => entry.key === key)
      if (dup) return dup.promise
      let resolve!: (value: string | null) => void
      const promise = new Promise<string | null>((r) => { resolve = r })
      const entry: PromptEntry = { id, key, options, resolve, promise }
      if (current) queue.push(entry)
      else {
        current = entry
        notify()
      }
      return promise
    },

    resolveCurrent(value) {
      const done = current
      current = null
      done?.resolve(value)
      next()
    },

    getCurrent() {
      return current
    },

    subscribe(listener) {
      listeners.add(listener)
      return () => { listeners.delete(listener) }
    },

    dispose() {
      const pending = current ? [current, ...queue] : [...queue]
      current = null
      queue.length = 0
      for (const entry of pending) entry.resolve(null)
      if (pending.length > 0) notify()
    },
  }
}

/** 全局唯一输入弹窗队列：Layout 的 PromptHost 订阅它 */
export const promptQueue = createPromptQueue()

/** 在任意处调用：返回 Promise，用户提交后 resolve(字符串)，取消或宿主卸载后 resolve(null) */
export function promptAsync(options: PromptOptions): Promise<string | null> {
  return promptQueue.request(options)
}
