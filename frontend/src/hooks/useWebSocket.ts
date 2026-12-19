import { useEffect, useRef, useState, useCallback } from 'react'
import { emit, on } from '../utils/events'
import { getWsUrl } from '../utils/platform'
import { getAccessToken } from '../api/client'
import { safeParse } from '../utils/result'
import { useT } from '../i18n/I18nContext'
import { BASE_TITLE, startTitleFlash, stopTitleFlash } from '../utils/docTitle'

export interface WebSocketMessage {
  type: string
  data?: any
  code?: string
  message?: string
  tool_call_id?: string
  conversation_type?: string
}

interface WsError {
  code: string
  message: string
  tool_call_id?: string
  timestamp: number
}

/** 重连参数 */
const RECONNECT_BASE_MS = 1000      // 首次重连等待上限 1s
const RECONNECT_MAX_MS = 30_000     // 单次等待上限 30s
const RECONNECT_MULTIPLIER = 2      // 每次翻倍
const RECONNECT_MAX_ATTEMPTS = 8    // 连续 8 次失败就停，把决定权交回界面
/** 心跳超时：超过这么久没收到任何帧就判定连接已死。
 *  浏览器不会为半开连接触发 onclose（TCP 断了但没收到 FIN），只靠 onclose 会永远以为连着。 */
const HEARTBEAT_TIMEOUT_MS = 90_000
const HEARTBEAT_CHECK_MS = 30_000

/** 计算重连延迟：全抖动 random(0, min(cap, base × 2^n))。
 *  抖动必须在封顶之前取，否则上限会被抖出去；这也是 AWS《Exponential Backoff and Jitter》
 *  里实测调用次数最少的一档。 */
function calcReconnectDelay(retryCount: number): number {
  const cap = Math.min(
    RECONNECT_BASE_MS * Math.pow(RECONNECT_MULTIPLIER, retryCount),
    RECONNECT_MAX_MS,
  )
  return Math.round(Math.random() * cap)
}

