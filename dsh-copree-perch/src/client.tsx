// SPDX-License-Identifier: MIT
/**
 * 栖木的浏览器半侧。
 *
 * 三个入口，一个数据源（宿主侧的 `/copree-perch/instances` 与各实例的 `/status`、`/config`）：
 *
 * - **设置页「栖木」分区**：配置落点，也在这里切换「入口方式」；
 * - **侧栏底部按钮 + 浮层**（入口 = 浮层）；
 * - **右栏常驻 tab**（入口 = 右栏）。
 *
 * 后两个是**二选一**：同一时刻只挂一个，否则用户会同时看见按钮和 tab，两处都能开，
 * 还得猜哪个才是「真的」。偏好存在浏览器本地，改完刷新页面即生效——不用重启
 * dsh-web：宿主进程根本不参与这件事，刷新等于让插件重新执行一次注册。
 *
 * 浏览器不碰令牌，也不直接访问 Copree 平台：所有数据都经宿主半侧的路由转一手。
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
// 样式是 CSS modules：类名在构建期加上内容 hash，注入由模块自己完成
// （scripts/css-modules.mjs + src/css-inject.ts，与官方客户端插件同一套约定）
import styles from './panel.module.css'
import { apiJson } from './client-http.ts'
import AddInstanceForm from './client-add-instance.tsx'
import { useElementWidth } from './use-element-width.ts'
import { SESSION_LIST_UNAVAILABLE } from './copy.ts'

/** 平台 AI 详情页角色卡的两栏断点：卡宽 ≥ 648 才并排（与 AgentDetailPage 同一个数）。 */
const CARD_TWO_COLUMN_MIN = 648

const TITLE = '栖木'
/** 构建标记：面板上直接看得到，用来确认浏览器加载的是不是刚部署的那份代码。 */
const BUILD_TAG = 'v4'
const ENTRY_KEY = 'copree-perch:entry'
const TAB_ID = 'copree-perch-tab'
const TAB_KIND = 'copree-perch'

type Entry = 'overlay' | 'right-tab'

function readEntry(): Entry {
  try {
    return globalThis.localStorage?.getItem(ENTRY_KEY) === 'right-tab' ? 'right-tab' : 'overlay'
  } catch {
    return 'overlay'
  }
}

function writeEntry(entry: Entry): void {
  try {
    globalThis.localStorage?.setItem(ENTRY_KEY, entry)
  } catch {
    /* 隐私模式/禁用存储：偏好不落，本次会话的注册不受影响 */
  }
}

interface InstanceRecord {
  key: string
  dataDir: string
  statusPath: string
  configPath: string
  agentName?: string
  agentId?: number
  landing: string
  memory: string
  sessionId: string
}

interface FrameRow {
  ref: string
  sessionId: string
  status: string
  lastSeq?: number
}

interface Snapshot {
  /** 平台地址：头像是站内相对路径，拼上它才能在 DSH 页面里加载 */
  baseUrl?: string
  landing: string
  memory: string
  cursor: number
  eventsProcessed: number
  toolCount: number
  frames: FrameRow[]
  agentId?: number
  agentName?: string
  agentAvatarUrl?: string
  agentState?: string
  agentUserId?: number
  agentGroups?: { id: number; name: string }[]
  endpointId?: number
  /** 当前生效的会话：单会话落点下宿主真正在用的那一条（空 = 新建）。 */
  sessionId?: string
  lastError?: string
  lastEvent?: string
}

// ── 本地记忆：上次看到的快照 ──
//
// 打开面板先用手里的这份铺满，再去拉新的（stale-while-revalidate）。收益是两个：
// 首屏不闪空白；平台暂时连不上时，至少还能看到「上次它是什么样」。
// 只存展示用的快照，不存令牌 —— 浏览器本来就不碰令牌（见 client.tsx 头注释）。

const SNAPSHOT_CACHE_KEY = 'copree-perch:snapshots'
const SNAPSHOT_CACHE_VERSION = 1

interface SnapshotCache {
  v: number
  at: string
  snapshots: Record<string, Snapshot>
}

function readSnapshotCache(): Record<string, Snapshot> {
  try {
    const raw = globalThis.localStorage?.getItem(SNAPSHOT_CACHE_KEY)
    if (raw === null || raw === undefined) return {}
    const parsed = JSON.parse(raw) as Partial<SnapshotCache>
    if (parsed.v !== SNAPSHOT_CACHE_VERSION || parsed.snapshots === undefined) return {}
    const out: Record<string, Snapshot> = {}
    for (const [key, value] of Object.entries(parsed.snapshots)) {
      if (value !== null && typeof value === 'object') out[key] = value
    }
    return out
  } catch {
    // 存坏了或被禁用：当作没有缓存，不影响功能
    return {}
  }
}

function writeSnapshotCache(snapshots: Record<string, Snapshot>): void {
  try {
    const payload: SnapshotCache = {
      v: SNAPSHOT_CACHE_VERSION,
      at: new Date().toISOString(),
      snapshots,
    }
    globalThis.localStorage?.setItem(SNAPSHOT_CACHE_KEY, JSON.stringify(payload))
  } catch {
    // 配额满 / 隐私模式：缓存只是加速，写不进去就算了
  }
}

// ── 本地记忆：实例台账 ──
//
// 只缓存 snapshots 是不够的：首屏 instances 为空时面板会先画「0 只 AI / 还没有已接入的 AI」，
// 等请求回来再换成列表 —— 每次打开都闪一下空态。台账也存一份，先铺满再刷新。

const INSTANCES_CACHE_KEY = 'copree-perch:instances'
const INSTANCES_CACHE_VERSION = 1

function readInstancesCache(): InstanceRecord[] {
  try {
    const raw = globalThis.localStorage?.getItem(INSTANCES_CACHE_KEY)
    if (raw === null || raw === undefined) return []
    const parsed = JSON.parse(raw) as { v?: unknown; instances?: unknown }
    if (parsed.v !== INSTANCES_CACHE_VERSION || !Array.isArray(parsed.instances)) return []
    return parsed.instances.filter((item): item is InstanceRecord => (
      item !== null && typeof item === 'object'
      && typeof (item as { key?: unknown }).key === 'string'
      && typeof (item as { statusPath?: unknown }).statusPath === 'string'
    ))
  } catch {
    // 存坏了或被禁用：当作没有缓存
    return []
  }
}

function writeInstancesCache(instances: InstanceRecord[]): void {
  try {
    globalThis.localStorage?.setItem(
      INSTANCES_CACHE_KEY,
      JSON.stringify({ v: INSTANCES_CACHE_VERSION, instances }),
    )
  } catch {
    // 配额满 / 隐私模式：缓存只是加速，写不进去就算了
  }
}

