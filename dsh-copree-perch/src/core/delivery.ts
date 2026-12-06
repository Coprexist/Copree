// SPDX-License-Identifier: MIT
/**
 * 投递：把一条已渲染的消息交给会话，并维护「会话 → agent」的活引用。
 *
 * 用 `steer` 而不是 `followup`：一条事件是「现在发生的事」，应当尽快进入模型
 * 当前这一轮（会话空闲时 steer 会直接开启一轮）。`followup` 会把每条事件排成
 * 独立的一轮，帧内连续两条消息就变成两次完整的模型往返——慢，且上下文被切碎。
 *
 * 投递即完成：消息进了会话的 inbox 就算交付，不在这里等 `turn/end`。
 * 这和外驻契约一致（平台无 ack、不重投），也让长任务不会卡住游标。
 */
import type { CopreeUserMessage } from '../prompt/message.ts'

export interface AgentLike {
  id: string
  session?: { id?: string }
  ctx?: unknown
  status?: string
  steer(message: CopreeUserMessage): void
  followup?(message: CopreeUserMessage): void
  cancel(cause: { kind: 'user' }, options?: { keepInbox?: boolean }): void
  whenIdle(): Promise<void>
}

interface ResolvedAgent {
  agent: AgentLike
}

interface ResolveError {
  error: { code: string; message: string }
}

/** 宿主侧查不到这个会话（被删、或换了 profile）。调用方据此重建落点。 */
export class SessionGone extends Error {
  constructor(readonly sessionId: string, message: string) {
    super(message)
    this.name = 'SessionGone'
  }
}

export interface DeliveryHost {
  agents: { get(sessionId: string): AgentLike | undefined }
  sessionController: { resolveAgent(sessionId: string): Promise<ResolvedAgent | ResolveError> }
}

/** 会话引用：先查 live 表，查不到再让宿主恢复；恢复不了就是 SessionGone。 */
export class Deliverer {
  private readonly cache = new Map<string, AgentLike>()

  constructor(private readonly host: DeliveryHost, private readonly log: (message: string) => void) {}

  async resolve(sessionId: string): Promise<AgentLike> {
    const cached = this.cache.get(sessionId)
    if (cached !== undefined) return cached

    const live = this.host.agents.get(sessionId)
    if (live !== undefined) {
      this.cache.set(sessionId, live)
      return live
    }

    const found = await this.host.sessionController.resolveAgent(sessionId)
    if ('agent' in found) {
      this.cache.set(sessionId, found.agent)
      this.log(`续上会话 ${sessionId}`)
      return found.agent
    }
    throw new SessionGone(sessionId, `会话 ${sessionId} 不可用（${found.error.code}）：${found.error.message}`)
  }

  /**
   * 投递一条消息。成功即完成；宿主拒绝（例如 agent 正在关闭）抛错，由调用方
   * 决定是否重试——投递失败与「模型答得不好」不是一回事。
   */
  deliver(agent: AgentLike, message: CopreeUserMessage): void {
    if (typeof agent.steer === 'function') {
      agent.steer(message)
      return
    }
    // 宿主不提供 steer 时退回 followup：语义更弱（独立成轮），但不至于投不进去。
    if (typeof agent.followup === 'function') {
      this.log('宿主未提供 steer，退回 followup 投递（事件会独立成轮）')
      agent.followup(message)
      return
    }
    throw new Error(`会话 ${agent.id} 既没有 steer 也没有 followup，无法投递`)
  }

  /** 撤销/卸载时取消该会话正在跑的工作；inbox 保留（消息还在，下次唤醒继续）。 */
  cancel(agent: AgentLike): void {
    try {
      agent.cancel({ kind: 'user' }, { keepInbox: true })
    } catch (error) {
      this.log(`取消会话 ${agent.id} 失败：${String(error)}`)
    }
  }

  forget(sessionId: string): void {
    this.cache.delete(sessionId)
  }

  clear(): void {
    this.cache.clear()
  }
}
