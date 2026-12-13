/**
 * 更新说明的版本树 —— 小级折叠在父级底下。
 *
 * 树由后端按版本号前缀合并后下发（层级解析只有一处，见 services/infrastructure/release_notes.py），
 * 这里只负责开合与选中：分组节点点一下开合，带正文的节点同时切正文。
 */
import { ChevronRight } from 'lucide-react'
import Button from './ui/Button'
import type { ReleaseNotesNode } from '../hooks/useReleaseNotes'

/** 某个版本在树里的路径（含自身）；找不到返回空数组 */
export function pathTo(nodes: ReleaseNotesNode[], version: string): string[] {
  for (const node of nodes) {
    if (node.version === version) return [node.version]
    const deeper = pathTo(node.children, version)
    if (deeper.length) return [node.version, ...deeper]
  }
  return []
}

export default function ReleaseNotesVersionTree({
  nodes,
  depth = 0,
  expanded,
  onToggle,
  selected,
  onSelect,
}: {
  nodes: ReleaseNotesNode[]
  depth?: number
  expanded: Set<string>
  onToggle: (version: string) => void
  selected: string
  onSelect: (version: string) => void
}) {
  return (
    <>
      {nodes.map((node) => {
        const hasChildren = node.children.length > 0
        const open = expanded.has(node.version)
        const active = node.version === selected
        return (
          <div key={node.version}>
            <div style={{ paddingLeft: depth * 12 }}>
              <Button
                size="sm"
                variant="ghost"
                className={'w-full justify-start' + (active ? ' is-active' : '')}
                icon={hasChildren ? (
                  <ChevronRight
                    size={12}
                    className={'shrink-0 transition-transform ' + (open ? 'rotate-90' : '')}
                  />
                ) : <span className="inline-block w-3" />}
                onClick={() => {
                  if (node.entry) onSelect(node.version)
                  if (hasChildren) onToggle(node.version)
                }}
              >
                <span className="truncate">{node.version}</span>
              </Button>
            </div>
            {hasChildren && open && (
              <ReleaseNotesVersionTree
                nodes={node.children}
                depth={depth + 1}
                expanded={expanded}
                onToggle={onToggle}
                selected={selected}
                onSelect={onSelect}
              />
            )}
          </div>
        )
      })}
    </>
  )
}
