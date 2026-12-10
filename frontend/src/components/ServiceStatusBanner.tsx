/**
 * 服务可用性状态条 —— 后端不可达时的非模态提示。
 *
 * 为什么不复用维护弹窗：那个表达的是「管理员主动暂停服务」，用模态框；
 * 后端自己退出（容器挂了、代理上游断连）是另一件事，而且第一次撞见它的
 * 往往是登录页——登录页不在 Layout 里，拿不到维护弹窗的监听。
 *
 * 触发来源只有两条，都不靠轮询：
 *   - api/client.ts 收到 503 + code=SERVICE_UNAVAILABLE（边缘代理兜底）
 *   - api/client.ts 的 fetch 直接抛错（断网，或代理本身也没了）
 * 恢复判定：按边缘给的 Retry-After 周期探测 /health，200 才收起。
 * 这里故意用裸 fetch：探测本身不能触发状态条，否则会自己喂自己。
 */
import { useEffect, useState } from 'react'
import { useT } from '../i18n/I18nContext'
import { getApiBaseUrl } from '../api/client'

const DEFAULT_RETRY_SECONDS = 10

export default function ServiceStatusBanner() {
  const t = useT()
  const [visible, setVisible] = useState(false)
  const [attempt, setAttempt] = useState(1)
  const [retryAfter, setRetryAfter] = useState(DEFAULT_RETRY_SECONDS)
  // 「连接中断」与「降级」是两种状态：前者是请求根本没到后端，后者是后端活着、
  // 依赖没就绪。文案分开，用户能据此判断是等一会儿还是去看数据库。
  const [degraded, setDegraded] = useState(false)

  useEffect(() => {
    const onUnavailable = (event: Event) => {
      const detail = (event as CustomEvent).detail || {}
      const seconds = Number(detail.retryAfter)
      setRetryAfter(Number.isFinite(seconds) && seconds > 0 ? seconds : DEFAULT_RETRY_SECONDS)
      setDegraded(Boolean(detail.degraded))
      setAttempt(1)
      setVisible(true)
    }
    window.addEventListener('service-unavailable', onUnavailable)
    return () => window.removeEventListener('service-unavailable', onUnavailable)
  }, [])

  useEffect(() => {
    if (!visible) return
    let cancelled = false
    const probe = async () => {
      try {
        const res = await fetch(`${getApiBaseUrl()}/health`, { cache: 'no-store' })
        // 只有 200 才算恢复：503 表示后端活着但数据库仍降级，继续等
        if (res.ok) {
          if (!cancelled) { setVisible(false); setAttempt(1) }
          return
        }
      } catch {
        /* 还没恢复：下一轮再探 */
      }
      if (!cancelled) setAttempt((n) => n + 1)
    }
    const id = window.setInterval(probe, retryAfter * 1000)
    return () => { cancelled = true; window.clearInterval(id) }
  }, [visible, retryAfter])

  if (!visible) return null

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed inset-x-0 top-0 z-[100] flex items-center justify-center gap-2 bg-amber-500 px-3 py-1.5 text-xs font-medium text-white shadow-sm"
    >
      <span
        aria-hidden="true"
        className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-white/40 border-t-white"
      />
      {t(degraded ? 'common:serviceDegraded' : 'common:serviceUnavailable', { count: attempt })}
    </div>
  )
}
