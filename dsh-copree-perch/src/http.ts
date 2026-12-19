// SPDX-License-Identifier: MIT
/**
 * 插件 HTTP 端点的读写工具。
 *
 * 只放与路由无关的公共动作：读 JSON、写 JSON、读原始字节。各业务模块（管理器与
 * 单实例运行时）共用这一份，避免每个端点各写一遍请求体解析与响应头。
 */
import type { ServerResponse } from 'node:http'

export function writeJson(res: ServerResponse, status: number, body: unknown): void {
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
  })
  res.end(JSON.stringify(body, null, 2))
}

/** 读请求体并当作 JSON 解析。空体返回 undefined（调用方按「没带东西」处理）。 */
export async function readJsonBody(req: unknown): Promise<unknown> {
  const request = req as {
    on?: (event: 'data' | 'end' | 'error', handler: (chunk?: unknown) => void) => void
  }
  if (typeof request.on !== 'function') return undefined
  const chunks: Buffer[] = []
  return await new Promise<unknown>((resolve, reject) => {
    request.on?.('data', (chunk) => { chunks.push(Buffer.from(chunk as Buffer)) })
    request.on?.('error', (error) => { reject(error instanceof Error ? error : new Error(String(error))) })
    request.on?.('end', () => {
      const text = Buffer.concat(chunks).toString('utf8')
      if (text.trim() === '') { resolve(undefined); return }
      try {
        resolve(JSON.parse(text))
      } catch (error) {
        reject(error instanceof Error ? error : new Error(String(error)))
      }
    })
  })
}

/** 读原始请求体。头像上传用，不解析、不拼字符串。 */
export async function readRawBody(req: unknown, limit: number): Promise<Buffer> {
  const request = req as {
    on?: (event: 'data' | 'end' | 'error', handler: (chunk?: unknown) => void) => void
    destroy?: () => void
  }
  if (typeof request.on !== 'function') throw new Error('请求体不可读')
  const chunks: Buffer[] = []
  let size = 0
  await new Promise<void>((resolve, reject) => {
    request.on?.('data', (chunk) => {
      const buffer = Buffer.from(chunk as Buffer)
      size += buffer.byteLength
      if (size > limit) {
        request.destroy?.()
        reject(new Error('文件超过大小上限'))
        return
      }
      chunks.push(buffer)
    })
    request.on?.('error', (error) => {
      reject(error instanceof Error ? error : new Error(String(error)))
    })
    request.on?.('end', () => { resolve() })
  })
  return Buffer.concat(chunks)
}