function useInstances() {
  const [instances, setInstances] = useState<InstanceRecord[]>(readInstancesCache)
  const [snapshots, setSnapshots] = useState<Record<string, Snapshot>>(readSnapshotCache)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  // 至少成功拉过一次：没拉过时不能把「还没读到」当成「一只都没有」
  const [loaded, setLoaded] = useState(false)

  const reload = useCallback(async () => {
    setBusy(true)
    try {
      const list = await apiJson<{ instances: InstanceRecord[] }>('/copree-perch/instances')
      setInstances(list.instances)
      // 拿到就落盘（不等 effect）：下一次打开面板时缓存一定是最新的，
      // effect 只在 state 被别处改过时兜底
      writeInstancesCache(list.instances)
      const pairs = await Promise.all(list.instances.map(async (inst) => {
        try {
          const payload = await apiJson<{ snapshot: Snapshot }>(inst.statusPath)
          return [inst.key, payload.snapshot] as const
        } catch {
          return undefined
        }
      }))
      const fresh = Object.fromEntries(pairs.filter((pair) => pair !== undefined))
      setSnapshots((previous) => {
        // 纯合并：拉失败的那个实例保留上次的值（抹掉旧数据比显示旧数据更糟），
        // 已经不在台账里的实例连缓存一起清掉。写缓存放在 effect 里，updater 只算值。
        const next: Record<string, Snapshot> = { ...previous, ...fresh }
        const alive = new Set(list.instances.map((inst) => inst.key))
        for (const key of Object.keys(next)) {
          if (!alive.has(key)) delete next[key]
        }
        return next
      })
      setError(null)
      setLoaded(true)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    } finally {
      setBusy(false)
    }
  }, [])

  useEffect(() => { void reload() }, [reload])
  // 缓存写入放在这里：state updater 必须是纯函数，写 localStorage 不是
  useEffect(() => { writeSnapshotCache(snapshots) }, [snapshots])
  return { instances, snapshots, error, busy, loaded, reload }
}

// ── 小部件 ──

// ── 会话列表：从 DSH 现有会话里挑一条 ──
//
// 数据源是宿主的 /copree-perch/sessions（与 Copree 侧那块「DSH 会话」同一个来源），
// 只回展示用字段。列表缓存进 localStorage：面板重开先铺上次的结果，再去拉新的。

interface SessionOption {
  sessionId: string
  title: string
  cwd?: string
  /** 毫秒时间戳；0 = 宿主没给。 */
  updatedAt: number
  running?: boolean
}

const SESSION_LIST_KEY = 'copree-perch:session-list'

function readSessionListCache(): SessionOption[] {
  try {
    const raw = globalThis.localStorage?.getItem(SESSION_LIST_KEY)
    if (raw === null || raw === undefined) return []
    const parsed = JSON.parse(raw) as unknown
    if (!Array.isArray(parsed)) return []
    const out: SessionOption[] = []
    for (const item of parsed) {
      if (item === null || typeof item !== 'object') continue
      const record = item as Record<string, unknown>
      if (typeof record.sessionId !== 'string' || record.sessionId === '') continue
      out.push({
        sessionId: record.sessionId,
        title: typeof record.title === 'string' ? record.title : '',
        ...(typeof record.cwd === 'string' ? { cwd: record.cwd } : {}),
        updatedAt: typeof record.updatedAt === 'number' ? record.updatedAt : 0,
        running: record.running === true,
      })
    }
    return out
  } catch {
    return []
  }
}

function writeSessionListCache(sessions: SessionOption[]): void {
  try {
    globalThis.localStorage?.setItem(SESSION_LIST_KEY, JSON.stringify(sessions))
  } catch {
    // 配额满 / 隐私模式：列表只是加速，拉不到就算了
  }
}

/** DSH 的会话时间是毫秒量纲；万一某个版本给的是秒，按数量级兜一下。 */
function timeOf(ms: number): number {
  return ms > 0 && ms < 1e12 ? ms * 1000 : ms
}

/** 会话更新时间的人话：刚刚 / N 分钟前 / N 小时前 / N 天前 / 日期。 */
function relativeTime(ms: number): string {
  const stamp = timeOf(ms)
  if (stamp <= 0) return ''
  const diff = Date.now() - stamp
  if (diff < 60_000) return '刚刚'
  if (diff < 3_600_000) return Math.floor(diff / 60_000) + ' 分钟前'
  if (diff < 86_400_000) return Math.floor(diff / 3_600_000) + ' 小时前'
  if (diff < 7 * 86_400_000) return Math.floor(diff / 86_400_000) + ' 天前'
  const date = new Date(stamp)
  const pad = (value: number) => String(value).padStart(2, '0')
  return date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' + pad(date.getDate())
}

function useSessionList(enabled: boolean) {
  const [sessions, setSessions] = useState<SessionOption[]>(readSessionListCache)
  const [loading, setLoading] = useState(false)
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const reload = useCallback(async () => {
    if (!enabled) return
    setLoading(true)
    try {
      const payload = await apiJson<{ sessions?: SessionOption[] }>('/copree-perch/sessions')
      const items = Array.isArray(payload.sessions) ? payload.sessions : []
      setSessions(items)
      writeSessionListCache(items)
      setError(null)
    } catch (reason) {
      // 老版本宿主没有这个端点：说清楚怎么恢复，手填 id 仍然可用
      const message = reason instanceof Error ? reason.message : String(reason)
      setError(
        message === 'Not Found' || message === 'HTTP 404'
          ? SESSION_LIST_UNAVAILABLE
          : message,
      )
    } finally {
      setLoading(false)
      setLoaded(true)
    }
  }, [enabled])

  useEffect(() => { void reload() }, [reload])
  return { sessions, loading, loaded, error, reload }
}

const STATE_LABEL: Record<string, string> = {
  active: '在线',
  dnd: '勿扰',
  inactive: '离线',
  blocked: '封禁',
}

// 落点与帧的说话方式：面板里一律用人话，代码与协议里仍是 per-frame / single 与
// group:<id> 那一套。两个哨兵与 types.ts 的 SINGLE_FRAME_KEY / AI_FRAME_KEY 同值。

const SINGLE_REF = '*'
const AI_REF = '@ai'

/** 落点名称的唯一定义：选项标题与摘要行都读它，避免两处各写一遍。 */
const LANDING_LABEL: Record<string, string> = {
  'per-frame': '每帧一个会话',
  single: '所有帧共用一个会话',
}

/** 帧状态只有三种（idle / running / error），照抄宿主侧状态机，不另造词。 */
const FRAME_STATUS_LABEL: Record<string, string> = {
  idle: '空闲',
  running: '投递中',
  error: '出错',
}

/** 帧指针 → 人话：群聊 91 / 私聊 / AI 级 / 全部帧。指针本身仍是路由键，不改。 */
function frameName(ref: string): string {
  if (ref === SINGLE_REF) return '全部帧'
  if (ref === AI_REF) return 'AI 级'
  if (ref.startsWith('group:')) return '群聊 ' + ref.slice('group:'.length)
  if (ref.startsWith('dm:')) return '私聊'
  return ref
}

// ── 本地记忆：面板改过的会话 id ──
//
// 新版宿主的快照会回传 sessionId（权威）；连的是旧版宿主时快照里没有这个字段，
// 用面板自己记的这份兜底，免得「保存完再打开又变回旧值」。按实例 key 存，很小。

const SESSION_CACHE_KEY = 'copree-perch:sessions'

function readSessionCache(): Record<string, string> {
  try {
    const raw = globalThis.localStorage?.getItem(SESSION_CACHE_KEY)
    if (raw === null || raw === undefined) return {}
    const parsed = JSON.parse(raw) as unknown
    if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) return {}
    const out: Record<string, string> = {}
    for (const [key, value] of Object.entries(parsed as Record<string, unknown>)) {
      if (typeof value === 'string') out[key] = value
    }
    return out
  } catch {
    return {}
  }
}

