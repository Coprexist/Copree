// 总览（管理台首页）—— 点进来先看见"要你处理的事"，再看见数字，最后一眼看全所有入口。
//
// 版面按外部控制台首页的共识收口：大厂首页都不是按钮墙，而是
//   待办（Stripe 的通知条 / 阿里云的监控告警 / Sentry 的 Issues）+ 关键数字 + 最近访问；
//   "到任何地方"另有目录（Azure 的 All services、AWS 的 Unified Navigation）。
// 这里仍然平铺一栏「全部入口」，是因为左边栏只列当前工作区的页签——跨工作区要点两次；
// 代价是与左边栏重复，所以按工作区分组、放在最下面。
//
// 颜色只取主站品牌色四支（紫 primary / 金 accent / 薄荷 mint / 玫瑰 rose），并只表示语义：
//   需要处理=金、存量=紫、风险=玫瑰、增长=薄荷。同一种元素一律同一套形状与字号，
//   色相只用来区分"不同类的东西"；渐变一律静态 Tailwind 类，不写运行时算色，避免掉帧。
//
// 数字各自来自它自己的接口（登录/对话/新用户取 /admin/ops/overview 的口径），这里不另算一份。

import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AlertTriangle, ArrowRight, Bot, CheckCircle2, Database, Gauge, History, Inbox,
  HardDrive, KeyRound, LayoutGrid, LifeBuoy, MessageCircle, MessagesSquare, ShieldAlert, UserPlus, Users,
  Wrench,
} from 'lucide-react'
import { api } from '../../../api/client'
import { useT } from '../../../i18n/I18nContext'
import { useRuntimeInfo } from '../../../hooks/useAppVersion'
import TintedCard from '../../../components/ui/TintedCard'
import { openFeedback } from '../../../components/FeedbackDialog'
import { CONSOLE_WORKSPACES, findConsoleItem } from '../workspaces'
import { recentTabs } from '../recentTabs'

/** 备份超过这个天数就当"可能没在跑"（每日备份功能的正常间隔是 1 天） */
const BACKUP_STALE_DAYS = 2

type Hue = 'primary' | 'accent' | 'mint' | 'rose'

/** 四支品牌色的色块写法：类名必须是完整字面量，Tailwind 才扫得到 */
const HUE: Record<Hue, { chip: string; wash: string; hoverBorder: string; icon: string }> = {
  primary: { chip: 'bg-primary-500/10 text-primary-400', wash: 'bg-primary-500/[0.05]', hoverBorder: 'hover:border-primary-400', icon: 'text-primary-400' },
  accent: { chip: 'bg-accent-500/12 text-accent-400', wash: 'bg-accent-500/[0.05]', hoverBorder: 'hover:border-accent-400', icon: 'text-accent-400' },
  mint: { chip: 'bg-mint-500/12 text-mint-400', wash: 'bg-mint-500/[0.05]', hoverBorder: 'hover:border-mint-400', icon: 'text-mint-400' },
  rose: { chip: 'bg-rose-500/12 text-rose-400', wash: 'bg-rose-500/[0.05]', hoverBorder: 'hover:border-rose-400', icon: 'text-rose-400' },
}

/** 区块标题：全页同一套（色块 + 标题 + 右侧口径说明），保证"同类元素长得一样" */
function SectionTitle({ icon: Icon, hue, title, hint }: {
  icon: React.ElementType; hue: Hue; title: string; hint?: string
}) {
  return (
    <div className="flex items-center gap-2 mb-2">
      <span className={`w-6 h-6 rounded-control flex items-center justify-center shrink-0 ${HUE[hue].chip}`}>
        <Icon size={13} />
      </span>
      <h3 className="text-sm font-semibold text-textPrimary shrink-0">{title}</h3>
      {hint && <span className="ml-auto text-2xs text-textMuted truncate">{hint}</span>}
    </div>
  )
}

