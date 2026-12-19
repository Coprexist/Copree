/**
 * 全局服务连接状态：失败上报、延迟显示、恢复探测。
 *
 * API 客户端把请求失败与成功上报到这里，ServiceStatusBanner 与聊天页订阅同一份快照。
 *
 * 规则：
 * - 首次失败等待 SHOW_DELAY_MS 再显示；等待期间收到成功响应会取消显示。
 * - 连续失败不重置显示等待、探测次数与退避间隔；界面上不展示重试次数。
 * - 任一成功响应立即恢复；状态非正常时按指数退避探测 /health，间隔不超过
 *   Retry-After 与 MAX_PROBE_INTERVAL_MS。
 * - 网络恢复或页面回到前台时立即探测；页面隐藏期间不探测。
 */
import { getApiBaseUrl } from '../api/baseUrl'
import { emit } from './events'

export type ServiceIssue = 'unreachable' | 'degraded'

export interface ServiceStatusSnapshot {
  /** 当前问题类型；未显示时为空 */
  issue: ServiceIssue | null
  /** 是否已过显示延迟、需要展示状态条 */
  visible: boolean
}

/** 首次失败到显示状态条的等待：短暂的请求失败不打断页面 */
export const SHOW_DELAY_MS = 1000
/** 单次 /health 探测的等待上限 */
export const PROBE_TIMEOUT_MS = 3000
/** 探测退避起点：首次失败后等 1 秒 */
export const PROBE_BASE_MS = 1000
/** 探测间隔上限：状态条展示期间只有轻量 /health 请求，恢复后尽快收起 */
export const MAX_PROBE_INTERVAL_MS = 5000
export const DEFAULT_RETRY_AFTER_SECONDS = 10
export const MIN_RETRY_AFTER_SECONDS = 1
export const MAX_RETRY_AFTER_SECONDS = 60
/** 服务恢复时派发；聊天页据此立即重连实时通道 */

export function clampRetryAfterSeconds(value: unknown): number {
  const seconds = typeof value === 'number' ? value : Number(value)
  if (!Number.isFinite(seconds) || seconds <= 0) return DEFAULT_RETRY_AFTER_SECONDS
  return Math.min(MAX_RETRY_AFTER_SECONDS, Math.max(MIN_RETRY_AFTER_SECONDS, seconds))
}

/**
 * 第 failures 次连续探测失败后的等待：1 次失败等 1 秒，每次翻倍；上限取
 * Retry-After 与 MAX_PROBE_INTERVAL_MS 中较小者。failures 非法时按 1 次处理。
 */
export function nextProbeDelayMs(
  failures: number,
  retryAfterSeconds: unknown = DEFAULT_RETRY_AFTER_SECONDS,
): number {
  const cap = Math.min(clampRetryAfterSeconds(retryAfterSeconds) * 1000, MAX_PROBE_INTERVAL_MS)
  const count = Number.isFinite(failures) && failures > 0 ? Math.floor(failures) : 1
  return Math.min(cap, PROBE_BASE_MS * Math.pow(2, Math.min(count - 1, 30)))
}

let issue: ServiceIssue | null = null
let visible = false
let retryAfterSeconds = DEFAULT_RETRY_AFTER_SECONDS
let probeFailures = 0
let showTimer: ReturnType<typeof setTimeout> | null = null
let probeTimer: ReturnType<typeof setTimeout> | null = null
let probeController: AbortController | null = null
/** 每次恢复递增；在途探测回来时用它判断结果是否已过期 */
let epoch = 0
let domListenersAttached = false
let snapshot: ServiceStatusSnapshot = { issue: null, visible: false }
const listeners = new Set<() => void>()

function publish() {
  const next: ServiceStatusSnapshot =
    visible && issue ? { issue, visible: true } : { issue: null, visible: false }
  if (next.issue === snapshot.issue && next.visible === snapshot.visible) return
  snapshot = next
  for (const listener of [...listeners]) listener()
}

