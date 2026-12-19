/**
 * 会话已读游标上报。
 *
 * 每个会话只有一个已读游标（群成员行的 last_read_message_id 或私信会话行的用户已读位）。
 * 本 hook 合并上报请求，只发送更大的消息 id，并保证同一时刻只有一个请求在途；
 * 失败的目标被丢弃，下一次触发会重新上报。切换会话或卸载时立即发出待发目标。
 */
import { useCallback, useEffect, useRef } from 'react'
import { api } from '../api/client'
import { conversationKey } from './useReadingConversation'

interface ReadTarget {
  key: string
  type: 'group' | 'dm'
  id: number | string
  lastReadId: number
}

const READ_SYNC_DEBOUNCE_MS = 800

export interface ReadCursorHandle {
  /** 记录已读目标。立即发送或按合并窗口延迟发送；同一会话只保留最大的目标。 */
  markRead: (lastReadId: number, immediate?: boolean) => void
  /** 立即发送待发目标，用于离开会话或卸载前的收尾。 */
  flush: () => void
}

export function useReadCursor(
  conversationType: 'group' | 'dm',
  conversationId: number | string,
): ReadCursorHandle {
  const key = conversationKey(conversationType, conversationId)
  const latestRef = useRef({ key, type: conversationType, id: conversationId })
  latestRef.current = { key, type: conversationType, id: conversationId }

  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const pendingRef = useRef<ReadTarget | null>(null)
  const queueRef = useRef<ReadTarget[]>([])
  const inFlightRef = useRef(false)
  const syncedRef = useRef(new Map<string, number>())

  const drain = useCallback(async () => {
    if (inFlightRef.current) return
    inFlightRef.current = true
    try {
      while (queueRef.current.length > 0) {
        const target = queueRef.current.shift()!
        const synced = syncedRef.current.get(target.key) ?? 0
        if (target.lastReadId <= synced) continue
        try {
          const url = target.type === 'group'
            ? `/groups/${target.id}/read`
            : `/dm/${target.id}/read`
          await api.post(url, { last_read_message_id: target.lastReadId })
          const confirmed = syncedRef.current.get(target.key) ?? 0
          syncedRef.current.set(target.key, Math.max(confirmed, target.lastReadId))
        } catch {
          // 上报失败不重试：下一次已读触发会重新入队，期间未读仍以服务端为准
        }
      }
    } finally {
      inFlightRef.current = false
    }
  }, [])

  const enqueue = useCallback((target: ReadTarget) => {
    if (target.lastReadId <= (syncedRef.current.get(target.key) ?? 0)) return
    const last = queueRef.current[queueRef.current.length - 1]
    if (last && last.key === target.key) {
      last.lastReadId = Math.max(last.lastReadId, target.lastReadId)
    } else {
      queueRef.current.push(target)
    }
    void drain()
  }, [drain])

  const flush = useCallback(() => {
    if (timerRef.current != null) {
      clearTimeout(timerRef.current)
      timerRef.current = null
    }
    const pending = pendingRef.current
    pendingRef.current = null
    if (pending) enqueue(pending)
  }, [enqueue])

  const markRead = useCallback((lastReadId: number, immediate = false) => {
    if (!Number.isFinite(lastReadId) || lastReadId <= 0) return
    const current = latestRef.current
    const pending = pendingRef.current
    if (pending && pending.key === current.key) {
      pending.lastReadId = Math.max(pending.lastReadId, lastReadId)
    } else {
      if (pending) enqueue(pending)
      pendingRef.current = { key: current.key, type: current.type, id: current.id, lastReadId }
    }
    if (immediate) {
      flush()
      return
    }
    if (timerRef.current == null) {
      timerRef.current = setTimeout(() => {
        timerRef.current = null
        const target = pendingRef.current
        pendingRef.current = null
        if (target) enqueue(target)
      }, READ_SYNC_DEBOUNCE_MS)
    }
  }, [enqueue, flush])

  // 切换会话或卸载时把上一会话的待发目标立即发出
  useEffect(() => () => flush(), [key, flush])

  return { markRead, flush }
}
