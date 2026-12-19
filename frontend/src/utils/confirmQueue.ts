/**
 * 全局确认队列（纯逻辑，ConfirmDialogHost 与 scripts/check-dialog.mjs 共用）
 *
 * 一次只展示一个确认。同键请求复用同一个 Promise。宿主卸载时由 dispose()
 * 将当前与排队中的请求全部 resolve(false) 并清空。
 */
export interface ConfirmQueueOptions {
  /** 去重键：展示中/排队中的同键请求只保留一个 */
  key?: string
  title?: string
  message: unknown
}

export interface ConfirmEntry<O> {
  key: string
  options: O
  resolve: (v: boolean) => void
  promise: Promise<boolean>
}

export interface ConfirmQueue<O extends ConfirmQueueOptions> {
  /** 发起确认请求；同去重键复用已有 Promise */
  request(options: O): Promise<boolean>
  /** 结束当前确认并推进队列 */
  resolveCurrent(value: boolean): void
  /** 当前展示中的确认 */
  getCurrent(): ConfirmEntry<O> | null
  /** 订阅队列变化，返回取消订阅函数 */
  subscribe(listener: () => void): () => void
  /** 宿主卸载：将当前与排队中的请求全部 resolve(false) 后清空队列 */
  dispose(): void
}

export function createConfirmQueue<O extends ConfirmQueueOptions>(): ConfirmQueue<O> {
  const queue: ConfirmEntry<O>[] = []
  let current: ConfirmEntry<O> | null = null
  const listeners = new Set<() => void>()
  let autoSeq = 0

  const notify = () => {
    listeners.forEach((fn) => fn())
  }

  const next = () => {
    current = queue.shift() ?? null
    notify()
  }

  /**
   * 去重键只在同一类请求内比较：
   * - 显式 key 原样使用；
   * - 字符串 message 按 title + message 去重；
   * - 非字符串 message（ReactNode 等）无法按内容比较，只用 title 比较会合并不同的确认，
   *   因此每个请求分配唯一自增键。
   */
  const keyOf = (options: O): string => {
    if (options.key !== undefined) return 'key:' + options.key
    if (typeof options.message === 'string') {
      return 'text:' + (options.title ?? '') + '|' + options.message
    }
    autoSeq += 1
    return 'auto:' + autoSeq
  }

  return {
    request(options) {
      const key = keyOf(options)
      const dup = current?.key === key ? current : queue.find((p) => p.key === key)
      if (dup) return dup.promise
      let resolve!: (v: boolean) => void
      const promise = new Promise<boolean>((r) => { resolve = r })
      const entry: ConfirmEntry<O> = { key, options, resolve, promise }
      queue.push(entry)
      if (!current) next()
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
      for (const entry of pending) entry.resolve(false)
      notify()
    },
  }
}