function writeSessionCache(key: string, sessionId: string): void {
  try {
    const next = { ...readSessionCache(), [key]: sessionId }
    globalThis.localStorage?.setItem(SESSION_CACHE_KEY, JSON.stringify(next))
  } catch {
    // 配额满 / 隐私模式：只是下次打开显示旧值，不影响功能
  }
}

/**
 * 头像地址：平台回的是站内相对路径（/api/fs/download-avatar/xxx.png）。
 *
 * 不能把它拼成「baseUrl + url」直接用：baseUrl 是后端地址（如 :5228），而
 * `/api/fs/...` 是前端 nginx 的前缀，直连后端是 404；更糟的是 <img> 发的是相对
 * 路径时，在 DSH 页面里会落到 3080 自己的 `/api`，拿一个 401 然后被记进坏地址表
 * ——这正是「换了头像面板不生效」的真因。
 *
 * 所以走宿主代理：浏览器只跟 DSH 同源，平台地址与令牌都留在宿主进程里。
 */
function avatarSrc(snapshot: Snapshot | undefined, key: string): string | undefined {
  const url = snapshot?.agentAvatarUrl
  if (url === undefined || url === '') return undefined
  // 平台文件（相对路径或宿主规范化后的绝对地址）一律走代理：
  // 只看 /download-avatar/ 这一段，不因它是绝对地址就直连——外站图才原样返回。
  const marker = '/download-avatar/'
  const at = url.indexOf(marker)
  if (at < 0) return url
  const filename = url.slice(at + marker.length)
  if (!/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(filename)) return url
  return `/${key}/avatar?file=${encodeURIComponent(filename)}`
}

/** 没有头像时显示平台那个机器人图标（42% 尺寸），而不是名字首字。 */
function BotIcon() {
  return (
    <svg
      className={styles.botIcon}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d="M12 8V4H8" />
      <rect width="16" height="12" x="4" y="8" rx="2" />
      <path d="M2 14h2" />
      <path d="M20 14h2" />
      <path d="M15 13v2" />
      <path d="M9 13v2" />
    </svg>
  )
}

function BackIcon() {
  return (
    <svg width={18} height={18} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="m12 19-7-7 7-7" />
      <path d="M19 12H5" />
    </svg>
  )
}

function ChevronIcon() {
  return (
    <svg className={styles.chevron} width={16} height={16} viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="m9 18 6-6-6-6" />
    </svg>
  )
}

// ── 本地记忆：坏掉的头像地址 ──
//
// 平台换过头像、或某个 AI 本来就没有头像时，缓存里的旧地址会 404。记住它，
// 下次打开面板直接不请求 —— 否则每次都要先失败一次，再退回机器人图标。

const BAD_AVATAR_KEY = 'copree-perch:bad-avatars'
let badAvatars: Set<string> | undefined

function readBadAvatars(): Set<string> {
  if (badAvatars !== undefined) return badAvatars
  try {
    const raw = globalThis.localStorage?.getItem(BAD_AVATAR_KEY)
    const parsed = raw === null || raw === undefined ? [] : JSON.parse(raw) as unknown
    // 同源代理地址在宿主重启期间可能短暂失败；这类地址不进入持久黑名单，
    // 否则宿主恢复后同一地址会被永久跳过，头像始终显示为占位图标。
    badAvatars = new Set(
      Array.isArray(parsed)
        ? parsed.filter((item): item is string => typeof item === 'string' && !item.startsWith('/'))
        : [],
    )
  } catch {
    badAvatars = new Set()
  }
  return badAvatars
}

function saveBadAvatars(): void {
  if (badAvatars === undefined) return
  try {
    // 只留最近 50 条：头像地址会随图片更新而变，旧的不必永久记着
    const items = [...badAvatars].slice(-50)
    globalThis.localStorage?.setItem(BAD_AVATAR_KEY, JSON.stringify(items))
  } catch {
    // 配额满 / 隐私模式：只是少一次失败重试，不影响显示
  }
}

function isBadAvatar(url: string | undefined): boolean {
  return url !== undefined && url !== '' && readBadAvatars().has(url)
}

function markBadAvatar(url: string | undefined): void {
  if (url === undefined || url === '') return
  // 只持久化外站头像的失败；同源头像失败在下次加载时重新请求。
  if (url.startsWith('/')) return
  readBadAvatars().add(url)
  saveBadAvatars()
}

function clearBadAvatar(url: string | undefined): void {
  if (url === undefined || url === '' || badAvatars === undefined) return
  if (badAvatars.delete(url)) saveBadAvatars()
}

/**
/**
 * 头像：与平台角色卡同一个处理 —— 有图就 object-cover 填满，没图（或图挂了）回机器人图标。
 *
 * 图片在 onLoad 之前一直透明：缓存里的头像地址可能已经失效（AI 换了图、平台地址变了），
 * 先渲染 <img> 会把浏览器那个「碎掉的图片」图标露出来一瞬，再被 onError 换掉。机器人图标
 * 始终垫在底下，图片加载成功才浮上来 —— 失败与加载中都只看见图标。
 */
function Avatar({ name, url, size = 'md' }: { name: string; url?: string; size?: 'md' | 'sm' }) {
  // 已知坏地址：直接不请求（否则每次打开都要先失败一次）
  const [broken, setBroken] = useState(() => isBadAvatar(url))
  const [ready, setReady] = useState(false)
  useEffect(() => {
    setBroken(isBadAvatar(url))
    setReady(false)
  }, [url])
  const show = url !== undefined && url !== '' && !broken
  return (
    <span className={size === 'sm' ? styles.itemAvatar : styles.avatar} title={name}>
      {/* 只当图片没出来时才垫机器人：图加载成功后必须撤掉，否则带透明像素的头像
          会把底下的机器人透出来（用户上传透明 PNG 时实测到） */}
      {!(show && ready) && <BotIcon />}
      {show
        ? (
          <img
            className={styles.avatarImg + (ready ? '' : ' ' + styles.avatarImgPending)}
            src={url}
            alt=""
            onLoad={() => { clearBadAvatar(url); setReady(true) }}
            onError={() => { markBadAvatar(url); setBroken(true) }}
          />
        )
        : null}
    </span>
  )
}

/** 状态挂牌：与平台 AI 卡同一套文案与配色（mint / rose / muted / accent）。 */
function badgeOf(snapshot?: Snapshot, busy = false): { cls: string; label: string } {
  if (snapshot?.lastError !== undefined) return { cls: styles.badgeRose, label: '最近出错' }
  if (snapshot === undefined) return { cls: styles.badgeMuted, label: busy ? '连接中' : '未连上' }
  const state = snapshot.agentState ?? 'active'
  const label = STATE_LABEL[state] ?? state
  if (state === 'dnd') return { cls: styles.badgeRose, label }
  if (state === 'blocked') return { cls: styles.badgeAccent, label }
  if (state === 'inactive') return { cls: styles.badgeMuted, label }
  return { cls: styles.badgeMint, label }
}

