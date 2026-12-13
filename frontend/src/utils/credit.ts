/**
 * 额度显示：余额现在是两位小数（迁移 0158），界面上不必把 `10.00` 这种尾零摆出来。
 *
 * 保留两位有效小数、去掉多余的 0：10.00 → 10、10.50 → 10.5、0.05 → 0.05。
 * 不在这里做四舍五入以外的处理——显示值与账本保持一致比"看起来整齐"重要。
 */
export function formatCredit(value: unknown): string {
  const amount = Number(value ?? 0)
  if (!Number.isFinite(amount)) return '0'
  const fixed = amount.toFixed(2)
  if (fixed.endsWith('.00')) return fixed.slice(0, -3)
  if (fixed.endsWith('0')) return fixed.slice(0, -1)
  return fixed
}
