/**
 * 上传进度换算 —— 上传进度条的唯一口径。
 *
 * 进度为已发送字节与文件总字节之比，取整到整数百分比并夹在 0–100。
 * total 可能为 0、sent 可能超过 total 或为非有限值，原始比值越界时
 * 显示值仍落在进度条范围内。单调性由调用方保证：sent 只增不减，重复百分比由调用方去重。
 */
export function uploadPercent(sent: number, total: number): number {
  if (!Number.isFinite(sent) || !Number.isFinite(total) || total <= 0) return 0
  return Math.max(0, Math.min(100, Math.round((sent / total) * 100)))
}