export function useWebSocket(
  conversationType: 'group' | 'dm',
  conversationId: number | string | null,
  opts?: { onMessage?: (msg: WebSocketMessage) => void },
) {
  const [connected, setConnected] = useState(false)
  const [reconnecting, setReconnecting] = useState(false)
  /** 自动重连已放弃：界面上换成可点击重试，而不是继续显示「正在重连」 */
  const [gaveUp, setGaveUp] = useState(false)
  const [errors, setErrors] = useState<WsError[]>([])
  const t = useT()
  const wsRef = useRef<WebSocket | null>(null)
  // 错误 toast 的自动消失定时器：卸载时统一清掉，别把 setState 落在已卸载的组件上
  const errorTimersRef = useRef<Set<ReturnType<typeof setTimeout>>>(new Set())

  // 消息回调 ref — 由消费者设置，WebSocket onmessage 时调用
  // 用 ref 而非直接依赖，避免 connect useCallback 随回调变化而重建
  const onMessageRef = useRef<((msg: WebSocketMessage) => void) | undefined>(opts?.onMessage)
  onMessageRef.current = opts?.onMessage

  // 重连控制 ref
  const retryCountRef = useRef(0)
  const retryTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  /** 最近一次收到任何帧的时刻，心跳超时判定用它 */
  const lastFrameAtRef = useRef(Date.now())
  const mountedRef = useRef(true)
  const flashLockRef = useRef(false)
  // connect 的 ref 间接引用：scheduleReconnect 与 connect 互相调用，用 ref 打破 useCallback 依赖环
  const connectRef = useRef<() => void>(() => {})

  // ── 调度重连（不直接依赖 connect，走 connectRef，避免循环依赖 + TDZ）──
  const scheduleReconnect = useCallback(() => {
    if (!mountedRef.current) return

    // 取消已有重连定时器
    if (retryTimerRef.current !== null) {
      clearTimeout(retryTimerRef.current)
      retryTimerRef.current = null
    }

    // 连续失败到上限：停止自动重连。界面据此换成「点击重试」，
    // 否则用户看到的是一个永远转不完的「正在重连」，既不知道发生了也不知道能做什么。
    if (retryCountRef.current >= RECONNECT_MAX_ATTEMPTS) {
      setReconnecting(false)
      setGaveUp(true)
      return
    }

    setGaveUp(false)
    setReconnecting(true)
    retryCountRef.current += 1

    // retryCount 上面刚自增过：减 1 才对应「第 1 次重连等 1s」，否则首次就是 2s
    const delay = calcReconnectDelay(retryCountRef.current - 1)
    console.log(
      `🔌 WebSocket 将在 ${(delay / 1000).toFixed(1)}s 后重连（第 ${retryCountRef.current} 次）`,
    )

    retryTimerRef.current = setTimeout(() => {
      if (!mountedRef.current) return
      connectRef.current()
      // 如果 connect 同步失败（如 token 丢失），清除重连状态
      if (!wsRef.current) setReconnecting(false)
    }, delay)
  }, [])

  /** 建立 WebSocket 连接，返回清理函数 */
  const connect = useCallback(() => {
    const token = getAccessToken()
    if (!token) {
      // 没有凭据时重连注定失败。必须把状态收干净：reconnecting 是在
      // scheduleReconnect 里置 true 的，这里若静默返回，横条会一直挂着（曾经的实际故障）。
      setConnected(false)
      setReconnecting(false)
      setGaveUp(false)
      return () => {}
    }

    // URL 构造收口 getWsUrl（内部 encodeURIComponent token——JWT 特殊字符 + Safari 严格解析 = 首登灰按钮根因）
    const url = getWsUrl(token)

    let ws: WebSocket
    try {
      ws = new WebSocket(url)
    } catch (e) {
      // URL 非法等同步异常：不崩溃，统一走重连调度（否则 wsRef 为 null 永不重试，按钮一直灰）
      console.error('⚠️ WebSocket 创建失败，稍后重试:', e)
      setConnected(false)
      scheduleReconnect()
      return () => {}
    }
    wsRef.current = ws

    ws.onopen = () => {
      if (!mountedRef.current) {
        // 组件已卸载，不在此处 close（交由 useEffect cleanup 处理），避免浏览器报 "closed before established"
        return
      }
      setConnected(true)
      setReconnecting(false)
      setGaveUp(false)
      retryCountRef.current = 0
      lastFrameAtRef.current = Date.now()
      // 断线期间的列表变化（新群、别人发的消息）靠这次重拉补齐；
      // 同一时刻的重复调用由 useChatLists 的 inflight 合并成一次往返
      emit('group:list-changed')

      // 订阅当前对话
      if (conversationType === 'group') {
        ws.send(JSON.stringify({ type: 'subscribe', group_id: conversationId }))
      } else if (conversationId) {
        ws.send(JSON.stringify({ type: 'subscribe', session_id: conversationId }))
      }
    }

    ws.onmessage = (event) => {
      lastFrameAtRef.current = Date.now()
      const result = safeParse<WebSocketMessage>(event.data)
      if (!result.ok) {
        console.warn('WebSocket 收到无效 JSON:', (event.data as string).slice(0, 100))
        return
      }
      const msg = result.value

      // 错误事件：自动消失的 toast
      if (msg.type === 'error') {
        const wsError: WsError = {
          code: msg.code || 'UNKNOWN',
          message: msg.message || 'Unknown error',
          tool_call_id: msg.tool_call_id,
          timestamp: Date.now(),
        }
        setErrors((prev) => [...prev.slice(-9), wsError])
        const timer = setTimeout(() => {
          errorTimersRef.current.delete(timer)
          setErrors((prev) => prev.filter((e) => e.timestamp !== wsError.timestamp))
        }, 5000)
        errorTimersRef.current.add(timer)
      }

      // v0.1.8: 余额弹窗 → 全局自定义事件（BalancePromptModal 监听）
      if (msg.type === 'balance_prompt' && msg.data) {
        emit('balance:prompt', msg.data)
      }

      // 插件变更广播（管理员开关/重扫）→ 全局事件（AuthContext 监听，主题即时回退）
      if (msg.type === 'plugins_changed') {
        emit('plugins:changed')
      }

      // 心跳 ping → 立即回复 pong
      if (msg.type === 'ping') {
        ws.send(JSON.stringify({ type: 'pong' }))
        return
      }

      // 只对真正的用户消息触发闪烁/通知，忽略静默系统消息
      const isUserMsg = msg.type === 'message' || msg.type === 'ai_response'
      if (!isUserMsg) {
        // 静默消息仍要分发给消费者（ChatView 处理订阅确认等）
        onMessageRef.current?.(msg)
        return
      }

      // 窗口闪烁：页面未聚焦时收到消息。标题只由 utils/docTitle 写——
      // 这里只报「有新消息、闪烁文案是什么」，自己开 interval 会和未读计数互相覆盖
      if (document.hidden && !flashLockRef.current && localStorage.getItem('notifications_enabled') !== 'false') {
        flashLockRef.current = true
        const origFavicon = ((document.querySelector('link[rel*="icon"]') || document.querySelector('link[rel="shortcut icon"]')) as HTMLLinkElement | null)?.href

        // 闪烁文案（带发送者昵称）：标题格式由 docTitle 统一拼
        const sender = msg.data?.sender_name || ''
        startTitleFlash(sender ? `${sender} · ${t('chat:newMessages')}` : t('chat:newMessages'))

        // Favicon 红点
        try {
          const link = document.querySelector<HTMLLinkElement>('link[rel*="icon"]') || document.querySelector<HTMLLinkElement>('link[rel="shortcut icon"]')
          if (link && origFavicon) badgeFavicon(origFavicon).then((url) => {
            // 用户已切回来则跳过（Promise 可能比 stop 慢）
            if (flashLockRef.current) link!.href = url
          })
        } catch {}

        // 桌面通知
        if ('Notification' in window && Notification.permission === 'granted') {
          try {
            new Notification(BASE_TITLE, { body: t('chat:newMessages'), tag: 'copree_msg' })
          } catch {}
        } else if ('Notification' in window && Notification.permission !== 'denied') {
          Notification.requestPermission()
        }

        const stop = () => {
          stopTitleFlash()
          if (origFavicon) {
            const link = document.querySelector<HTMLLinkElement>('link[rel*="icon"]') || document.querySelector<HTMLLinkElement>('link[rel="shortcut icon"]')
            if (link) link.href = origFavicon
          }
          flashLockRef.current = false
          window.removeEventListener('focus', stop)
          document.removeEventListener('visibilitychange', stop)
        }
        window.addEventListener('focus', stop, { once: true })
        document.addEventListener('visibilitychange', stop, { once: true })
      }

      // 分发给消费者回调（ChatView 注册）
      // 无需 flushSync：消费者内部全部使用函数式 setState(prev => ...),
      // 即使 React 18 批处理合并多次调用，prev 链式叠加也不会丢失消息。
      onMessageRef.current?.(msg)
    }

    ws.onclose = (event) => {
      // 1000=正常关闭, 1001=离开页面, 4001=认证失败 → 不重连
      const cleanClose = event.code === 1000 || event.code === 1001 || event.code === 4001
      if (!mountedRef.current || cleanClose) {
        setConnected(false)
        setReconnecting(false)
        return
      }
      // 非正常关闭 → 调度重连
      setConnected(false)
      scheduleReconnect()
    }

    ws.onerror = () => {
      // onclose 会紧接着触发，连接状态由 onclose 统一处理
    }

    return () => {
      // 清理：干净关闭，不触发重连
      ws.onclose = null
      ws.close(1000)
      wsRef.current = null
    }
  }, [conversationType, conversationId])

  // connect 挂到 ref（scheduleReconnect 通过 connectRef 调用，打破循环依赖）
  connectRef.current = connect

  // ── 主 effect：对话参数变化时重连 ──
  useEffect(() => {
    mountedRef.current = true

    // 对话切换 → 重置状态
    clearRetryTimer()
    retryCountRef.current = 0
    setConnected(false)
    setReconnecting(false)
    setGaveUp(false)

    let heartbeatTimer: ReturnType<typeof setInterval> | null = null

    /** 网络恢复 / 切回前台时立刻探活：比等满退避更贴近真实原因。
     *  连接还活着就什么都不做，避免把正常连接打断。 */
    let offReachable: (() => void) | null = null

    function kick() {
      if (!mountedRef.current || document.visibilityState === 'hidden') return
      const ws = wsRef.current
      if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return
      clearRetryTimer()
      retryCountRef.current = 0
      setGaveUp(false)
      connectRef.current()
    }

    /** 切对话/卸载的收尾：定时器、心跳、网络监听、闪烁、连接都要停 */
    const teardown = () => {
      mountedRef.current = false
      clearRetryTimer()
      if (heartbeatTimer !== null) {
        clearInterval(heartbeatTimer)
        heartbeatTimer = null
      }
      window.removeEventListener('online', kick)
      offReachable?.()
      offReachable = null
      document.removeEventListener('visibilitychange', kick)
      errorTimersRef.current.forEach(clearTimeout)
      errorTimersRef.current.clear()
      // 闪烁不停会一直在后台改标题（原先那条 interval 就是这么漏的）
      stopTitleFlash()
    }

    if (!conversationId) return teardown

    const token = getAccessToken()
    if (!token) return teardown

    window.addEventListener('online', kick)
    // 服务恢复时立即重连，不再等满当前退避间隔
    offReachable = on('service:reachable', kick)
    document.addEventListener('visibilitychange', kick)

    // 心跳：半开连接不会触发 onclose，只能按「多久没收到任何帧」自己判定
    heartbeatTimer = setInterval(() => {
      const ws = wsRef.current
      if (!ws || ws.readyState !== WebSocket.OPEN) return
      if (Date.now() - lastFrameAtRef.current > HEARTBEAT_TIMEOUT_MS) {
        console.warn('🔌 心跳超时，主动断开后重连')
        ws.close(4000, 'heartbeat timeout')
      }
    }, HEARTBEAT_CHECK_MS)

    const cleanup = connect()

    return () => {
      teardown()
      if (cleanup) cleanup()
    }
  }, [conversationType, conversationId, connect])

  const sendMessage = useCallback((content: string, replyTo?: number, attachments?: Array<{file_id: number, name: string, size: number, mime_type: string}>) => {
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      const payload: any = {
        type: 'send',
        content,
        reply_to: replyTo ?? null,
      }
      if (attachments && attachments.length > 0) {
        payload.attachments = attachments
      }
      if (conversationType === 'group') {
        payload.group_id = conversationId
      } else {
        payload.session_id = conversationId
      }
      wsRef.current.send(JSON.stringify(payload))
    }
  }, [conversationType, conversationId])

  const sendTyping = useCallback((isTyping: boolean) => {
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      const payload: any = {
        type: 'typing',
        is_typing: isTyping,
      }
      if (conversationType === 'group') {
        payload.group_id = conversationId
      } else {
        payload.session_id = conversationId
      }
      wsRef.current.send(JSON.stringify(payload))
    }
  }, [conversationType, conversationId])

  const clearErrors = useCallback(() => setErrors([]), [])

  /** 手动重连（界面上的「点击重试」）：清零退避后立刻连一次 */
  const retryNow = useCallback(() => {
    clearRetryTimer()
    retryCountRef.current = 0
    setGaveUp(false)
    setReconnecting(true)
    connectRef.current()
  }, [])

  // 内联工具函数（仅操作 ref，不需要 useCallback）
  function clearRetryTimer() {
    if (retryTimerRef.current !== null) {
      clearTimeout(retryTimerRef.current)
      retryTimerRef.current = null
    }
  }

  return {
    connected,
    reconnecting,
    gaveUp,
    retryNow,
    errors,
    sendMessage,
    sendTyping,
    clearErrors,
  }
}

/** 在 favicon 右上角叠加红点，返回 data URL */
function badgeFavicon(src: string): Promise<string> {
  return new Promise((resolve) => {
    const img = new Image()
    img.crossOrigin = 'anonymous'
    img.onload = () => {
      try {
        const c = document.createElement('canvas')
        c.width = Math.max(img.width, 1)
        c.height = Math.max(img.height, 1)
        const ctx = c.getContext('2d')!
        ctx.drawImage(img, 0, 0)
        const r = Math.max(c.width, c.height) * 0.22
        const cx = c.width - r
        const cy = r
        ctx.beginPath()
        ctx.arc(cx, cy, r, 0, Math.PI * 2)
        ctx.fillStyle = '#ff3b30'
        ctx.fill()
        ctx.strokeStyle = '#fff'
        ctx.lineWidth = Math.max(1.5, r * 0.25)
        ctx.stroke()
        resolve(c.toDataURL('image/png'))
      } catch {
        resolve(src)
      }
    }
    img.onerror = () => resolve(src)
    img.src = src
  })
}
