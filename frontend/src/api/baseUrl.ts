/**
 * API 基地址与文件下载地址的唯一来源。
 *
 * 单独成文件是为了让连接状态探测与 API 客户端共用同一份地址解析，而不形成
 * client → 连接状态 → client 的循环依赖。
 */

/** 嵌入模式检测（与 embed/bridge 的 isEmbedded 同规则；此处独立实现避免循环依赖） */
export function isEmbeddedMode(): boolean {
  try {
    return typeof window !== 'undefined' && new URLSearchParams(window.location.search).has('embed')
  } catch {
    return false
  }
}

/** 嵌入模式下的 API 前缀（宿主 DSH 通过同源代理提供） */
const EMBED_API_PREFIX = '/copree-api'

/**
 * 读取当前登录态的 access_token。localStorage 不可用时返回 null，按未登录处理。
 * 全站读取 token 只走这里。
 */
export function getAccessToken(): string | null {
  try {
    return localStorage.getItem('access_token')
  } catch {
    return null
  }
}

export function getApiBaseUrl(): string {
  // 嵌入模式（DSH iframe）：走宿主同源代理前缀
  if (isEmbeddedMode()) return EMBED_API_PREFIX
  // 桌面端：从 localStorage 读取实例地址
  const stored = localStorage.getItem('instance_url')
  if (stored) {
    return stored.replace(/\/+$/, '') + '/api'
  }
  // Web 端：使用默认值
  return '/api'
}

/**
 * 附件下载地址。<img>/<a>/<iframe> 带不上 Authorization 头，token 只能走 query；
 * 嵌入模式与桌面端的 base 差异也在这里收敛，组件里不再手拼 /api。
 * inline=true 时后端对 PDF 返回 Content-Disposition: inline，供预览 iframe 渲染；
 * 下载动作不传该参数，仍返回 attachment。
 */
export function fileDownloadUrl(fileId: number, options: { inline?: boolean } = {}): string {
  const inlineParam = options.inline ? '&inline=1' : ''
  return `${getApiBaseUrl()}/fs/download/${fileId}?token=${getAccessToken() || ''}${inlineParam}`
}