export function getServiceStatusSnapshot(): ServiceStatusSnapshot {
  return snapshot
}

export function subscribeServiceStatus(listener: () => void): () => void {
  listeners.add(listener)
  attachDomListeners()
  return () => {
    listeners.delete(listener)
  }
}

function attachDomListeners() {
  if (domListenersAttached || typeof window === 'undefined' || typeof document === 'undefined') return
  domListenersAttached = true
  window.addEventListener('online', onNetworkOnline)
  document.addEventListener('visibilitychange', onVisibilityChange)
}

function onNetworkOnline() {
  probeNow()
}

function onVisibilityChange() {
  if (document.visibilityState === 'visible') probeNow()
}

function clearShowTimer() {
  if (showTimer !== null) {
    clearTimeout(showTimer)
    showTimer = null
  }
}

function clearProbeTimer() {
  if (probeTimer !== null) {
    clearTimeout(probeTimer)
    probeTimer = null
  }
}

function startShowTimer() {
  if (showTimer !== null) return
  showTimer = setTimeout(() => {
    showTimer = null
    if (!issue) return
    visible = true
    probeFailures = 0
    publish()
    probeNow()
  }, SHOW_DELAY_MS)
}

/**
 * 上报一次请求失败。问题类型以最近一次上报为准；已有问题状态时不重置显示等待与
 * 探测退避，只更新类型与 Retry-After。
 */
export function reportUnavailable(kind: ServiceIssue, retryAfter?: unknown) {
  attachDomListeners()
  issue = kind
  if (retryAfter !== undefined) retryAfterSeconds = clampRetryAfterSeconds(retryAfter)
  if (showTimer === null && !visible) startShowTimer()
  if (visible) publish()
}

/**
 * 上报服务可达：任一次成功请求、/health 200 都走这里。从异常状态恢复时清空定时器、
 * 终止在途探测并派发恢复事件；正常状态下直接返回，不产生副作用。
 */
export function reportReachable() {
  if (issue === null && !visible && showTimer === null) return
  epoch += 1
  clearShowTimer()
  clearProbeTimer()
  const inFlight = probeController
  probeController = null
  if (inFlight) inFlight.abort()
  issue = null
  visible = false
  probeFailures = 0
  publish()
  if (typeof window !== 'undefined') emit('service:reachable')
}

function probeNow() {
  if (!issue) return
  clearProbeTimer()
  void runProbe()
}

async function runProbe() {
  if (!issue || probeController) return
  // 页面在后台时不探测；回到前台时由 visibilitychange 触发
  if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return
  const myEpoch = epoch
  const controller = new AbortController()
  probeController = controller
  const timeout = setTimeout(() => controller.abort(), PROBE_TIMEOUT_MS)
  try {
    const res = await fetch(`${getApiBaseUrl()}/health`, {
      cache: 'no-store',
      signal: controller.signal,
    })
    if (myEpoch !== epoch) return
    if (res.ok) {
      reportReachable()
      return
    }
    if (res.status === 503) {
      const body = await res.json().catch(() => null) as { code?: string } | null
      if (myEpoch !== epoch) return
      // 后端可达、依赖未就绪：从连接中断切换为降级；其它 503 保持当前类型
      if (body?.code === 'DEGRADED' && issue) {
        issue = 'degraded'
        if (visible) publish()
      }
    }
  } catch {
    /* 连接仍未恢复或请求超时：保持当前状态，按退避继续探测 */
  } finally {
    clearTimeout(timeout)
    if (probeController === controller) probeController = null
  }
  if (myEpoch !== epoch || !issue) return
  if (visible) scheduleProbe()
}

function scheduleProbe() {
  if (!issue || !visible || probeTimer !== null || probeController) return
  probeFailures += 1
  const delay = nextProbeDelayMs(probeFailures, retryAfterSeconds)
  probeTimer = setTimeout(() => {
    probeTimer = null
    void runProbe()
  }, delay)
}