/** 高级卡外壳：与平台 TintedCard(deep) 同构——线、洗、两栏内容壳。 */
/**
 * 高级卡外壳，与平台 TintedCard(deep) 同构：4px 顶线 + 盖在内容之上的同一条渐变洗。
 *
 * 结构照平台角色卡：`body` 是「身份区 + 信息区」那两栏，`foot` 是跨栏的底段
 * （落点控件与帧）。两栏还是竖排由调用方按实测宽度决定（`stacked`）。
 */
function TintedBox({ stacked, body, foot, rootRef }: {
  stacked: boolean
  body: ReactNode
  foot?: ReactNode
  rootRef?: (node: HTMLDivElement | null) => void
}) {
  return (
    <div className={styles.cardWrap}>
      <div ref={rootRef} className={styles.card}>
        <div className={styles.tintLine} aria-hidden />
        <div className={styles.tintWash} aria-hidden />
        <div className={styles.cardRow + (stacked ? '' : ' ' + styles.row)}>{body}</div>
        {foot === undefined ? null : <div className={styles.prompt}>{foot}</div>}
      </div>
    </div>
  )
}

const STAT_TONE = {
  primary: styles.stat + ' ' + styles.statPrimary,
  mint: styles.stat + ' ' + styles.statMint,
  accent: styles.stat + ' ' + styles.statAccent,
} as const

function Stat({ tone, label, icon, value }: {
  tone: keyof typeof STAT_TONE; label: string; icon: ReactNode; value: string | number
}) {
  return (
    <div className={STAT_TONE[tone]}>
      <div className={styles.statHead}>{icon}{label}</div>
      <div className={styles.statValue}>{value}</div>
    </div>
  )
}

const ICON_ATTR = {
  width: 12, height: 12, viewBox: '0 0 24 24', fill: 'none',
  stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round', strokeLinejoin: 'round',
  'aria-hidden': true,
} as const

/** 三个指标格的小图标：与平台 CardStat 同一档（12px 线性图标，跟着格子色走）。 */
function IconStack() {
  return (
    <svg {...ICON_ATTR}>
      <path d="m12 2 10 5-10 5L2 7l10-5Z" />
      <path d="m2 17 10 5 10-5" />
      <path d="m2 12 10 5 10-5" />
    </svg>
  )
}

function IconMessage() {
  return (
    <svg {...ICON_ATTR}>
      <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
    </svg>
  )
}

