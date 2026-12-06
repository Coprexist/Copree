// SPDX-License-Identifier: MIT
/**
 * 游标与会话映射的持久化。
 *
 * 游标由 runtime 自己保存（契约 §3：平台不记进度、无 ack、不重投）。
 * 每条事件**处理完**才写一次；写盘是原子的（同目录临时文件 + rename），
 * 崩在 rename 前后最坏丢一条事件的进度，不会写出半截 JSON。
 *
 * 落盘形状（state.json）：
 * {
 *   "version": 1,
 *   "cursor": 3,
 *   "sessionId": "...",
 *   "endpointId": 2,
 *   "agentId": 72,
 *   "agentPreset": "copree-runtime",
 *   "cwd": "/path",
 *   "updatedAt": "2026-12-03T..."
 * }
 * endpointId/agentId 只在收到响铃帧后才知道（帧里带指针）；之前是 undefined。
 */
import { mkdir, readFile, rename, writeFile } from 'node:fs/promises'
import { join } from 'node:path'

export interface RuntimeState {
  version: 1
  cursor: number
  sessionId?: string
  endpointId?: number
  agentId?: number
  agentPreset?: string
  cwd?: string
  updatedAt?: string
}

export function emptyState(): RuntimeState {
  return { version: 1, cursor: 0 }
}

export class StateStore {
  private readonly file: string

  constructor(private readonly dir: string) {
    this.file = join(dir, 'state.json')
  }

  get path(): string {
    return this.file
  }

  /** 读状态；文件不存在或损坏都退回空状态（游标 0 = 从头取）。 */
  async load(log?: (message: string) => void): Promise<RuntimeState> {
    let raw: string
    try {
      raw = await readFile(this.file, 'utf8')
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code !== 'ENOENT') {
        log?.(`读取 state.json 失败（按空状态处理）：${String(error)}`)
      }
      return emptyState()
    }
    try {
      const parsed = JSON.parse(raw) as Partial<RuntimeState>
      return {
        version: 1,
        cursor: typeof parsed.cursor === 'number' && Number.isFinite(parsed.cursor) ? parsed.cursor : 0,
        ...(typeof parsed.sessionId === 'string' ? { sessionId: parsed.sessionId } : {}),
        ...(typeof parsed.endpointId === 'number' ? { endpointId: parsed.endpointId } : {}),
        ...(typeof parsed.agentId === 'number' ? { agentId: parsed.agentId } : {}),
        ...(typeof parsed.agentPreset === 'string' ? { agentPreset: parsed.agentPreset } : {}),
        ...(typeof parsed.cwd === 'string' ? { cwd: parsed.cwd } : {}),
        ...(typeof parsed.updatedAt === 'string' ? { updatedAt: parsed.updatedAt } : {}),
      }
    } catch (error) {
      log?.(`state.json 不是合法 JSON（按空状态处理）：${String(error)}`)
      return emptyState()
    }
  }

  /** 原子写：临时文件 + rename。串行化由调用方保证（loop 是单线程的）。 */
  async save(state: RuntimeState): Promise<void> {
    await mkdir(this.dir, { recursive: true })
    const next: RuntimeState = { ...state, version: 1, updatedAt: new Date().toISOString() }
    const temp = `${this.file}.${process.pid}.${Date.now()}.tmp`
    await writeFile(temp, `${JSON.stringify(next, null, 2)}\n`, 'utf8')
    await rename(temp, this.file)
  }
}
