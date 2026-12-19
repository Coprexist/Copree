/**
 * 通道配对名单刷新。
 *
 * 刷新名单只更新配对相关的四个字段（owner / pending / approved / blocked）。视图中的其他字段
 * 保持刷新前的值。草稿与机密输入存放在组件状态中，本模块不读写这些状态。
 */
export interface PairingSnapshot {
  plugin_id: string
  owner: unknown
  pending: unknown[]
  approved: unknown[]
  blocked: unknown[]
}

/**
 * 用最新视图中的配对字段更新现有视图。
 *
 * 最新视图缺少某条通道时，该通道保持原对象。其余字段继续使用刷新前的值。
 * 函数返回新数组，不修改入参。
 */
export function mergePairingSnapshots<T extends PairingSnapshot>(
  previous: T[],
  latest: PairingSnapshot[],
): T[] {
  const byPlugin = new Map(latest.map(item => [item.plugin_id, item]))
  return previous.map(view => {
    const fresh = byPlugin.get(view.plugin_id)
    if (!fresh) return view
    return {
      ...view,
      owner: fresh.owner,
      pending: fresh.pending,
      approved: fresh.approved,
      blocked: fresh.blocked,
    }
  })
}