function IconWrench() {
  return (
    <svg {...ICON_ATTR}>
      <path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z" />
    </svg>
  )
}
function InstanceCard({
  inst, snapshot, busy, onSaved, onRemoved,
}: {
  inst: InstanceRecord; snapshot?: Snapshot; busy: boolean
  onSaved: () => void; onRemoved: () => void
}) {
  // 两栏/竖排与平台同一条判据：量卡片自己的宽度，≥648 才并排。
  // 不用 container query —— 它在浮层里会反复触发布局测量，真机上掉帧。
  const [cardRef, cardWidth] = useElementWidth()
  const stacked = cardWidth > 0 ? cardWidth < CARD_TWO_COLUMN_MIN : false

  // 生效值：宿主快照优先（新版回传 sessionId），其次面板自己记的，最后台账。
  // 台账是启动时写的，只当最后的兜底 —— 它不知道面板后来改过什么。
  const currentLanding = snapshot?.landing ?? inst.landing
  const currentSessionId = snapshot?.sessionId ?? readSessionCache()[inst.key] ?? inst.sessionId ?? ''

  const [landing, setLanding] = useState(currentLanding)
  const [sessionId, setSessionId] = useState(currentSessionId)
  const [source, setSource] = useState<'new' | 'existing'>(currentSessionId === '' ? 'new' : 'existing')
  const [message, setMessage] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [savedFlash, setSavedFlash] = useState(false)
  const [query, setQuery] = useState('')
  // 换头像：点击头像打开面板内的小弹窗，选图后经宿主转发到平台的分片通道
  const [avatarOpen, setAvatarOpen] = useState(false)
  const [avatarFile, setAvatarFile] = useState<File | null>(null)
  const [avatarPreview, setAvatarPreview] = useState<string | null>(null)
  const [avatarBusy, setAvatarBusy] = useState(false)
  const [avatarError, setAvatarError] = useState<string | null>(null)
  const avatarInput = useRef<HTMLInputElement | null>(null)
  const [removeConfirm, setRemoveConfirm] = useState(false)
  const [removeBusy, setRemoveBusy] = useState(false)
  const [removeError, setRemoveError] = useState<string | null>(null)

  // 只在「使用已有会话」展开时去拉列表：别的状态不需要它，也不该多发一次请求
  const { sessions, loading, loaded, error } = useSessionList(landing === 'single' && source === 'existing')
  const keyword = query.trim().toLowerCase()
  const ranked = sessions
    .filter((option) => keyword === ''
      || (option.title + ' ' + option.sessionId).toLowerCase().includes(keyword))
    .sort((a, b) => timeOf(b.updatedAt) - timeOf(a.updatedAt))
  // 列表最多铺 12 行：面板窄，再多就得滚着找，搜索框比长列表好用
  const visibleSessions = ranked.slice(0, 12)
  const sessionInputId = 'perch-session-' + inst.key.replace(/[^a-zA-Z0-9_-]/g, '-')

  // 保存后 reload（或别处改了配置）：表单同步回生效值，不在本地留一个假脏。
  useEffect(() => {
    setLanding(currentLanding)
    setSessionId(currentSessionId)
    setSource(currentSessionId === '' ? 'new' : 'existing')
  }, [currentLanding, currentSessionId])


  // 选图：本地先出预览（objectURL），关闭或换图时回收，别漏水
  const pickAvatar = (file: File | null) => {
    if (avatarPreview !== null) URL.revokeObjectURL(avatarPreview)
    setAvatarFile(file)
    setAvatarPreview(file === null ? null : URL.createObjectURL(file))
    setAvatarError(null)
  }
  const closeAvatar = () => {
    if (avatarBusy) return
    pickAvatar(null)
    setAvatarOpen(false)
  }
  useEffect(() => () => {
    if (avatarPreview !== null) URL.revokeObjectURL(avatarPreview)
  }, [avatarPreview])

  // 移除接入：先确认，再由宿主停止循环并移除台账；本地游标、帧表与会话保留
  const removeInstance = async () => {
    if (removeBusy) return
    setRemoveBusy(true)
    setRemoveError(null)
    try {
      await apiJson<{ ok: boolean }>('/copree-perch/instances', {
        method: 'DELETE',
        body: JSON.stringify({ key: inst.key }),
      })
      onRemoved()
    } catch (reason) {
      setRemoveError(reason instanceof Error ? reason.message : String(reason))
    } finally {
      setRemoveBusy(false)
    }
  }

  // 上传：字节交给宿主，宿主带令牌走平台的分片通道并认领成头像；失败把平台原因原样显示
  const uploadAvatar = async () => {
    if (avatarFile === null || avatarBusy) return
    setAvatarBusy(true)
    setAvatarError(null)
    try {
      const response = await fetch(inst.statusPath.replace(/\/status$/, '/avatar'), {
        method: 'POST',
        headers: {
          'content-type': avatarFile.type || 'image/png',
          accept: 'application/json',
        },
        body: avatarFile,
      })
      let reason = ''
      try {
        const body = await response.json() as { ok?: boolean; reason?: string }
        reason = body.reason ?? ''
      } catch { /* 非 JSON 错误体：用状态码 */ }
      if (!response.ok) throw new Error(reason || ('HTTP ' + response.status))
      pickAvatar(null)
      setAvatarOpen(false)
      onSaved()
    } catch (error) {
      setAvatarError(error instanceof Error ? error.message : String(error))
    } finally {
      setAvatarBusy(false)
    }
  }
  // 「已保存」只是两秒的确认，不是持久状态：超时回到「保存」。
  useEffect(() => {
    if (!savedFlash) return
    const timer = setTimeout(() => { setSavedFlash(false) }, 2000)
    return () => { clearTimeout(timer) }
  }, [savedFlash])

  // 落点只有两档；「会话来源」是单会话落点下的细节，不是第三档。
  // 选「使用已有会话」却没填 id 时语义上等于新建 —— 但用户以为接上了旧会话，
  // 所以这里直接拦住，不拿空串去保存。
  const wantsExisting = landing === 'single' && source === 'existing'
  const wantedSessionId = wantsExisting ? sessionId.trim() : ''
  const invalid = wantsExisting && wantedSessionId === '' ? '填会话 id，或选「新建会话」' : null
  const dirty = landing !== currentLanding || wantedSessionId !== currentSessionId
  const canSave = !saving && dirty && invalid === null

  const save = async () => {
    if (!canSave) return
    setSaving(true)
    setMessage(null)
    setNotice(null)
    try {
      const result = await apiJson<{ snapshot?: Snapshot; warnings?: string[] }>(inst.configPath, {
        method: 'POST',
        body: JSON.stringify({ landing, sessionId: wantedSessionId }),
      })
      // 切换到新会话后，宿主返回实际新建的会话 id；不能用请求中的空串覆盖缓存。
      const actual = result.snapshot?.sessionId ?? wantedSessionId
      writeSessionCache(inst.key, actual)
      setSavedFlash(true)
      if (result.warnings !== undefined && result.warnings.length > 0) {
        setNotice(result.warnings.join(' '))
      }
      onSaved()
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : String(reason))
    } finally {
      setSaving(false)
    }
  }

  const frames = snapshot?.frames ?? []
  const name = snapshot?.agentName ?? inst.agentName ?? inst.key
  const groups = snapshot?.agentGroups ?? []
  const agentId = snapshot?.agentId ?? inst.agentId
  const badge = badgeOf(snapshot, busy)

  // 身份区：头像 → 状态挂牌 → 名字 → 键，四行居中（与 AI 详情页角色卡同一顺序）
  const identity = (
    <div className={styles.identity}>
      <button
        type="button"
        className={styles.avatarButton}
        title="更换头像"
        onClick={() => { setAvatarOpen(true) }}
      >
        <Avatar name={name} url={avatarSrc(snapshot, inst.key)} />
        <span className={styles.avatarHint}>更换</span>
      </button>
      <div className={styles.badgeWrap}>
        <span className={styles.badge + ' ' + badge.cls}>{badge.label}</span>
      </div>
      <div className={styles.name}>{name}</div>
      <div className={styles.status} title="这份外驻配置的标识，决定数据目录与日志前缀">
        <span className={styles.statusHint}>标识：</span>
        {inst.key}
      </div>
    </div>
  )

  const landingText = (LANDING_LABEL[currentLanding] ?? currentLanding)
    + (currentLanding === 'single' && currentSessionId === '' ? '（新建）' : '')

  // 信息区：三格指标 → 落点摘要（平台「简介」位）→ 身份小字（平台「创建于」位）
  const overview = (
    <div className={styles.main}>
      <div className={styles.stats}>
        <Stat tone="primary" icon={<IconStack />} label="游标" value={snapshot?.cursor ?? '—'} />
        <Stat tone="mint" icon={<IconMessage />} label="已处理" value={snapshot?.eventsProcessed ?? '—'} />
        <Stat tone="accent" icon={<IconWrench />} label="工具" value={snapshot?.toolCount ?? '—'} />
      </div>

      {/* 平台这里是「简介」：小标签 + 正文。我们放当前落点的说明 */}
      <div className={styles.section}>
        <div className={styles.label}>落点</div>
        <div className={styles.body}>{landingText}</div>
      </div>

      {/* 平台这里是「创建于 …」那行小字：身份与规模挤在一行 */}
      <div className={styles.meta}>
        {agentId === undefined ? 'AI 身份未知' : 'AI #' + agentId}
        {snapshot?.agentUserId === undefined ? '' : ' · 群内 id ' + snapshot.agentUserId}
        {snapshot?.endpointId === undefined ? '' : ' · 外驻 #' + snapshot.endpointId}
        {' · 帧 ' + frames.length}
      </div>

      {groups.length === 0 ? null : (
        <div className={styles.chips}>
          {groups.map((group) => (
            <span className={styles.chip} key={group.id} title={group.name}>{group.name}</span>
          ))}
        </div>
      )}
    </div>
  )

  // 底段（跨两栏，就是平台「系统提示词」那一格）：两块实底浅面板向下排列 ——
  //   落点（两档 + 单会话下的会话来源两选一 + 保存）
  //   帧（每个帧对应哪条会话）
  const optionClass = (on: boolean) => styles.opt + (on ? ' ' + styles.optOn : '')
  const foot = (
    <>
      <section className={styles.panel}>
        <div className={styles.label}>落点</div>
        <p className={styles.hint}>新事件落到哪条会话。修改后保存，立即生效。</p>
        <div className={styles.opts}>
          <button
            type="button"
            className={optionClass(landing === 'per-frame')}
            onClick={() => { setLanding('per-frame') }}
          >
            <span className={styles.optTitle}>{LANDING_LABEL['per-frame']}</span>
            <span className={styles.optDesc}>群聊、私聊各建一条会话；闹钟、好友申请这类不归属任何帧的事件落到 AI 级会话。</span>
            {currentLanding === 'per-frame' ? <span className={styles.optTag}>生效中</span> : null}
          </button>
          <button
            type="button"
            className={optionClass(landing === 'single')}
            onClick={() => { setLanding('single') }}
          >
            <span className={styles.optTitle}>{LANDING_LABEL.single}</span>
            <span className={styles.optDesc}>所有帧与无帧事件都落到这条会话，上下文集中在一处。</span>
            {currentLanding === 'single' ? <span className={styles.optTag}>生效中</span> : null}
          </button>
        </div>

        {/* 单会话落点下再分两种来源：新建、或接一条已有的。不是第三种落点。 */}
        {landing === 'single'
          ? (
            <div className={styles.subBlock}>
              <div className={styles.fieldLabel}>会话来源</div>
              <div className={styles.opts}>
                <button
                  type="button"
                  className={optionClass(source === 'new')}
                  onClick={() => { setSource('new') }}
                >
                  <span className={styles.optTitle}>新建会话</span>
                  <span className={styles.optDesc}>保存后新建一条会话，并挂入当前会话所属的工作区；当前无会话时按配置创建工作区。沿用当前会话的模式、权限与模型，并写入最近事件摘要。</span>
                </button>
                <button
                  type="button"
                  className={optionClass(source === 'existing')}
                  onClick={() => { setSource('existing') }}
                >
                  <span className={styles.optTitle}>使用已有会话</span>
                  <span className={styles.optDesc}>接入一条已有会话，其内容保持不变。会话须属于已注册工作区，后续新建会话沿用该工作区。模式、权限或模型与当前会话不一致时拒绝切换。</span>
                </button>
              </div>
              {source === 'existing'
                ? (
                  <div className={styles.fieldRow}>
                    <label className={styles.fieldLabel} htmlFor={sessionInputId}>会话 id</label>
                    <input
                      id={sessionInputId}
                      className={styles.field}
                      value={sessionId}
                      placeholder="session-…"
                      spellCheck={false}
                      onChange={(event) => { setSessionId(event.target.value) }}
                    />
                    <span className={styles.hint}>也可从下方列表选择一条 DSH 现有会话。</span>

                    <input
                      className={styles.field + ' ' + styles.search}
                      value={query}
                      placeholder="按标题或会话 id 搜索"
                      spellCheck={false}
                      onChange={(event) => { setQuery(event.target.value) }}
                    />
                    {error === null ? null : <p className={styles.hint}>{error}</p>}
                    {visibleSessions.length === 0
                      ? (
                        <p className={styles.hint}>
                          {loading || !loaded
                            ? '正在读取会话列表…'
                            : (sessions.length === 0 ? '还没有可选的会话。' : '没有匹配的会话。')}
                        </p>
                      )
                      : (
                        <div className={styles.pickList}>
                          {visibleSessions.map((option) => (
                            <button
                              key={option.sessionId}
                              type="button"
                              className={styles.pick + (option.sessionId === sessionId.trim() ? ' ' + styles.pickOn : '')}
                              onClick={() => { setSessionId(option.sessionId) }}
                            >
                              <span className={styles.pickHead}>
                                <span className={styles.pickTitle}>{option.title === '' ? '未命名会话' : option.title}</span>
                                <span className={styles.pickTime}>{relativeTime(option.updatedAt)}</span>
                              </span>
                              <span className={styles.pickId}>{option.sessionId}</span>
                            </button>
                          ))}
                        </div>
                      )}
                    {ranked.length > visibleSessions.length
                      ? <p className={styles.hint}>还有 {ranked.length - visibleSessions.length} 条，搜索可缩小范围。</p>
                      : null}
                  </div>
                )
                : null}
            </div>
          )
          : null}

        <div className={styles.actions}>
          <button
            type="button"
            className={styles.btn + ' ' + styles.btnPrimary}
            disabled={!canSave}
            onClick={() => { void save() }}
          >
            {saving ? '保存中…' : (savedFlash ? '已保存' : '保存')}
          </button>
          {message === null
            ? <span className={styles.note}>{invalid ?? notice ?? '保存后立即生效'}</span>
            : <span className={styles.err}>{message}</span>}
        </div>
        {landing === 'single' ? (
          <p className={styles.hint}>
            切换会话与新建会话沿用当前会话所属的工作区，并迁移模式、权限与模型。DSH 单会话记忆插件按会话保存状态，不随会话迁移；需在原会话单独处理，或在新会话中重新配置。
          </p>
        ) : null}
      </section>

      <section className={styles.panel}>
        <div className={styles.label}>帧</div>
        <p className={styles.hint}>帧 = 一处会来消息的地方（群聊或私聊）。下表是每个帧对应的会话。</p>
        {frames.length === 0
          ? <p className={styles.hint}>还没有帧。收到第一条消息后在此出现。</p>
          : (
            <div className={styles.frames}>
              {frames.map((frame) => (
                <div className={styles.frame} key={frame.ref}>
                  <span className={styles.dot + ' ' + (frame.status === 'error' ? styles.dotErr : styles.dotOn)} />
                  <span className={styles.frameName}>{frameName(frame.ref)}</span>
                  <span className={styles.frameSession} title={frame.sessionId}>{frame.sessionId}</span>
                  <span className={styles.frameStatus}>{FRAME_STATUS_LABEL[frame.status] ?? frame.status}</span>
                </div>
              ))}
            </div>
          )}
      </section>
    </>
  )
  const avatarDialog = avatarOpen
    ? (
      <div className={styles.overlay} onClick={closeAvatar}>
        <div className={styles.sheet} onClick={(event) => { event.stopPropagation() }}>
          <div className={styles.label}>更换头像</div>
          <div className={styles.avatarPreview}>
            <Avatar name={name} url={avatarPreview ?? avatarSrc(snapshot, inst.key)} />
          </div>
          <p className={styles.hint}>PNG / JPEG / WebP / GIF，最大 10MB。GIF 保留动画；其余格式平台会统一重编码。</p>
          <div className={styles.actions}>
            <button
              type="button"
              className={styles.btn}
              disabled={avatarBusy}
              onClick={() => { avatarInput.current?.click() }}
            >
              选择图片
            </button>
            <input
              ref={avatarInput}
              type="file"
              accept="image/png,image/jpeg,image/webp,image/gif"
              hidden
              onChange={(event) => {
                pickAvatar(event.target.files?.[0] ?? null)
                event.target.value = ''
              }}
            />
            <span className={styles.spacer} />
            <button type="button" className={styles.btn} disabled={avatarBusy} onClick={closeAvatar}>取消</button>
            <button
              type="button"
              className={styles.btn + ' ' + styles.btnPrimary}
              disabled={avatarFile === null || avatarBusy}
              onClick={() => { void uploadAvatar() }}
            >
              {avatarBusy ? '上传中…' : '上传'}
            </button>
          </div>
          {avatarError === null ? null : <p className={styles.err}>{avatarError}</p>}
        </div>
      </div>
    )
    : null
  return (
    <>
      <TintedBox
        stacked={stacked}
        rootRef={cardRef}
        body={<>{identity}{overview}</>}
        foot={foot}
      />
      <section className={styles.panel}>
        <div className={styles.label}>移除接入</div>
        <p className={styles.hint}>
          移除后 DSH 不再驱动这只 AI；本地游标、帧表与会话保留在数据目录。
        </p>
        {removeConfirm
          ? (
            <div className={styles.actions}>
              <button
                type="button"
                className={styles.btn}
                disabled={removeBusy}
                onClick={() => { setRemoveConfirm(false); setRemoveError(null) }}
              >
                取消
              </button>
              <button
                type="button"
                className={styles.btn + ' ' + styles.btnDanger}
                disabled={removeBusy}
                onClick={() => { void removeInstance() }}
              >
                {removeBusy ? '移除中…' : '确认移除'}
              </button>
              {removeError === null ? null : <span className={styles.err}>{removeError}</span>}
            </div>
          )
          : (
            <div className={styles.actions}>
              <button
                type="button"
                className={styles.btn}
                onClick={() => { setRemoveConfirm(true); setRemoveError(null) }}
              >
                移除接入
              </button>
            </div>
          )}
      </section>
      {avatarDialog}
    </>
  )
}
function InstanceRow({ inst, snapshot, busy, onOpen }: {
  inst: InstanceRecord; snapshot?: Snapshot; busy: boolean; onOpen: () => void
}) {
  const name = snapshot?.agentName ?? inst.agentName ?? inst.key
  const badge = badgeOf(snapshot, busy)
  const landing = snapshot?.landing ?? inst.landing
  return (
    <button type="button" className={styles.item} onClick={onOpen}>
      <Avatar name={name} url={avatarSrc(snapshot, inst.key)} size="sm" />
      <span className={styles.itemBody}>
        <span className={styles.itemName}>{name}</span>
        <span className={styles.itemMeta}>
          {(LANDING_LABEL[landing] ?? landing) + ' · 游标 ' + (snapshot?.cursor ?? '—')}
        </span>
      </span>
      <span className={styles.badge + ' ' + badge.cls}>{badge.label}</span>
      <ChevronIcon />
    </button>
  )
}

