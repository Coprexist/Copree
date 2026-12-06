// SPDX-License-Identifier: MIT
/**
 * 状态回传：告诉平台「我在处理 / 我处理完了」。
 *
 * 为什么必须有它：外驻接管之后，平台不再跑内置推理，也就不会自己往活动状态里写东西。
 * 不报，群里和私信里就是一片安静——用户不知道它收到没有、在不在想。
 *
 * 三条约束，与平台契约一一对应（docs/dev/agent_endpoint.md §4.4）：
 *
 * - **租约**：报一次只买到 30 秒。长轮次靠心跳续报，否则转圈会在半路自己消失。
 * - **幂等**：同一条状态重复报只续期，平台不重播，前端不会闪。
 * - **不阻塞**：回传失败只记日志。可观测性坏掉，不该把消息投递也一起拖坏。
 *
 * 这里刻意不等响应、不重试：平台侧有租约兜底，迟到一条状态没有意义，
 * 而阻塞主循环的代价是消息晚到。
 */

const HEARTBEAT_MS = 10_000
const REQUEST_TIMEOUT_MS = 5_000

export interface PresenceLogger {
  warn: (message: string) => void
}

export interface PresenceOptions {
  baseUrl: string
  /** 外驻长期令牌。与工具面同一把，绝不写进日志。 */
  token: string
  log: PresenceLogger
}

export class Presence {
  /** 正在处理的帧（值就是 frame.ref，平台按它决定状态画在哪个会话）。 */
  private readonly active = new Set<string>()
  private timer: ReturnType<typeof setInterval> | undefined
  private stopped = false

  constructor(private readonly options: PresenceOptions) {}

  /** 开始处理这一帧。重复调用幂等（多帧落同一会话、连续多条事件都会撞到这里）。 */
  begin(frameRef: string): void {
    if (this.stopped) return
    // 已经在处理这一帧（同一帧连续来了几条事件）：心跳会替它续期，不必再发一条
    if (this.active.has(frameRef)) return
    this.active.add(frameRef)
    void this.report(frameRef, 'thinking')
    this.ensureHeartbeat()
  }

  /** 这一帧处理完了。没 begin 过就不发，避免无中生有一条结束。 */
  end(frameRef: string): void {
    if (!this.active.delete(frameRef)) return
    void this.report(frameRef, 'idle')
    if (this.active.size === 0) this.stopHeartbeat()
  }

  /** 正在处理的帧（诊断用）。 */
  get pending(): string[] {
    return [...this.active]
  }

  /** 卸载/停止：停心跳并清空。不再发请求——进程都要停了，状态自然会过期。 */
  stop(): void {
    this.stopped = true
    this.stopHeartbeat()
    this.active.clear()
  }

  private ensureHeartbeat(): void {
    if (this.timer !== undefined) return
    this.timer = setInterval(() => {
      for (const ref of this.active) void this.report(ref, 'thinking')
    }, HEARTBEAT_MS)
    // 心跳不该拖住进程退出
    this.timer.unref?.()
  }

  private stopHeartbeat(): void {
    if (this.timer === undefined) return
    clearInterval(this.timer)
    this.timer = undefined
  }

  private async report(frameRef: string, state: 'thinking' | 'idle'): Promise<void> {
    const url = `${this.options.baseUrl}/agent-endpoint/activity`
    try {
      const response = await fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${this.options.token}`,
        },
        body: JSON.stringify({ frame_ref: frameRef, state }),
        signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
      })
      if (!response.ok) {
        this.options.log.warn(`状态回传未成功（${state} ${frameRef}）：HTTP ${response.status}`)
      }
    } catch (error) {
      this.options.log.warn(`状态回传失败（${state} ${frameRef}）：${String(error)}`)
    }
  }
}
