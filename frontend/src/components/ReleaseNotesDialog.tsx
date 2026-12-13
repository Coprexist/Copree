/**
 * 「更新说明」弹窗：把这一版对管理员意味着什么说清楚。
 *
 * 数据由调用方传入（管理台外壳与「版本与更新」卡片都持有同一份 useReleaseNotes 缓存），
 * 弹窗自己只做三件事：切换版本、展示 markdown、关闭时记已读。这样不会为了一个展示层
 * 再发一次请求，也避免「弹窗自己拉数据、失败后弹窗里一片空白」的中间态。
 *
 * 为什么不做前端版本比较：pending 的 from→to 由后端算（version.py::compare_versions 是唯一判据），
 * 这里只负责把后端给的文字摆出来。
 *
 * 为什么「完整变更」用 window.open 而不是 ExternalLinkSafe：后者会先弹一次确认框，
 * 叠在这个弹窗上就是两层遮罩；管理员点「完整变更」是有意的动作，不存在误触离开的场景。
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { ChevronRight, ExternalLink, Loader2 } from 'lucide-react'
import { useT } from '../i18n/I18nContext'
import { Button, DialogFooter, Modal, Select } from './ui'
import MarkdownContent from './shared/MarkdownContent'
import { scrollFadeClass, useScrollEdges } from '../hooks/useScrollEdges'
import {
  markReleaseNotesSeen,
  type ReleaseNotesData,
  type ReleaseNotesNode,
} from '../hooks/useReleaseNotes'

/** 完整变更的公开入口：指向默认分支（CHANGELOG 是长期文件，指预览分支会随分支删除而 404） */
const CHANGELOG_URL = 'https://github.com/Coprexist/Copree/blob/main/CHANGELOG.md'

/**
 * 说明文件里的 [CHANGELOG](../../../../CHANGELOG.md) 是相对仓库根的路径，给「在仓库里读」
 * 用；应用内没有这个相对路径，原样渲染会跳到一个 404。展示层改写为绝对地址，不改数据。
 */
function normalizeBody(body: string): string {
  return body.replace(/\]\((?:[^)]*?)CHANGELOG\.md\)/g, `](${CHANGELOG_URL})`)
}

/** 某个版本在树里的路径（含自身）；找不到返回空数组 */
function pathTo(nodes: ReleaseNotesNode[], version: string): string[] {
  for (const node of nodes) {
    if (node.version === version) return [node.version]
    const deeper = pathTo(node.children, version)
    if (deeper.length) return [node.version, ...deeper]
  }
  return []
}

/**
 * 版本树：小级折叠在父级底下，点父级展开/收起。
 *
 * 分组节点（entry 为 null）只负责开合；带正文的节点同时切换正文与开合——它是"这一级也有说明"
 * 的版本，两个动作指向同一处，拆成两个点击区反而让人多试一次。
 */