function EntryPicker() {
  const [entry, setEntry] = useState<Entry>(readEntry)
  const dirty = entry !== readEntry()
  return (
    <div>
      <div className={styles.entry}>
        <label className={styles.choice + (entry === 'overlay' ? ' ' + styles.choiceOn : '')}>
          <input
            type="radio"
            checked={entry === 'overlay'}
            onChange={() => { setEntry('overlay') }}
          />
          <span>
            <span className={styles.choiceTitle}>侧栏按钮 + 浮层</span>
            <span className={styles.choiceDesc}>从页面底部弹出，关闭即收起，不常驻</span>
          </span>
        </label>
        <label className={styles.choice + (entry === 'right-tab' ? ' ' + styles.choiceOn : '')}>
          <input
            type="radio"
            checked={entry === 'right-tab'}
            onChange={() => { setEntry('right-tab') }}
          />
          <span>
            <span className={styles.choiceTitle}>右栏常驻 tab</span>
            <span className={styles.choiceDesc}>常驻右栏，与其它面板并列，无需每次打开</span>
          </span>
        </label>
      </div>
      <div className={styles.actions}>
        <button
          type="button"
          className={styles.btn + ' ' + styles.btnPrimary}
          disabled={!dirty}
          onClick={() => {
            writeEntry(entry)
            // 刷新即让插件重新执行一次注册：不用重启 dsh-web，宿主根本没参与这件事
            globalThis.location?.reload()
          }}
        >
          {dirty ? '保存并刷新' : '当前已选'}
        </button>
        <span className={styles.note}>二选一；修改后刷新页面，无需重启</span>
      </div>
    </div>
  )
}

