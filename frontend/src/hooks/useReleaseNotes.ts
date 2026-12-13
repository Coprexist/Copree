/**
 * 更新说明（release notes）数据：/api/system/release-notes，仅管理员。
 *
 * 为什么「弹不弹」不由前端算：版本比较的唯一判据是
 * app/utils/pure/version.py::compare_versions。前端再写一遍就是第二套规则，
 * 两边一旦对「1.0.0-preview 与 1.0.0-preview.1 谁新」的理解不一致，就会出现
 * 「该弹的不弹」或「不该弹的天天弹」。后端把 pending 直接给出来，前端只负责展示。
 *
 * 为什么不做本地已读：已读是用户级、跨设备的状态（users.release_notes_seen_version）。
 * 浏览器里再存一份只会出现「这台机器看过了、另一台还弹」，与「先看的人不影响别人」冲突。
 *
 * 为什么失败静默：这是展示性功能。拿不到说明时不能弹错误、不能拦任何主流程——
 * 管理员来这里是为了处理正事，不是来看一个次要接口的脸色。
 */
import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'

export interface ReleaseNotesEntry {
  version: string
  /** YYYY-MM-DD，展示用 */
  date: string
  /** stable / preview */
  channel: string
  title: string
  /** 去掉 front matter 的 markdown 正文 */
  body: string
}

/** 版本层级树：父级收起小级（1.0.0-preview 下挂 preview.1…N），由后端按版本号前缀合并 */
export interface ReleaseNotesNode {
  version: string
  /** 该层自己有更新说明时非空；纯分组节点为 null */
  entry: ReleaseNotesEntry | null
  children: ReleaseNotesNode[]
}

export interface ReleaseNotesPending {
  /** 上次运行时的版本；首次安装为空，因此后端不会给 pending */
  from: string
  /** 当前版本，即弹窗要展示的那一版 */
  to: string
}

export interface ReleaseNotesData {
  current: string
  /** 该管理员看过的最后一个版本 */
  seen: string | null
  pending: ReleaseNotesPending | null
  /** 从新到旧 */
  entries: ReleaseNotesEntry[]
  /** 按版本层级合并后的树；小级折叠在父级底下 */
  tree: ReleaseNotesNode[]
}

let cache: ReleaseNotesData | null = null
let inflight: Promise<ReleaseNotesData | null> | null = null
let lastFailed = false
const listeners = new Set<() => void>()

function emit() {
  listeners.forEach((fn) => fn())
}

/**
 * 形状校验：接口回了个半截对象时按「没有说明」处理。
 * 弹窗要解构 entries/body，拿着 undefined 进去就是整页白屏——宁可这次不弹。
 */
function normalize(raw: unknown): ReleaseNotesData | null {
  if (!raw || typeof raw !== 'object') return null
  const data = raw as Partial<ReleaseNotesData>
  if (typeof data.current !== 'string' || !Array.isArray(data.entries)) return null

  const entries: ReleaseNotesEntry[] = []
  for (const item of data.entries) {
    if (!item || typeof item !== 'object') continue
    const entry = item as Partial<ReleaseNotesEntry>
    if (typeof entry.version !== 'string' || typeof entry.body !== 'string') continue
    entries.push({
      version: entry.version,
      date: typeof entry.date === 'string' ? entry.date : '',
      channel: typeof entry.channel === 'string' ? entry.channel : '',
      title: typeof entry.title === 'string' ? entry.title : '',
      body: entry.body,
    })
  }

  const pending = data.pending && typeof data.pending.from === 'string' && typeof data.pending.to === 'string'
    ? { from: data.pending.from, to: data.pending.to }
    : null

  return {
    current: data.current,
    seen: typeof data.seen === 'string' ? data.seen : null,
    pending,
    entries,
    tree: parseTree(data.tree),
  }
}

/** 树是展示层结构，「拿不到就退回平铺」比让整页白屏划算——弹窗靠 entries 仍能工作 */
function parseTree(raw: unknown): ReleaseNotesNode[] {
  if (!Array.isArray(raw)) return []
  const nodes: ReleaseNotesNode[] = []
  for (const item of raw) {
    if (!item || typeof item !== 'object') continue
    const node = item as Partial<ReleaseNotesNode>
    if (typeof node.version !== 'string') continue
    const entry = node.entry && typeof node.entry === 'object' && typeof node.entry.body === 'string'
      ? node.entry as ReleaseNotesEntry
      : null
    nodes.push({ version: node.version, entry, children: parseTree(node.children) })
  }
  return nodes
}

async function load(): Promise<ReleaseNotesData | null> {
  if (inflight) return inflight
  inflight = (async () => {
    try {
      const raw = await api.get<unknown>('/system/release-notes')
      const data = normalize(raw)
      if (data) cache = data
      lastFailed = !data
      emit()
      return data
    } catch {
      // 401/404/网络错误一律当「这次拿不到」：不重试、不报错，下次进管理台再试
      lastFailed = true
      emit()
      return null
    } finally {
      inflight = null
    }
  })()
  return inflight
}

export function useReleaseNotes(enabled = true) {
  const [data, setData] = useState<ReleaseNotesData | null>(cache)
  const [loading, setLoading] = useState(false)
  const [failed, setFailed] = useState(false)

  // 模块级缓存 + 订阅：管理台外壳与「版本与更新」卡片各挂一个实例，只共享同一份数据
  useEffect(() => {
    const fn = () => setData(cache)
    listeners.add(fn)
    return () => { listeners.delete(fn) }
  }, [])

  useEffect(() => {
    if (!enabled) return
    let alive = true
    setLoading(true)
    load().then(() => {
      if (!alive) return
      setLoading(false)
      setFailed(lastFailed)
    })
    return () => { alive = false }
  }, [enabled])

  const refresh = useCallback(async () => {
    setLoading(true)
    await load()
    setLoading(false)
    setFailed(lastFailed)
  }, [])

  return { data, loading, failed, refresh }
}

/**
 * 记「已读过这一版」。版本号必须是当前版本（水位），不是弹窗里正被切到看的旧版——
 * 已读的语义是「看到哪一版了」，切回去翻历史不该把水位往回拨。
 */
export async function markReleaseNotesSeen(version: string): Promise<void> {
  // 先乐观更新本地：弹窗关掉后同一会话内不该因为一次异步失败又弹回来。
  // 后端若没写成，下次进管理台重新拉取时 pending 仍在——再弹一次是可接受的降级。
  if (cache && cache.seen !== version) {
    cache = { ...cache, seen: version, pending: null }
    emit()
  }
  try {
    await api.post('/system/release-notes/seen', { version })
  } catch {
    // 静默：已读写入失败最多导致下次再弹一次，不值得打断当前操作
  }
}