function VersionTree({ nodes, depth = 0, expanded, onToggle, selected, onSelect }: {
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
              <VersionTree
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

export default function ReleaseNotesDialog({ open, data, onClose, initialMode = 'current' }: {
  open: boolean
  data: ReleaseNotesData | null
  onClose: () => void
  /** 打开时定位：更新说明=当前版本；更新历史=从最新一条开始（列表里仍可切回任意版本） */
  initialMode?: 'current' | 'history'
}) {
  const t = useT()
  const entries = useMemo(() => data?.entries ?? [], [data])
  // 用户点了历史版本才写进 selectedVersion；空串表示「还没选」，按入口模式取默认版本。
  // 这样每次打开首帧就是正确版本，不会先闪一帧空白再被 effect 补上。关闭时清空，重新定位。
  const [selectedVersion, setSelectedVersion] = useState('')
  const [expanded, setExpanded] = useState<Set<string>>(new Set())
  const bodyRef = useRef<HTMLDivElement>(null)
  // 打开时重算两端渐隐：弹窗刚挂载时元素尺寸还是 0，不重算会一直显示「底部还有内容」。
  // entries.length 也进依赖：空态与正文是两棵不同的子树，正文那棵挂载时监听要重绑。
  const edges = useScrollEdges(bodyRef, [open, selectedVersion, entries.length])

  const currentVersion = data?.current || ''
  // 更新说明=当前版本；更新历史=从最新一条开始（列表里仍可切回任意版本）
  const fallbackVersion = initialMode === 'history'
    ? entries[0]?.version
    : (entries.some((item) => item.version === currentVersion) ? currentVersion : entries[0]?.version)
  const displayVersion = selectedVersion || fallbackVersion || ''

  const entry = entries.find((item) => item.version === displayVersion) || null
  // 旧后端没有 tree 时退回平铺：弹窗的正文与已读水位都只依赖 entries
  const tree = useMemo<ReleaseNotesNode[]>(
    () => (data?.tree?.length
      ? data.tree
      : entries.map((item) => ({ version: item.version, entry: item, children: [] }))),
    [data, entries],
  )
  // 跨级只默认打开到最高级：展开路径到最新这一版，其余父级收起
  const expandKey = useMemo(() => pathTo(tree, displayVersion).slice(0, -1).join('/'), [tree, displayVersion])
  useEffect(() => {
    if (!open) return
    setExpanded(new Set(expandKey ? expandKey.split('/') : []))
  }, [open, expandKey])
  const pending = data?.pending
  // pending 的 from→to 只对「当前这一版」有意义；翻历史时用发布日期
  const subtitle = pending && pending.to === displayVersion
    ? t('releaseNotes:upgraded', { from: pending.from, to: pending.to })
    : entry?.date ? t('releaseNotes:releasedOn', { date: entry.date }) : ''

  const close = () => {
    // 关掉就代表看过这一版：已读水位记 current，而不是弹窗里最后停在的历史版本。
    // current 没有说明文件时后端会按「未知版本」拒绝（400），那种情况本来也弹不出窗，不发
    if (data && data.entries.some((item) => item.version === data.current)) {
      void markReleaseNotesSeen(data.current)
    }
    // 清掉这次的选择与展开状态：下次打开按入口语义重新定位（否则会停在上次看的那一版）
    setSelectedVersion('')
    setExpanded(new Set())
    onClose()
  }

  return (
    <Modal
      open={open}
      onClose={close}
      size="lg"
      mobileFullscreen
      title={(
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="truncate">
            {t('releaseNotes:title')}{displayVersion ? ` · v${displayVersion}` : ''}
          </span>
          {subtitle && <span className="text-3xs font-normal text-textMuted">{subtitle}</span>}
        </span>
      )}
      // 弹窗自己排版（左列表 + 正文 + 底部操作条），所以把 Modal 内容区的内边距与滚动收掉：
      // 滚动必须发生在正文那一列，跟着整块一起滚会把标题栏和版本列表也滚走
      bodyClassName="flex min-h-0 flex-col !p-0 !overflow-hidden"
    >
      <div className="flex min-h-0 flex-1 flex-col md:flex-row">
        {entries.length === 0 ? (
          <div className="flex min-h-[200px] flex-1 items-center justify-center px-5 py-8">
            {data ? (
              <p className="text-xs text-textMuted">{t('releaseNotes:noNotes')}</p>
            ) : (
              // 数据还没到时给 Spinner 而不是空白：父级本应在有数据后才打开，这里只是兜底
              <p className="flex items-center gap-2 text-xs text-textMuted">
                <Loader2 size={14} className="animate-spin" /> {t('releaseNotes:loading')}
              </p>
            )}
          </div>
        ) : (
          <>
            {/* 手机端：版本多了放不下左侧栏，折成下拉（与桌面共用同一个 selectedVersion） */}
            <div className="shrink-0 border-b border-border px-5 py-3 md:hidden">
              <Select
                fieldSize="sm"
                value={displayVersion}
                onChange={(event) => setSelectedVersion(event.target.value)}
                aria-label={t('releaseNotes:selectVersion')}
                options={entries.map((item) => ({ value: item.version, label: item.version }))}
              />
            </div>

            {/* 桌面端：版本列表常驻，切换成本比每次展开下拉低 */}
            <div className="hidden w-52 shrink-0 overflow-y-auto border-r border-border px-3 py-4 md:block">
              <div className="px-2 pb-1 text-3xs font-medium uppercase tracking-wider text-textMuted">
                {t('releaseNotes:historyLabel')}
              </div>
              <div className="flex flex-col gap-0.5">
                {/* 选中态用平台既有的 .btn-ghost.is-active（品牌淡紫底 + 主色文字，无自叠边框），
                    不另写一套高亮样式——全站的"当前项"都是这一个视觉动作 */}
                <VersionTree
                  nodes={tree}
                  expanded={expanded}
                  onToggle={(version) => setExpanded((prev) => {
                    const next = new Set(prev)
                    if (next.has(version)) next.delete(version)
                    else next.add(version)
                    return next
                  })}
                  selected={displayVersion}
                  onSelect={setSelectedVersion}
                />
              </div>
            </div>

            <div ref={bodyRef} className={`${scrollFadeClass(edges)} min-h-0 flex-1 overflow-y-auto px-5 py-4`}>
              <div className="prose prose-sm dark:prose-invert max-w-none text-textPrimary">
                <MarkdownContent content={normalizeBody(entry?.body || '')} />
              </div>
            </div>
          </>
        )}
      </div>

      {/* 手机全屏时两个按钮整宽纵排（主操作贴底、拇指最容易够到），桌面维持右对齐；
          DialogFooter 没有响应式档位，这里只补布局、不碰它的内边距与安全区 */}
      <DialogFooter className="rounded-b-dialog max-md:rounded-none max-md:flex-col max-md:[&>*]:w-full">
        <Button
          size="sm"
          variant="outline"
          icon={<ExternalLink size={14} />}
          disabled={entries.length === 0}
          onClick={() => window.open(CHANGELOG_URL, '_blank', 'noopener,noreferrer')}
        >
          {t('releaseNotes:changelog')}
        </Button>
        <Button size="sm" onClick={close}>
          {t('releaseNotes:acknowledge')}
        </Button>
      </DialogFooter>
    </Modal>
  )
}