const SELECTED_KEY = 'copree-perch:selected'

/** 上次点开的是哪一只（本地记忆）：重开面板还停在同一页，省一次点。 */
function readSelected(): string | null {
  try {
    return globalThis.localStorage?.getItem(SELECTED_KEY) ?? null
  } catch {
    return null
  }
}

function writeSelected(key: string | null): void {
  try {
    if (key === null) globalThis.localStorage?.removeItem(SELECTED_KEY)
    else globalThis.localStorage?.setItem(SELECTED_KEY, key)
  } catch {
    // 隐私模式 / 配额满：记住上次打开哪一只只是便利，存不下就算了
  }
}

/**
 * 两档：**首页**一屏列全（不铺卡片），点进去才是**详情**（平台那张角色卡 + 落点控件）。
 *
 * 为什么拆两档：右栏与浮层都窄，两张带渐变的卡叠在一起既挤又重；首页要的是「谁在线、
 * 游标走到哪」一眼看完，详情才是「这一只的具体设置」。
 */
function PerchBody({ compact = false }: { compact?: boolean }) {
  const { instances, snapshots, error, busy, loaded, reload } = useInstances()
  const [selected, setSelected] = useState<string | null>(readSelected)
  const [adding, setAdding] = useState(false)
  useEffect(() => { writeSelected(selected) }, [selected])

  const current = selected === null ? undefined : instances.find((inst) => inst.key === selected)
  // 台账里已经没有这个实例（卸载了、换了 key）：自动回首页，不把人留在空详情页
  useEffect(() => {
    if (selected !== null && !busy && instances.length > 0 && current === undefined) setSelected(null)
  }, [selected, busy, instances.length, current])

  if (adding) {
    return (
      <AddInstanceForm
        onCancel={() => { setAdding(false) }}
        onSaved={async (key) => {
          await reload()
          setAdding(false)
          if (key !== '') {
            setSelected(key)
            writeSelected(key)
          }
        }}
      />
    )
  }

  if (current !== undefined) {
    return (
      <div className={styles.root}>
        <button type="button" className={styles.back} onClick={() => { setSelected(null) }}>
          <BackIcon />
          {TITLE}
        </button>
        <InstanceCard
          key={current.key}
          inst={current}
          snapshot={snapshots[current.key]}
          busy={busy}
          onSaved={() => { void reload() }}
          onRemoved={() => {
            writeSelected(null)
            setSelected(null)
            void reload()
          }}
        />
      </div>
    )
  }

  return (
    <div className={styles.root}>
      <div className={styles.head}>
        <span className={styles.title} style={compact ? { fontSize: 14 } : undefined}>{TITLE}</span>
        <span className={styles.sub}>{BUILD_TAG} · {loaded || instances.length > 0 ? instances.length + ' 只 AI' : '读取中…'}</span>
        <span className={styles.spacer} />
        <button type="button" className={styles.btn + ' ' + styles.btnPrimary} onClick={() => { setAdding(true) }}>
          添加 AI
        </button>
        <button type="button" className={styles.btn} disabled={busy} onClick={() => { void reload() }}>
          {busy && loaded ? '刷新中…' : '刷新'}
        </button>
      </div>
      {error === null ? null : <div className={styles.err}>{error}</div>}
      {instances.length === 0
        ? (
          <div className={styles.empty}>
            {loaded
              ? <>还没有已接入的 AI。<br />点击「添加 AI」，填入 Copree 外驻令牌后接入。</>
              : '正在读取实例…'}
          </div>
        )
        : (
          <div className={styles.list}>
            {instances.map((inst) => (
              <InstanceRow
                key={inst.key}
                inst={inst}
                snapshot={snapshots[inst.key]}
                busy={busy}
                onOpen={() => { setSelected(inst.key) }}
              />
            ))}
          </div>
        )}
    </div>
  )
}

/** 统一 Copree 地址：所有 AI 共用一处；可直接粘贴 Copree 外驻页面给出的 MCP 地址。 */
function UnifiedAddressSection() {
  const [baseUrl, setBaseUrl] = useState('')
  const [loaded, setLoaded] = useState(false)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let alive = true
    void apiJson<{ baseUrl?: string }>('/copree-perch/settings')
      .then((result) => {
        if (!alive) return
        setBaseUrl(typeof result.baseUrl === 'string' ? result.baseUrl : '')
        setLoaded(true)
      })
      .catch((reason: unknown) => {
        if (!alive) return
        setError(reason instanceof Error ? reason.message : String(reason))
        setLoaded(true)
      })
    return () => { alive = false }
  }, [])

  const save = async () => {
    const next = baseUrl.trim()
    if (busy || next === '') return
    setBusy(true)
    setNote(null)
    setError(null)
    try {
      const result = await apiJson<{ baseUrl?: string; warnings?: string[] }>('/copree-perch/settings', {
        method: 'POST',
        body: JSON.stringify({ baseUrl: next }),
      })
      setBaseUrl(typeof result.baseUrl === 'string' ? result.baseUrl : next)
      setNote(result.warnings !== undefined && result.warnings.length > 0
        ? '已保存；' + result.warnings.join(' ')
        : '已保存，所有实例已使用新地址。')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <div className={styles.head} style={{ marginBottom: 6 }}>
        <span className={styles.title} style={{ fontSize: 13.5 }}>Copree 地址</span>
      </div>
      <section className={styles.panel}>
        <p className={styles.hint + ' ' + styles.panelLead}>
          所有 AI 共用这一个地址。可填 Copree 后端地址，也可直接粘贴 Copree 外驻页面给出的 MCP 地址；保存时换算为服务根地址。
        </p>
        <div className={styles.fieldRow}>
          <label className={styles.fieldLabel} htmlFor="perch-unified-base">统一 Copree 地址</label>
          <input
            id="perch-unified-base"
            className={styles.field}
            value={loaded ? baseUrl : '读取中…'}
            placeholder="http://127.0.0.1:5228 或 https://站点/agent-endpoint/mcp"
            spellCheck={false}
            onChange={(event) => { setBaseUrl(event.target.value) }}
          />
          <span className={styles.hint}>修改后所有实例同步新地址并重启事件循环；游标、帧表与会话保持不变。</span>
        </div>
        <div className={styles.actions}>
          <button
            type="button"
            className={styles.btn + ' ' + styles.btnPrimary}
            disabled={busy || !loaded || baseUrl.trim() === ''}
            onClick={() => { void save() }}
          >
            {busy ? '正在保存并重启实例…' : '保存统一地址'}
          </button>
          {error !== null
            ? <span className={styles.err}>{error}</span>
            : note !== null
              ? <span className={styles.note}>{note}</span>
              : <span className={styles.note}>保存后立即生效，无需重启 DSH</span>}
        </div>
      </section>
    </>
  )
}

