/**
 * 请求层统一超时策略。
 *
 * 浏览器 fetch 默认没有超时：连接挂起时 Promise 保持等待，页面停在加载中。读请求
 * （GET/HEAD）统一 15 秒上限；写请求承载导入、生成、导出等长耗时操作，默认不设上限，
 * 调用方可在 RequestOptions.timeoutMs 显式指定；0 表示关闭超时。
 */
export const DEFAULT_READ_TIMEOUT_MS = 15_000

export function resolveRequestTimeoutMs(
  method: string | undefined,
  timeoutMs: number | undefined,
): number {
  if (timeoutMs !== undefined) {
    return Number.isFinite(timeoutMs) && timeoutMs > 0 ? timeoutMs : 0
  }
  const verb = (method || 'GET').toUpperCase()
  return verb === 'GET' || verb === 'HEAD' ? DEFAULT_READ_TIMEOUT_MS : 0
}
