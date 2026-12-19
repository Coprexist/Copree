// SPDX-License-Identifier: MIT
/**
 * 浏览器半侧的 JSON 请求封装：统一接受类型、错误体解析与错误信息格式。
 * 面板的功能模块共用这一份实现。
 */
export async function apiJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    headers: {
      accept: 'application/json',
      ...(init?.body === undefined ? {} : { 'content-type': 'application/json' }),
    },
    ...init,
  })
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json() as { reason?: string }
      detail = body.reason ?? detail
    } catch { /* 非 JSON 错误体：保留状态码 */ }
    throw new Error(detail || ('HTTP ' + res.status))
  }
  return await res.json() as T
}