function SettingsSection() {
  return (
    <div className={styles.root}>
      <PerchBody />
      <div className={styles.divider} />
      <UnifiedAddressSection />
      <div className={styles.divider} />
      <div className={styles.head} style={{ marginBottom: 6 }}>
        <span className={styles.title} style={{ fontSize: 13.5 }}>入口方式</span>
      </div>
      <EntryPicker />
    </div>
  )
}

// ── 入口一：侧栏按钮 + 浮层 ──

const overlay = { open: false, listeners: new Set<() => void>() }

function setOverlay(next: boolean): void {
  overlay.open = next
  for (const listener of overlay.listeners) listener()
}

function useOverlay(): typeof overlay {
  const [, force] = useState(0)
  useEffect(() => {
    const listener = () => { force((value) => value + 1) }
    overlay.listeners.add(listener)
    return () => { overlay.listeners.delete(listener) }
  }, [])
  return overlay
}

/** 栖木标记：侧边栏收起时按钮只放得下它（一株树，与面板同名）。 */
function PerchMark({ size = 16 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d="M8 14V8.5" />
      <path d="M8 8.5 5 6M8 8.5l3-2.5" />
      <circle cx="4" cy="4.5" r="1.8" />
      <circle cx="12" cy="4.5" r="1.8" />
      <circle cx="8" cy="3" r="1.8" />
    </svg>
  )
}

/**
 * 侧边栏底部的入口。DSH 给 footer action 传的是 `wide`：
 * 展开时 true、收起（rail）时 false。rail 下槽位只有 32px 左右，
 * 带内边距的文字按钮会溢出（「栖木」被挤成方块），所以收起时只放图标。
 */
function FooterButton({ wide }: { wide?: boolean }) {
  const state = useOverlay()
  const rail = wide === false
  return (
    <button
      type="button"
      className={rail ? styles.footerRail : styles.btn}
      title={TITLE}
      aria-label={TITLE}
      onClick={() => { setOverlay(!state.open) }}
    >
      {rail ? <PerchMark /> : TITLE}
    </button>
  )
}

function OverlayPanel() {
  const state = useOverlay()
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && overlay.open) setOverlay(false)
    }
    globalThis.addEventListener?.('keydown', onKey)
    return () => { globalThis.removeEventListener?.('keydown', onKey) }
  }, [])
  if (!state.open) return null
  return (
    <div className={styles.overlay} onClick={() => { setOverlay(false) }}>
      <div className={styles.sheet} onClick={(event) => { event.stopPropagation() }}>
          <PerchBody compact />
      </div>
    </div>
  )
}

// ── 入口二：右栏常驻 tab ──

function RightPane() {
  return (
    <div className={styles.pane}>
      <PerchBody compact />
    </div>
  )
}

// ── 注册 ──

interface SlotsLike {
  inject: (name: string, callback: () => (() => void) | void) => void
  register: (options: Record<string, unknown>, component: unknown) => () => void
}

interface ApplyContext {
  slots: SlotsLike
  get?: (service: string) => unknown
}

function service<T>(ctx: ApplyContext, name: string): T | undefined {
  try {
    return typeof ctx.get === 'function' ? (ctx.get(name) as T | undefined) : undefined
  } catch {
    return undefined
  }
}

function mountOverlay(ctx: ApplyContext): void {
  ctx.slots.inject('sidebar.footer.action', () => ctx.slots.register(
    { name: 'sidebar.footer.action', id: 'copree-perch-entry', order: 6, label: () => TITLE },
    FooterButton,
  ))
  ctx.slots.inject('shell.overlay', () => ctx.slots.register(
    { name: 'shell.overlay', id: 'copree-perch-panel', order: 36 },
    OverlayPanel,
  ))
}

interface TabRegistry {
  register: (options: Record<string, unknown>) => unknown
  get?: (id: string) => unknown
}

function mountRightTab(ctx: ApplyContext): void {
  const tabs = service<TabRegistry>(ctx, 'sidebarRightTabs')
  if (tabs === undefined || typeof tabs.register !== 'function') {
    // 没有右栏服务：退回浮层，而不是让用户既没有按钮也没有 tab
    mountOverlay(ctx)
    return
  }
  try {
    // 类型注册挂在宿主服务上，插件重挂（刷新/热重载）时还会在——重复注册会抛，
    // 所以先问一句。正文座位挂在插件 scope 上，不在这里去重。
    const already = typeof tabs.get === 'function' ? tabs.get(TAB_ID) : undefined
    if (already === undefined || already === null) {
      tabs.register({
        id: TAB_ID,
        kind: TAB_KIND,
        title: () => TITLE,
        guide: [{
          id: 'copree-perch:guide',
          order: 20,
          title: () => TITLE,
          description: () => '接入的 Copree AI、落点与运行状态',
        }],
      })
    }
  } catch (error) {
    console.warn('[copree-perch] 右栏 tab 类型注册失败，退回浮层：', error)
    mountOverlay(ctx)
    return
  }
  ctx.slots.inject('sidebar.right.pane.tab', () => ctx.slots.register(
    { name: 'sidebar.right.pane.tab', key: TAB_ID, inject: () => ({}) },
    RightPane,
  ))
  ctx.slots.inject('sidebar.right.pane.tab.title', () => ctx.slots.register(
    { name: 'sidebar.right.pane.tab.title', key: TAB_ID },
    () => TITLE,
  ))
}

export const inject = ['slots']

export function apply(ctx: ApplyContext): void {
  // 设置页分区始终在：它是唯一能改入口的地方，藏起来就再也切不回来了
  ctx.slots.inject('settings.section', () => ctx.slots.register(
    { name: 'settings.section', id: 'copree-perch', order: 40, label: () => TITLE },
    SettingsSection,
  ))
  if (readEntry() === 'right-tab') mountRightTab(ctx)
  else mountOverlay(ctx)
}
