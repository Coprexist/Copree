/** 协议树：把后端返回的协议分支按族归拢，供选择器与编辑器共用。
 *
 * 顺序完全沿用后端：族按 families.py 的登记顺序，族内分支按 registry.py 的登记顺序。
 * 前端不排序、不去重，只做分组——多一份排序规则就会与后端漂。
 */
import type { ApiProtocol } from './types'

export interface ProtocolFamilyGroup {
  key: string
  label: string
  summary: string
  branches: ApiProtocol[]
}

export function groupProtocols(protocols: ApiProtocol[]): ProtocolFamilyGroup[] {
  const groups: ProtocolFamilyGroup[] = []
  const byKey = new Map<string, ProtocolFamilyGroup>()
  for (const item of protocols) {
    let group = byKey.get(item.family)
    if (!group) {
      group = {
        key: item.family,
        label: item.family_label,
        summary: item.family_summary,
        branches: [],
      }
      byKey.set(item.family, group)
      groups.push(group)
    }
    group.branches.push(item)
  }
  return groups
}