export default function OverviewTab() {
  const t = useT()
  const navigate = useNavigate()
  // 当前部署实例的指纹（版本 / 构建 / 迁移 / 发行方式），来自 /health，全站共用一次请求。
  // 首页是"我现在连的是哪个实例"的第一现场，版本不该只藏在侧栏底部。
  const rt = useRuntimeInfo()
  // 一行放版本号，完整指纹压在悬停里：状态行是"扫一眼"的，细节留给想看的人
  const runtimeFingerprint = [
    rt.version && `${t('admin:runtimeVersion')} ${rt.version}`,
    rt.build && `${t('admin:runtimeBuild')} ${rt.build}`,
    rt.migration && `${t('admin:runtimeMigration')} ${rt.migration}`,
    rt.distribution && `${t('admin:runtimeDistribution')} ${rt.distribution}`,
  ].filter(Boolean).join(' · ')
  const [ready, setReady] = useState(false)
  const [ov, setOv] = useState<any>(null)
  const [ops, setOps] = useState<any>(null)
  const [pending, setPending] = useState<number | null>(null)
  const [pool, setPool] = useState<any[] | null>(null)
  const [backups, setBackups] = useState<any[] | null>(null)
  const [mt, setMt] = useState<{ hard: boolean; soft: boolean; auto: boolean }>({ hard: false, soft: false, auto: false })
  const [mtBusy, setMtBusy] = useState<string | null>(null)
  const [mtError, setMtError] = useState('')

  // 灯带下方那层余光要钉在视口上、不跟着内容滚。挂在滚动内容里的话，低内存机器上
  // 520px 高的遮罩层每次滚动都要重新栅格化、缓存动不动被挤掉，滚起来是一顿一顿的；
  // 固定层只栅格化一次就留在缓存里，滚动时零成本。
  // 位置取灯带底边在"未滚动"状态下的视口坐标（灯带高度会随有事/没事变，所以跟一次尺寸）。
  const bannerRef = useRef<HTMLElement | null>(null)
  /** 灯带底边距内容区顶部的距离：余光从内容区顶部一路铺到这里都是满色（被灯带盖住），
   *  再从这条线开始往下淡出 —— 于是滚动时顶上不会出现一条硬边，接缝颜色也和灯带一致 */
  const [glowHead, setGlowHead] = useState(0)
  useLayoutEffect(() => {
    const el = bannerRef.current
    if (!el) return
    const sync = () => {
      const sc = el.closest('.overflow-y-auto') as HTMLElement | null
      const base = sc ? sc.getBoundingClientRect().top : 0
      setGlowHead(Math.round(el.getBoundingClientRect().bottom - base + (sc?.scrollTop ?? 0)))
    }
    sync()
    const ro = new ResizeObserver(sync)
    ro.observe(el)
    window.addEventListener('resize', sync)
    return () => { ro.disconnect(); window.removeEventListener('resize', sync) }
  }, [])

  useEffect(() => {
    let alive = true
    // 一次性并发取齐首页要用的六处数据：任一处失败只让它那一段空着，不连累整页
    const get = (p: string) => api.get(p).catch(() => null)
    Promise.all([
      get('/admin/overview'),
      get('/admin/maintenance'),
      get('/admin/ops/overview?days=1'),
      get('/requests/pending'),
      get('/admin/api-key-pool'),
      get('/admin/backups'),
    ]).then(([o, m, op, pe, po, bk]) => {
      if (!alive) return
      setOv(o)
      if (m) setMt({ hard: !!m.hard, soft: !!m.soft, auto: !!m.auto })
      setOps(op)
      setPending(Array.isArray(pe) ? pe.length : null)
      setPool(Array.isArray(po) ? po : null)
      setBackups(bk && Array.isArray(bk.backups) ? bk.backups : null)
      setReady(true)
    })
    return () => { alive = false }
  }, [])

  const toggleHard = async () => {
    if (mtBusy) return
    setMtBusy('hard'); setMtError('')
    try { const d: any = await api.post('/admin/maintenance/hard'); setMt(prev => ({ ...prev, hard: !!d.hard })) }
    catch (e: any) { setMtError(e?.detail || e?.message || t('common:error')) }
    setMtBusy(null)
  }
  const toggleSoft = async () => {
    if (mtBusy) return
    setMtBusy('soft'); setMtError('')
    try { const d: any = await api.post('/admin/maintenance/soft'); setMt(prev => ({ ...prev, soft: !!d.soft })) }
    catch (e: any) { setMtError(e?.detail || e?.message || t('common:error')) }
    setMtBusy(null)
  }

  /** 首页的目标有两种：控制台内的页签（走 ?tab=）与应用里的页面（/list） */
  const goto = (target: string) => {
    if (target.startsWith('/')) navigate(target)
    else navigate({ search: target })
  }

  // ── 需要你处理：只放"现在不点就会出事"的事，宁少勿滥（红点一多就没人看了） ──
  type Task = { key: string; text: string; hint: string; icon: React.ElementType; to: string }
  const tasks: Task[] = []
  if (pending) tasks.push({
    key: 'pending', text: t('admin:homePending', { n: pending }), hint: t('admin:homePendingHint'),
    icon: Inbox, to: '/list',
  })
  const suspects = ops?.attack?.suspects || 0
  if (suspects) tasks.push({
    key: 'suspects', text: t('admin:homeSuspects', { n: suspects }),
    hint: t('admin:homeSuspectsHint', { min: ops?.attack?.min_failures ?? 5 }),
    icon: ShieldAlert, to: 'tab=logs&log_type=login_failed',
  })
  const lockouts = ops?.lockouts || 0
  if (lockouts) tasks.push({
    key: 'lockouts', text: t('admin:homeLockouts', { n: lockouts }), hint: t('admin:homeLockoutsHint'),
    icon: ShieldAlert, to: 'tab=logs&log_type=login_failed',
  })
  if (pool && pool.filter(k => k.is_active).length === 0) tasks.push({
    key: 'pool', text: t('admin:homeNoPoolKey'), hint: t('admin:homeNoPoolKeyHint'),
    icon: KeyRound, to: 'tab=apipool',
  })
  const lastBackupAt = backups && backups.length
    ? Math.max(...backups.map((b: any) => Date.parse(b.mtime) || 0)) : 0
  const backupAgeDays = lastBackupAt ? Math.floor((Date.now() - lastBackupAt) / 86400000) : null
  if (backups && (backupAgeDays === null || backupAgeDays >= BACKUP_STALE_DAYS)) tasks.push({
    key: 'backup',
    text: backupAgeDays === null ? t('admin:homeNoBackup') : t('admin:homeBackupStale', { n: backupAgeDays }),
    hint: backupAgeDays === null ? t('admin:homeNoBackupHint') : t('admin:homeBackupStaleHint'),
    icon: Database, to: 'tab=backup',
  })
  if (mt.auto || mt.hard || mt.soft) tasks.push({
    key: 'maintenance', text: t('admin:homeMaintenanceOn'), hint: t('admin:homeMaintenanceOnHint'),
    icon: Wrench, to: 'tab=system',
  })
  const hasTasks = tasks.length > 0

  // ── 平台现状：一排数字，不用卡片。数字本身是主角，七个容器只会把一排指标切成七座孤岛。
  // 分组交给一条竖线和留白（左=存量，右=近 24 小时），颜色只在真出事时出现（失败/告警 > 0 才变红）。
  type Stat = {
    key: string; label: string; value: any; to: string
    group: 'stock' | 'recent'; icon: React.ElementType; alert?: boolean
  }
  const numbers: Stat[] = [
    { key: 'users', label: t('admin:totalUsers'), value: ov?.total_users, to: 'tab=users', group: 'stock', icon: Users },
    { key: 'agents', label: t('admin:totalAgents'), value: ov?.total_agents, to: 'tab=agents', group: 'stock', icon: Bot },
    { key: 'groups', label: t('admin:totalGroups'), value: ov?.total_groups, to: 'tab=groups', group: 'stock', icon: MessageCircle },
    { key: 'turns', label: t('admin:opsTurns'), value: ops?.conversation?.turns, to: 'tab=convlog', group: 'recent', icon: MessagesSquare },
    { key: 'loginFail', label: t('admin:opsLoginFail'), value: ops?.login?.failed, to: 'tab=logs&log_type=login_failed', group: 'recent', icon: ShieldAlert, alert: true },
    { key: 'newUsers', label: t('admin:opsNewUsers'), value: ops?.people?.new_local, to: 'tab=logs&log_type=register', group: 'recent', icon: UserPlus },
    { key: 'fileAlerts', label: t('admin:opsFileAlerts'), value: ops?.files?.alerts, to: 'tab=alerts', group: 'recent', icon: HardDrive, alert: true },
  ]

  const recent = recentTabs().filter(k => k !== 'overview').slice(0, 5).map(findConsoleItem)

  /** 一个指标：小标签在上、大数字在下。没有底、没有框——一排数字的秩序来自对齐与字号差，
      不来自容器。可点跳转，悬停时数字才上品牌色；只有"失败/告警 > 0"这类真问题才常驻红色 */
  const renderStat = ({ icon: Icon, ...n }: Stat) => {
    const isAlert = !!n.alert && Number(n.value) > 0
    return (
      // ui-standard-ignore: 数字本身可点跳转，不是按钮形态（无底无边）
      <button
        key={n.key}
        onClick={() => goto(n.to)}
        title={n.group === 'recent' ? t('admin:homeLast24h') : undefined}
        className="group text-left"
      >
        <span className="flex items-center gap-1 text-2xs text-textMuted">
          <Icon size={11} className="shrink-0" />
          <span className="truncate">{n.label}</span>
        </span>
        <span className={`mt-1.5 block text-3xl font-semibold leading-none tracking-tight tabular-nums transition-colors ${
          isAlert ? 'text-rose-400' : 'text-textPrimary group-hover:text-primary-400'
        }`}>{n.value ?? '—'}</span>
      </button>
    )
  }

  const statusBadge = mt.auto
    ? { tone: 'chip-accent', label: t('admin:maintenanceStarting') }
    : mt.hard
      ? { tone: 'chip-rose', label: t('admin:maintenanceStatusPaused') }
      : mt.soft
        ? { tone: 'chip-accent', label: t('admin:maintenanceStatusTip') }
        : { tone: 'chip-mint', label: t('admin:maintenanceStatusNormal') }
  const statusDesc = mt.auto
    ? t('admin:maintenanceDescAuto')
    : mt.hard
      ? t('admin:maintenanceDescHard')
      : mt.soft
        ? t('admin:maintenanceDescSoft')
        : t('admin:maintenanceDescNormal')
  const statusDot = mt.auto ? 'bg-accent-400 animate-pulse' : mt.hard ? 'bg-rose-400' : mt.soft ? 'bg-accent-400' : 'bg-mint-400'
  const statusHue: Hue = mt.hard ? 'rose' : mt.soft || mt.auto ? 'accent' : 'mint'

  return (
    <div className="relative">
      {/* 灯带向下"打"出来的光。横向色标与灯带逐字相同、自身完全不透明，全靠纵向 mask 淡出，
          所以接缝两边是同一块颜色，不会出现深浅差。它现在钉在视口上（fixed）：滚动不参与、
          不重排、不重栅格，只剩一次初始绘制 —— 低内存机器上这就是滚动卡不卡的关键差别。
          -z-10 让它落在滚动容器背景之上、卡片之下，于是仍只从卡片的缝里露出来。 */}
      <div
        aria-hidden
        className="pointer-events-none sticky -top-16 -z-10"
        style={{
          // sticky：顶边黏在内容区顶部、不跟着内容滚（低内存机器上它只栅格化一次），
          // 横向被滚动容器裁住，不会像 fixed 那样糊到左边的页面列表上。
          // 向上出血 64px（marginTop）盖住滚动容器自己的 p-4 / xl:p-6 内边距 ——
          // 不盖的话灯带上方会留一条露底色的白边；多出来的部分被容器的 overflow 裁掉。
          // 高度铺到灯带底边再往下 520px 淡出，负 margin 把占位抵掉，布局不受影响。
          height: glowHead ? glowHead + 64 + 520 : 0,
          marginTop: glowHead ? -64 : 0,
          marginBottom: glowHead ? -(glowHead + 520) : 0,
          // 它是内容列的子元素，而灯带是整栏通栏（w-screen 出血）—— 直接 100% 会只铺内容列，
          // 两侧露出白边、和灯带对不上。用 50% - 50vw 把盒子向两边撑到视口边界，
          // 超出部分由滚动容器的 overflow-x-hidden 裁掉，看到的宽度就与灯带一致。
          width: '100vw',
          marginLeft: 'calc(50% - 50vw)',
          opacity: glowHead ? 1 : 0,
          backgroundImage: hasTasks
            ? 'linear-gradient(to right, rgb(var(--tw-accent-700)), rgb(var(--tw-accent-500)) 50%, rgb(var(--tw-primary-600)))'
            : 'linear-gradient(to right, rgb(var(--tw-mint-700)), rgb(var(--tw-mint-500)) 50%, rgb(var(--tw-primary-600)))',
          // 满色区一路铺到灯带底边（glowHead 含上面那 64px 出血），从这条线才开始淡出，
          // 所以灯带接缝处两边是同一块颜色
          maskImage: glowHead
            ? `linear-gradient(to bottom, #000 0, #000 ${glowHead + 64}px, rgb(0 0 0 / .62) ${glowHead + 64 + 96}px, rgb(0 0 0 / .26) ${glowHead + 64 + 240}px, transparent ${glowHead + 64 + 520}px)`
            : 'none',
          WebkitMaskImage: glowHead
            ? `linear-gradient(to bottom, #000 0, #000 ${glowHead + 64}px, rgb(0 0 0 / .62) ${glowHead + 64 + 96}px, rgb(0 0 0 / .26) ${glowHead + 64 + 240}px, transparent ${glowHead + 64 + 520}px)`
            : 'none',
        }}
      />
      <div className="relative space-y-6">
      {/* ── 需要你处理：一条通栏灯带，一律白字。左半段是语义色（没事薄荷 / 有事琥珀），
          右端收进品牌紫——整页的品牌语气由它起头，也正好接上下面卡片顶线里的那一段紫。
          去掉了白卡（圆角/描边/投影）：它不再是"一个块"，而是把内容区横向切开的一条状态条 ── */}
      <section ref={bannerRef} className="relative left-1/2 w-screen -translate-x-1/2 -mt-4 xl:-mt-6">
        <div className={'text-white ' + (hasTasks
          ? 'bg-gradient-to-r from-accent-700 via-accent-500 to-primary-600'
          : 'bg-gradient-to-r from-mint-700 via-mint-500 to-primary-600')}>
          {/* 内容对齐内容列：--page-content-w 由 ContentColumn 写在宿主上（=内容列实际宽度），
              整条渐变则按 100vw 铺到面板两边——所以字永远与下面的卡片左对齐，色带可以出血 */}
          <div className="mx-auto" style={{ width: 'var(--page-content-w, 100%)' }}>
          <div className="flex items-center gap-2 py-4">
            <span className="w-6 h-6 rounded-control bg-white/15 flex items-center justify-center shrink-0">
              {hasTasks ? <AlertTriangle size={13} /> : <CheckCircle2 size={13} />}
            </span>
            <h3 className="text-sm font-semibold">{t('admin:homeAttention')}</h3>
            {ready && hasTasks && (
              <span className="ml-auto text-2xs font-medium px-2 py-0.5 rounded-full bg-white/20">{tasks.length}</span>
            )}
          </div>
          {!ready ? (
            <div className="pb-4 text-xs text-white/80">{t('common:loading')}</div>
          ) : !hasTasks ? (
            // 没事时这句话就是整条灯带的主语：比标题大一档，扫一眼就知道"这里不用管"
            <p className="pb-5 -mt-1 text-base font-medium text-white">{t('admin:homeAllClear')}</p>
          ) : tasks.map(({ icon: Icon, ...task }) => (
            // ui-standard-ignore: 灯带内整行可点（图标 + 两行说明 + 箭头），不是按钮形态
            <button
              key={task.key}
              onClick={() => goto(task.to)}
              className="w-full flex items-center gap-3 px-4 py-2.5 text-left border-b border-border/50 last:border-b-0 hover:bg-accent-500/[0.06] transition-colors"
            >
              <span className="w-7 h-7 rounded-control bg-white/15 flex items-center justify-center shrink-0">
                <Icon size={14} />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm">{task.text}</span>
                <span className="block text-2xs text-white/75 mt-0.5">{task.hint}</span>
              </span>
              <span className="shrink-0 flex items-center gap-1 text-xs font-medium text-white/90">
                {t('admin:homeGo')}<ArrowRight size={12} />
              </span>
            </button>
          ))}
          </div>
        </div>

      </section>

      {/* 正文整体抬一层：余光在兄弟层级里是 z-auto，正文 z-10 才稳稳在它上面 */}
      <div className="relative z-10 space-y-6">
      {/* ── 平台现状：一张高级卡（顶线 + 品牌淡紫底，见 ui/TintedCard）。
          数字仍是主角——卡只负责提供底色与抬头，不用七个容器把指标切成七座孤岛；
          存量与近 24 小时之间仍只隔一条竖线 ── */}
      <section>
        <TintedCard tone="primary" elevated bodyClassName="p-4 sm:p-5">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`w-6 h-6 rounded-control flex items-center justify-center shrink-0 ${HUE.primary.chip}`}>
              <Gauge size={13} />
            </span>
            <h3 className="text-sm font-semibold text-textPrimary">{t('admin:homeNumbers')}</h3>
            <span className="ml-auto text-2xs text-textMuted">{t('admin:homeNumbersHint')}</span>
          </div>
          <div className="mt-4 divide-y divide-primary-500/15">
            {(['stock', 'recent'] as const).map((group) => (
              <div key={group} className="flex flex-col gap-2.5 py-4 first:pt-0 last:pb-0 sm:flex-row sm:items-baseline sm:gap-6">
                {/* 行标把"这一行是什么口径"说清楚，右侧那句话就不用再重复一遍 */}
                <span className="shrink-0 text-2xs font-medium tracking-wider text-textMuted sm:w-[76px]">
                  {group === 'stock' ? t('admin:homeStock') : t('admin:homeLast24h')}
                </span>
                <div className="grid flex-1 grid-cols-2 gap-x-6 gap-y-5 sm:grid-cols-4">
                  {numbers.filter(n => n.group === group).map(renderStat)}
                </div>
              </div>
            ))}
          </div>
        </TintedCard>
      </section>

      {/* ── 最近访问：虚线块，和下面实线的入口块区分开（同一栏，不同性质） ── */}
      {recent.length > 0 && (
        <section>
          <SectionTitle icon={History} hue="primary" title={t('admin:homeRecent')} />
          <div className="flex flex-wrap gap-2">
            {recent.map(({ icon: Icon, ...item }) => (
              // ui-standard-ignore: 虚线条目（与实线入口块区分"最近访问"语义）
              <button
                key={item.key}
                onClick={() => goto(`tab=${item.key}`)}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-control border border-dashed border-primary-400/40 bg-primary-500/[0.06] text-xs text-textSecondary hover:text-primary-400 hover:border-primary-400 transition-colors"
              >
                <Icon size={13} />{t(item.labelKey)}
              </button>
            ))}
          </div>
        </section>
      )}

      {/* ── 运行状态：一张高级卡，顶线颜色就是状态
          （正常薄荷 / 待处理琥珀 / 停服玫瑰），不用再写一行字解释 ── */}
      <section>
        <TintedCard tone={statusHue} elevated bodyClassName="p-4 space-y-3">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <div className="flex items-center gap-3">
              <span className={`w-9 h-9 rounded-card flex items-center justify-center shrink-0 ${HUE[statusHue].chip}`}>
                <Wrench size={17} />
              </span>
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium text-textPrimary">{t('admin:maintenanceMode')}</span>
                  <span className={'chip ' + statusBadge.tone}>{statusBadge.label}</span>
                </div>
                <div className="flex items-center gap-1.5 text-2xs text-textMuted mt-0.5">
                  <span className={`w-1.5 h-1.5 rounded-full ${statusDot}`} />
                  {statusDesc}
                  {rt.version && (
                    // 一行只放版本号，完整指纹（构建/迁移/发行）放悬停——状态行是用来扫的，不是用来读的
                    <span className="ml-1 cursor-default" title={runtimeFingerprint}>
                      {t('admin:runtimeShort', { v: rt.version })}
                    </span>
                  )}
                </div>
              </div>
            </div>
            <div className="flex gap-2">
              <button onClick={toggleHard} disabled={!!mtBusy} title={t('admin:homeMaintenanceOnHint')}
                className={'btn btn-sm ' + (mt.hard ? 'btn-outline' : 'btn-tinted-danger')}>
                {mtBusy === 'hard' ? '···' : mt.hard ? t('admin:maintenanceResumeService') : t('admin:maintenancePauseService')}
              </button>
              <button onClick={toggleSoft} disabled={!!mtBusy} title={t('admin:homeMaintenanceOnHint')}
                className={'btn btn-sm ' + (mt.soft ? 'btn-outline' : 'btn-tinted')}>
                {mtBusy === 'soft' ? '···' : mt.soft ? t('admin:maintenanceCancelTip') : t('admin:maintenanceShowTip')}
              </button>
              {/* 文案本身不在这一页了（概览只放"要你处理的事"），留一条最短的路过去 */}
              <button onClick={() => goto('tab=announce')} className="btn btn-sm btn-ghost">
                {t('admin:maintenanceEditCopy')}
              </button>
            </div>
          </div>
          {mtError && <p className="text-2xs text-rose-400">{mtError}</p>}
        </TintedCard>
      </section>

      {/* ── 全部入口：工作区用小色块区分，入口本身保持同一形状（一致性），只在悬停时上品牌紫 ── */}
      <section className="space-y-3">
        <SectionTitle icon={LayoutGrid} hue="primary" title={t('admin:homeAllEntries')} hint={t('admin:homeAllEntriesHint')} />
        {CONSOLE_WORKSPACES.map(({ icon: WorkspaceIcon, ...workspace }, wi) => {
          const hue: Hue = (['primary', 'mint', 'accent', 'rose', 'primary'] as Hue[])[wi % 5]
          return (
            <div key={workspace.key}>
              <div className="flex items-center gap-1.5 mb-1.5">
                <span className={`w-4 h-4 rounded-control flex items-center justify-center shrink-0 ${HUE[hue].chip}`}>
                  <WorkspaceIcon size={10} />
                </span>
                <span className="text-2xs font-medium text-textSecondary tracking-wide">{t(workspace.labelKey)}</span>
              </div>
              {/* 一个工作区一条卡，格子之间只隔一条发丝线。以前是一排各自带边框带投影的小卡：
                  11 个卡片并排时，眼睛先看到 11 条边框，入口本身反而退到后面。
                  网格整体 -mr/-mb 一像素、外层 overflow-hidden 裁掉，免得最右一列多一条线 */}
              <div className="card overflow-hidden">
                <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 -mr-px -mb-px">
                  {workspace.items.map(({ icon: Icon, ...item }) => {
                    const active = item.key === 'overview'
                    return (
                      // ui-standard-ignore: 分段格里的一格（分隔线由格子自己画，不是卡片）
                      <button
                        key={item.key}
                        title={t(item.descKey)}
                        onClick={() => goto(`tab=${item.key}`)}
                        className={`group flex items-center gap-2 border-b border-r border-border/60 px-3 py-2.5 text-left text-xs transition-colors ${
                          active
                            ? 'bg-primary-500/10 font-medium text-primary-600 dark:text-primary-300'
                            : 'text-textSecondary hover:bg-elevated hover:text-textPrimary'
                        }`}
                      >
                        <Icon size={14} className={`shrink-0 ${active ? 'text-primary-500' : 'text-textMuted group-hover:text-primary-400'}`} />
                        <span className="truncate">{t(item.labelKey)}</span>
                      </button>
                    )
                  })}
                </div>
              </div>
            </div>
          )
        })}
      </section>

      {/* ── 页脚：一条安静的行。概览的第一印象留给数据，反馈通道放最后刚好 ── */}
      <footer className="flex flex-wrap items-center justify-center gap-x-1.5 gap-y-1 pt-1 pb-2 text-2xs text-textMuted">
        <LifeBuoy size={12} className="shrink-0" />
        <span>{t('admin:feedbackFooterHint')}</span>
        <button type="button" onClick={openFeedback} className="font-medium text-primary-400 hover:text-primary-500 transition-colors">
          {t('admin:feedbackTitle')}
        </button>
      </footer>
      </div>
      </div>
    </div>
  )
}
