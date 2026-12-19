import { memo, useState, useEffect, useLayoutEffect, useRef, useMemo, useCallback, Fragment, type ReactNode } from 'react'
import { on } from '../utils/events'
import { useNavigate } from 'react-router-dom'
import { Plus, BellOff, UserPlus, Users, Bot, Globe, ShieldAlert, MessageCircle, Inbox, Pin, ChevronDown, ChevronRight, ChevronLeft } from 'lucide-react'
import { EmptyState, MenuPanel, MenuItem, MobileMenuButton } from './ui'
import { getStateDotColor } from '../constants'
import { formatRelativeTime, parseServerDate } from '../utils/time'
import { GroupAvatarGroup } from './GroupAvatar'
import AvatarImage from './ui/AvatarImage'
import RemarkName from './RemarkName'
import { avatarInitial, displayName } from '../utils/remark'
import { getStatusTextStyle, BG_SURFACE_LIGHT, BG_SURFACE_DARK } from '../utils/statusColor'
import { useTheme } from '../context/ThemeContext'
import EmojiText from './shared/EmojiText'
import { useLang, useT } from '../i18n/I18nContext'
import { conversationKey, useOpenedConversationKey } from '../hooks/useReadingConversation'
import { refreshChatLists, retryChatLists, updateGroup, updateSession, useChatLists } from '../hooks/useChatLists'
import { isConversationMuted, totalUnread, unreadIndicator } from '../utils/dnd'

/** URL 正则（匹配 http/https 链接） */
const URL_RE = /(https?:\/\/[^\s<]+[^\s<.,;:!?)}\]'"])/g

/** 预览文本组件：自动识别 URL 并赋予链接颜色 */
function PreviewText({ text, placeholder, revokedName }: {
  text: string | null
  placeholder: string
  /** 撤回的那条：名字单独给，好让"宽度不够先缩名字、后半句不缩" */
  revokedName?: string | null
}) {
  const t = useT()
  if (revokedName) {
    return (
      <span className="flex min-w-0 items-baseline gap-1">
        <span className="min-w-0 truncate">{revokedName}</span>
        <span className="shrink-0">{t('chat:revokedSuffix')}</span>
      </span>
    )
  }
  if (!text) return <span className="truncate block">{placeholder}</span>
  const parts: ReactNode[] = []
  let lastIndex = 0
  let match: RegExpExecArray | null
  URL_RE.lastIndex = 0
  while ((match = URL_RE.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(<EmojiText key={`t${match.index}`} content={text.slice(lastIndex, match.index)} />)
    }
    parts.push(
      <span key={match.index} className="text-primary-500 dark:text-primary-400">{match[0]}</span>
    )
    lastIndex = match.index + match[0].length
  }
  if (lastIndex < text.length) {
    parts.push(<EmojiText key="t-tail" content={text.slice(lastIndex)} />)
  }
  return <span className="truncate block">{parts}</span>
}

// 排序：last_message_at 降序（最新在前），没有时间戳的排末尾。
// 放模块级而不是组件里——useMemo 的依赖里写不进一个每次渲染都重建的函数，
// 提出来才没有"它要不要进依赖数组"的疑问
function sortByTime(a: any, b: any) {
  const ta = a.last_message_at ? parseServerDate(a.last_message_at).getTime() : 0
  const tb = b.last_message_at ? parseServerDate(b.last_message_at).getTime() : 0
  return tb - ta
}

// DM 头像：图片头像带底衬、无头像时用首字母/盾牌，右下角挂状态点。
// 放模块级而不是组件里——定义在组件内时每次渲染都是新组件类型，列表里每个头像都会被卸载重挂
function DmAvatar({ session }: { session: DMSession }) {
  const p = session.partner
  return (
    <div className="w-9 h-9 rounded-full relative shrink-0">
      {p.avatar_url ? (
        <>
          <div className={`absolute inset-px rounded-full bg-gradient-to-br ${
            p.type === 'system' ? 'from-rose-400 to-rose-600' : 'from-primary-500 to-primary-300'
          }`} />
          <AvatarImage
            src={p.avatar_url}
            alt=""
            className="relative w-full h-full rounded-full object-cover"
            fallback={(
              <span className="relative w-full h-full flex items-center justify-center text-white">
                {p.type === 'system' ? <ShieldAlert size={16} /> : <span className="text-xs font-bold">{avatarInitial(session.remark, p.name)}</span>}
              </span>
            )}
          />
        </>
      ) : (
        <div className={`w-full h-full rounded-full bg-gradient-to-br flex items-center justify-center ${
          p.type === 'system' ? 'from-rose-400 to-rose-600' : 'from-primary-500 to-primary-300'
        }`}>
          {p.type === 'system' ? (
            <ShieldAlert size={16} className="text-white" />
          ) : (
            <span className="text-xs font-bold text-white">{avatarInitial(session.remark, p.name)}</span>
          )}
        </div>
      )}
      {p.type !== 'system' && (
        // z-10：收起态头像外面套了一圈 ring 描边，状态点不抬起来会被描边压掉一个缺口
        <span data-mv-force className={`absolute z-10 -bottom-0.5 -right-0.5 w-3 h-3 rounded-full border-2 border-surface ${getStateDotColor(p.state)}`} />
      )}
    </div>
  )
}

// 折叠区域的标题（置顶/群聊/私信三处共用）
function CollapsibleHeader({
  label,
  collapsed,
  onToggle,
  unreadCount,
}: {
  label: string
  collapsed: boolean
  onToggle: () => void
  unreadCount?: number
}) {
  return (
    // ui-standard-ignore: 分组标题整行可点（那条线本身就是开关），不是按钮形态
    <button
      onClick={onToggle}
      aria-expanded={!collapsed}
      className="w-full flex items-center gap-1 px-3 py-1 text-left text-3xs font-semibold uppercase tracking-wider text-textMuted hover:text-textSecondary hover:bg-listHover transition-colors"
    >
      {collapsed ? <ChevronRight size={12} /> : <ChevronDown size={12} />}
      {label}
      {unreadCount !== undefined && unreadCount > 0 && (
        <span className="ml-1 min-w-[14px] h-[14px] rounded-full bg-primary-500/70 text-white flex items-center justify-center text-[9px] font-bold">
          {unreadCount > 99 ? '99+' : unreadCount}
        </span>
      )}
    </button>
  )
}

interface Group {
  id: number
  name: string
  unread_count: number
  has_mention: boolean
  last_message_preview: string | null
  /** 末尾那条被撤回时的发送者名字（后端单独给，名字要能单独缩） */
  last_message_revoked_name?: string | null
  last_message_at: string | null
  dnd_until: string | null
  member_avatars: string[]
  avatar_mode?: string
  avatar_url?: string | null
  include_ai_in_avatar?: boolean
  is_federated?: boolean
  is_pinned?: boolean
  /** 备注：设了就优先显示它（我在这个群上的称呼，只对我可见） */
  remark?: string
}

interface DMSession {
  session_id: string
  partner: {
    id: number
    name: string
    type: string
    state: string | null
    avatar_url: string | null
    status_text: string | null
    status_color: string | null
  }
  last_message_preview: string | null
  /** 末尾那条被撤回时的发送者名字（后端单独给，名字要能单独缩） */
  last_message_revoked_name?: string | null
  last_message_at: string | null
  unread_count: number
  /** 我对这段私信的免打扰到期时间（"permanent" 或 ISO 字符串） */
  my_dnd_until?: string | null
  is_federated?: boolean
  is_pinned?: boolean
  is_special_care?: boolean
  /** 备注：设了就优先显示它（看对端那个人，只对我可见） */
  remark?: string
}

interface ChatSidebarProps {
  activeGroupId: number | null
  activeSessionId: string | null
  onCreateGroup: () => void
  onAddFriend: () => void
  /** 移动端选中对话后隐藏侧边栏 */
  hideOnMobile: boolean
  /** 移动端返回当前对话（侧边栏作为 overlay 时） */
  onMobileBack?: () => void
  /** 移动端全屏覆盖模式 */
  mobileFullscreen?: boolean
  /** 桌面端「收起聊天列表」：由外层给，不传就不显示那枚按钮 */
  onCollapse?: () => void
  /** 桌面端收起态：整栏收成头像列（宽 52，由外层给宽度） */
  railCollapsed?: boolean
  /**
   * 点了某个会话、即将跳转时调用。外层用它把浮层收起来——
   * 浮层展开时点另一个会话，默认应该收起（否则跳过去还盖在聊天上）。
   */
  onItemNavigate?: () => void
}

/** 从 localStorage 读取折叠状态，默认展开 */
function getCollapsed(key: string): boolean {
  try {
    return localStorage.getItem(`sidebar_collapsed_${key}`) === 'true'
  } catch {
    return false
  }
}

function setCollapsed(key: string, val: boolean) {
  try {
    localStorage.setItem(`sidebar_collapsed_${key}`, val ? 'true' : 'false')
  } catch { /* ignore */ }
}

const ChatSidebar = memo(function ChatSidebar({
  activeGroupId,
  activeSessionId,
  onCreateGroup,
  onAddFriend,
  hideOnMobile,
  onMobileBack,
  mobileFullscreen,
  onCollapse,
  railCollapsed,
  onItemNavigate,
}: ChatSidebarProps) {
  // 会话列表来自唯一来源（hooks/useChatLists）：一条新消息就地改那一份，不重拉；
  // 这里只负责在「列表本身可能变了」时喊它重拉（建群、进新私信、自己发过消息）
  const { groups, sessions: dmSessions, status: listsStatus } = useChatLists()
  const [showPlusMenu, setShowPlusMenu] = useState(false)
  const [pinnedCollapsed, setPinnedCollapsed] = useState(() => getCollapsed('pinned'))
  const [groupsCollapsed, setGroupsCollapsed] = useState(() => getCollapsed('groups'))
  const [dmCollapsed, setDmCollapsed] = useState(() => getCollapsed('dm'))
  const navigate = useNavigate()
  // 当前打开且页面可见的会话：侧栏不为它显示未读角标，也不必等待服务端回传
  const opened = useOpenedConversationKey()

  // 初始加载（同一时刻的重复调用由 store 合并成一次往返）
  useEffect(() => {
    refreshChatLists()
    return on('group:list-changed', () => { refreshChatLists() })
  }, [])

  // 去抖 ref：防止高频 chat-refresh 导致请求风暴
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const reloadDebounced = useCallback(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(refreshChatLists, 500)
  }, [])

  // chat-refresh：列表可能要重拉。收到新消息不走这里——那条路就地改 store，不产生请求
  useEffect(() => {
    const offRefresh = on('chat:refresh', (payload) => {
      const type = payload?.type
      if (type === 'dm_notification' || type === 'unread_update' || type === 'message_sent') {
        reloadDebounced()
      }
    })

    // 置顶/取消置顶即时更新（不触发全量请求）
    const offPin = on('group:pin-changed', (d) => {
      if (d?.groupId) updateGroup(Number(d.groupId), { is_pinned: d.isPinned })
      if (d?.sessionId) updateSession(String(d.sessionId), { is_pinned: d.isPinned })
    })

    // 头像更新即时刷新
    const offAvatar = on('group:avatar-changed', (d) => {
      if (d?.groupId) {
        updateGroup(Number(d.groupId), { avatar_url: d.avatar_url, avatar_mode: d.avatar_mode || 'custom' })
      }
    })

    return () => {
      offRefresh()
      offPin()
      offAvatar()
      if (debounceRef.current) clearTimeout(debounceRef.current)
    }
  }, [reloadDebounced])

  // 保存折叠状态
  useEffect(() => { setCollapsed('pinned', pinnedCollapsed) }, [pinnedCollapsed])
  useEffect(() => { setCollapsed('groups', groupsCollapsed) }, [groupsCollapsed])
  useEffect(() => { setCollapsed('dm', dmCollapsed) }, [dmCollapsed])

  // ── 分组数据 ──

  // 当前打开的会话按已读呈现：在派生列表这一步清零，置顶区、未读合计与条目渲染同时生效
  const regularGroups = useMemo(() => groups
    .filter((g: any) => !g.name?.startsWith('DM:'))
    .map((g: Group) => conversationKey('group', g.id) === opened
      ? { ...g, unread_count: 0, has_mention: false }
      : g)
    .sort(sortByTime)
  , [groups, opened])

  const sortedDMSessions = useMemo(() => [...dmSessions]
    .map((s: DMSession) => conversationKey('dm', s.session_id) === opened
      ? { ...s, unread_count: 0 }
      : s)
    .sort(sortByTime)
  , [dmSessions, opened])

  // 置顶区：混合群聊和私信中 is_pinned 的项目，按时间排序
  const pinnedItems = useMemo(() => {
    const pinnedGroups = regularGroups.filter(g => g.is_pinned)
    const pinnedDMs = sortedDMSessions.filter(s => s.is_pinned)
    const all = [
      ...pinnedGroups.map(g => ({ kind: 'group' as const, data: g, lastMessageAt: g.last_message_at })),
      ...pinnedDMs.map(s => ({ kind: 'dm' as const, data: s, lastMessageAt: s.last_message_at })),
    ]
    all.sort((a, b) => sortByTime(a, b))
    return all
  }, [regularGroups, sortedDMSessions])

  // 非置顶的群聊
  const unpinnedGroups = useMemo(() => regularGroups.filter(g => !g.is_pinned), [regularGroups])
  // 非置顶的私信
  const unpinnedDMs = useMemo(() => sortedDMSessions.filter(s => !s.is_pinned), [sortedDMSessions])

  // ── 收起态：整栏收成一列头像 ──
  // 数据与展开时同源、同顺序（置顶 → 群聊 → 私信），不另建一份列表
  const railItems = useMemo(() => [
    ...pinnedItems.map(it => ({ ...it, section: 'pinned' as const })),
    ...unpinnedGroups.map(g => ({ kind: 'group' as const, data: g, lastMessageAt: g.last_message_at, section: 'groups' as const })),
    ...unpinnedDMs.map(s => ({ kind: 'dm' as const, data: s, lastMessageAt: s.last_message_at, section: 'dm' as const })),
  ], [pinnedItems, unpinnedGroups, unpinnedDMs])

  // 收起态按「置顶 / 群聊 / 私信」分段渲染：段与段之间那条线，就是展开态的分组标题
  const railSections = useMemo(() => {
    const out: Array<{ key: 'pinned' | 'groups' | 'dm'; items: typeof railItems }> = []
    for (const item of railItems) {
      const last = out[out.length - 1]
      if (last && last.key === item.section) last.items.push(item)
      else out.push({ key: item.section, items: [item] })
    }
    return out
  }, [railItems])

  /** 收起态里每一段的折叠状态与展开态共用（同一个 localStorage 键） */
  const railSectionMeta = (key: 'pinned' | 'groups' | 'dm') => {
    if (key === 'pinned') {
      return { label: t('chatlist:pinned'), collapsed: pinnedCollapsed, toggle: () => setPinnedCollapsed(v => !v) }
    }
    if (key === 'dm') {
      return { label: t('chatlist:dm'), collapsed: dmCollapsed, toggle: () => setDmCollapsed(v => !v) }
    }
    return { label: t('chatlist:groups'), collapsed: groupsCollapsed, toggle: () => setGroupsCollapsed(v => !v) }
  }

  /** 收起态的一个头像按钮：私信是圆的、群聊是圆角方块，描边跟着形状走 */
  const renderRailItem = (item: (typeof railItems)[number]) => {
    const key = item.kind === 'group' ? `g-${item.data.id}` : `dm-${item.data.session_id}`
    const active = item.kind === 'group'
      ? item.data.id === activeGroupId
      : item.data.session_id === activeSessionId
    const unread = item.data.unread_count || 0
    const mention = item.kind === 'group' ? item.data.has_mention : false
    // 免打扰未读在收起态也只显示红点，不显示数字
    const muted = isConversationMuted(item.data)
    // 收起态只有头像，title/aria-label 用「备注（原名）」，和列表里的口径一致
    const name = item.kind === 'group'
      ? displayName(item.data.remark, item.data.name)
      : displayName(item.data.remark, item.data.partner?.name)
    const shape = item.kind === 'dm' ? 'rounded-full' : 'rounded-control'
    return (
      // ui-standard-ignore: 收起态的头像按钮（方图，无文字）
      <button
        key={key}
        data-avatar-key={key}
        onClick={() => {
          onItemNavigate?.()
          navigate(item.kind === 'group'
            ? `/chat/gm/${item.data.id}`
            : `/chat/dm/${item.data.session_id}`)
        }}
        title={name}
        aria-label={name}
        className={'chatlist-rail-item relative shrink-0 transition-colors ' + shape + ' ' + (
          active ? 'is-active' : 'hover:bg-listHover'
        )}
      >
        {item.kind === 'group'
          ? <GroupAvatarGroup g={item.data} />
          : <DmAvatar session={item.data} />}
        {unread > 0 && (
          <span className={'chatlist-rail-unread absolute top-0 right-0 w-2 h-2 rounded-full ' + (mention || muted ? 'bg-rose-500' : 'bg-primary-500')} />
        )}
      </button>
    )
  }

  const rootRef = useRef<HTMLDivElement>(null)
  // 收起动画的起点：点收起之前把每个头像此刻的位置量下来，收起后按差值补一段 FLIP。
  // 只动 transform（合成器属性），不触发布局，也不逐帧重排列表，所以再长的列表也不掉帧。
  const railFromRef = useRef<Map<string, DOMRect>>(new Map())
  const captureRailOrigin = useCallback(() => {
    const from = new Map<string, DOMRect>()
    rootRef.current?.querySelectorAll('[data-avatar-key]').forEach((el) => {
      const key = el.getAttribute('data-avatar-key')
      if (key) from.set(key, el.getBoundingClientRect())
    })
    railFromRef.current = from
  }, [])

  useLayoutEffect(() => {
    if (!railCollapsed) return
    // 系统开了「减少动态效果」就不飞：直接落位
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return
    const from = railFromRef.current
    railFromRef.current = new Map()
    rootRef.current?.querySelectorAll('[data-avatar-key]').forEach((el) => {
      const key = el.getAttribute('data-avatar-key')
      const start = key ? from.get(key) : undefined
      // 起点在视口外的（长列表里滚下去那一截）不飞：它们本来就没被人看见，
      // 飞过来只是白算一遍，还可能在屏幕边缘留下杂乱轨迹
      if (start && (start.bottom < 0 || start.top > window.innerHeight)) return
      const end = el.getBoundingClientRect()
      if (!start) {
        // 展开时它被收在折叠分组里，没有起点：就地淡入，不做位移
        el.animate?.([{ opacity: 0 }, { opacity: 1 }], { duration: 160, easing: 'ease-out' })
        return
      }
      const dx = start.left - end.left
      const dy = start.top - end.top
      if (!dx && !dy) return
      el.animate?.(
        [{ transform: 'translate(' + dx + 'px, ' + dy + 'px)' }, { transform: 'translate(0, 0)' }],
        { duration: 220, easing: 'cubic-bezier(.25,.8,.3,1)' },
      )
    })
  }, [railCollapsed])

  // 未读总数：免打扰会话只显示红点，不计入分组合计
  const groupsUnreadTotal = useMemo(() => totalUnread(unpinnedGroups), [unpinnedGroups])
  const dmUnreadTotal = useMemo(() => totalUnread(unpinnedDMs), [unpinnedDMs])

  const lang = useLang()
  const t = useT()
  const { theme } = useTheme()

  const nothingSelected = !activeGroupId && !activeSessionId

  // ── 渲染单个群聊条目 ──
  const renderGroupItem = (g: Group, isActive: boolean) => (
    // ui-standard-ignore: 会话列表整行条目（头像+预览+角标），行高由内容决定，不是按钮形态
    <button
      key={`group-${g.id}`}
      data-avatar-key={`g-${g.id}`}
      onClick={() => {
        if (g.id === activeGroupId && mobileFullscreen) {
          onMobileBack?.()
        } else {
          onItemNavigate?.()
          navigate(`/chat/gm/${g.id}`)
        }
      }}
      className={`w-full text-left list-row list-active-bar text-sm transition-all duration-150 ${
        isActive
          ? 'is-active bg-listActive text-listActiveInk'
          : 'hover:bg-listHover text-textSecondary'
      }`}
    >
      <div className="flex items-center gap-2.5">
        <GroupAvatarGroup g={g} />
        <div className="flex-1 min-w-0">
          <div className="flex items-center justify-between">
            <div className="font-medium flex items-center gap-1 min-w-0">
              {g.is_pinned && <Pin size={10} className="text-primary-400 shrink-0" />}
              {g.is_federated && <Globe size={11} className="text-primary-400 shrink-0" />}
              <RemarkName remark={g.remark} name={g.name} className="truncate block" />
            </div>
            {unreadIndicator(g) !== 'none' && (unreadIndicator(g) === 'dot' ? (
              // 免打扰会话只亮红点，不显示数字，也不计入未读合计
              <span className="shrink-0 ml-1 w-2 h-2 rounded-full bg-rose-500 elev-sm" aria-label={t('chatlist:unreadDot')} />
            ) : (
              <span className={`shrink-0 ml-1 min-w-[18px] h-[18px] rounded-full flex items-center justify-center text-3xs font-bold text-white ${
                g.has_mention
                  ? 'bg-rose-500 elev-sm '
                  : 'bg-primary-500/80'
              }`}>
                {g.unread_count > 99 ? '99+' : g.unread_count}
              </span>
            ))}
          </div>
          <div className="text-2xs text-textMuted mt-0.5 flex items-center gap-1 min-w-0">
            {isConversationMuted(g) && <BellOff size={10} className="text-rose-400 shrink-0" />}
            {/* 免打扰照显：被点名是"叫我"，跟"别拿常规消息打扰我"不是一回事 */}
            {g.has_mention && (
              <span className="text-rose-400 font-medium shrink-0">{t('chatlist:atYou')}</span>
            )}
            <span className="min-w-0 flex-1" style={{ display: 'block' }}>
              <PreviewText
                text={g.last_message_preview}
                revokedName={g.last_message_revoked_name}
                placeholder={t('chatlist:noMessages')}
              />
            </span>
            {g.last_message_at && (
              <span className="shrink-0">{formatRelativeTime(g.last_message_at, lang)}</span>
            )}
          </div>
        </div>
      </div>
    </button>
  )

  // ── 渲染单个私信条目 ──
  const renderDMItem = (s: DMSession, isActive: boolean) => (
    // ui-standard-ignore: 会话列表整行条目（头像+预览+角标），行高由内容决定，不是按钮形态
    <button
      key={`dm-${s.session_id}`}
      data-avatar-key={`dm-${s.session_id}`}
      onClick={() => {
        if (s.session_id === activeSessionId && mobileFullscreen) {
          onMobileBack?.()
        } else {
          onItemNavigate?.()
          navigate(`/chat/dm/${s.session_id}`)
        }
      }}
      className={`w-full text-left list-row list-active-bar text-sm transition-all duration-150 ${
        isActive
          ? 'is-active bg-listActive text-listActiveInk'
          : 'hover:bg-listHover text-textSecondary'
      }`}
    >
      <div className="flex items-center gap-2.5">
        <DmAvatar session={s} />
        <div className="flex-1 min-w-0">
          <div className="flex items-center justify-between">
            <div className="font-medium flex items-center gap-1.5 min-w-0">
              {s.is_pinned && <Pin size={10} className="text-primary-400 shrink-0" />}
              {s.partner.type === 'system' && <ShieldAlert size={11} className="shrink-0 text-rose-400" />}
              {s.partner.type === 'ai' && <Bot size={11} className="shrink-0 text-mint-400" />}
              {s.is_federated && <Globe size={11} className="text-primary-400 shrink-0" />}
              <RemarkName remark={s.remark} name={s.partner.name} className="truncate" />
              {s.partner.status_text && (
                <span className="text-2xs font-medium truncate" style={s.partner.status_color
                  ? getStatusTextStyle(s.partner.status_color, theme === 'dark' ? BG_SURFACE_DARK : BG_SURFACE_LIGHT)
                  : undefined}>
                  · {s.partner.status_text}
                </span>
              )}
            </div>
            {unreadIndicator(s) !== 'none' && (unreadIndicator(s) === 'dot' ? (
              <span className="shrink-0 ml-1 w-2 h-2 rounded-full bg-rose-500 elev-sm" aria-label={t('chatlist:unreadDot')} />
            ) : (
              <span className="shrink-0 ml-1 min-w-[18px] h-[18px] rounded-full flex items-center justify-center text-3xs font-bold text-white bg-primary-500/80">
                {s.unread_count > 99 ? '99+' : s.unread_count}
              </span>
            ))}
          </div>
          <div className="text-2xs text-textMuted mt-0.5 flex items-center gap-1 min-w-0">
            {isConversationMuted(s) && <BellOff size={10} className="text-rose-400 shrink-0" />}
            <span className="min-w-0 flex-1" style={{ display: 'block' }}>
              <PreviewText
                text={s.last_message_preview}
                revokedName={s.last_message_revoked_name}
                placeholder={t('chatlist:noMessages')}
              />
            </span>
            {s.last_message_at && (
              <span className="shrink-0">{formatRelativeTime(s.last_message_at, lang)}</span>
            )}
          </div>
        </div>
      </div>
    </button>
  )

  return (
    <div ref={rootRef} className={`chatlist-surface${railCollapsed ? ' is-rail' : ''} w-full border-r border-border shrink-0 flex-col flex h-full ${
      hideOnMobile && !nothingSelected ? 'hidden' : 'flex'
    }`}>
      {railCollapsed ? (
        <>
          {/* 收起态：只剩一列头像。头像组件本身不变，群头像三种模式与私信头像都原样缩到 36px；
              主题 CSS 可通过 .chatlist-surface.is-rail 与 .chatlist-rail-* 覆盖竖栏、分隔线、折叠按钮与选中框。 */}
          <div className="chatlist-rail-head top-bar h-14 flex items-center justify-center shrink-0">
            <button
              onClick={onCollapse}
              className="icon-btn-sm text-textMuted hover:text-textPrimary"
              title={t('common:expand')}
              aria-label={t('common:expand')}
            >
              <ChevronRight size={16} />
            </button>
          </div>
          <div className="chatlist-rail-body flex-1 min-h-0 w-full overflow-y-auto overflow-x-hidden scroll-floor flex flex-col items-center gap-1 py-1">
            {railSections.map((section, si) => {
              const meta = railSectionMeta(section.key)
              return (
                <Fragment key={section.key}>
                  <div className="chatlist-rail-section w-full shrink-0">
                    {/* 分组线拉通整栏；线下面一层竖向渐变淡出到栏底色，表示「这一组从这里开始」 */}
                    {si > 0 && <div className="chatlist-rail-divider w-full h-px" />}
                    {/* ui-standard-ignore: 收起态的分组线折叠开关，整条线可点，不是按钮形态 */}
                    <button
                      onClick={meta.toggle}
                      aria-expanded={!meta.collapsed}
                      title={meta.label}
                      aria-label={meta.label}
                      className="chatlist-rail-fold w-full h-5 flex items-center justify-center bg-gradient-to-b from-border/50 to-transparent text-textMuted hover:text-textSecondary transition-colors"
                    >
                      {meta.collapsed ? <ChevronRight size={10} /> : <ChevronDown size={10} />}
                    </button>
                  </div>
                  {!meta.collapsed && section.items.map(renderRailItem)}
                </Fragment>
              )
            })}
          </div>
        </>
      ) : (
      <>
      {/* 标题 */}
      <div className="top-bar top-bar-nav h-14 font-medium text-sm flex items-center gap-2 text-textPrimary shrink-0">
        <MobileMenuButton />
        <span>{t('chatlist:chat')}</span>
        <div className="relative ml-auto top-bar-actions top-bar-actions--edge top-bar-actions--icon-group">
        {onCollapse && (
          <button
            onClick={() => { captureRailOrigin(); onCollapse?.() }}
            // 显示与否完全由调用方传不传 onCollapse 决定（窄屏、列表页铺满时都不传）。
            // 这里再写一次 md: 断点，就等于把「有没有第二栏」又判了一遍，两处会走偏。
            className="icon-btn-sm text-textMuted hover:text-textPrimary"
            title={t('common:collapse')}
            aria-label={t('common:collapse')}
          >
            <ChevronLeft size={16} />
          </button>
        )}
        <button
          onClick={() => setShowPlusMenu(!showPlusMenu)}
          className="icon-btn"
          title={t('chatlist:createNewGroup')}
          aria-label={t('chatlist:createNewGroup')}
        >
          <Plus size={16} />
        </button>
        {showPlusMenu && (
          <>
            <div className="fixed inset-0 z-drawer" onClick={() => setShowPlusMenu(false)} />
            <MenuPanel className="absolute right-0 top-full mt-1 w-36 py-1 z-modal">
                <MenuItem
                  onClick={() => { setShowPlusMenu(false); onCreateGroup() }}
                  className="flex items-center gap-2.5 px-3.5 py-2.5 text-sm"
                >
                  <Users size={15} />
                  {t('chatlist:createGroup')}
                </MenuItem>
                <MenuItem
                  onClick={() => { setShowPlusMenu(false); onAddFriend() }}
                  className="flex items-center gap-2.5 px-3.5 py-2.5 text-sm"
                >
                  <UserPlus size={15} />
                  {t('list:add')}
                </MenuItem>
              </MenuPanel>
            </>
          )}
        </div>
      </div>

      {/* pb-nav：会话列表自己滚动，底部要给悬浮导航留出余量（见 index.css） */}
      <div className="flex-1 overflow-y-auto py-1 pb-nav">
        {/* ── 置顶区 ── */}
        {pinnedItems.length > 0 && (
          <>
            <CollapsibleHeader
              label={t('chatlist:pinned')}
              collapsed={pinnedCollapsed}
              onToggle={() => setPinnedCollapsed(v => !v)}
            />
            {!pinnedCollapsed && (
              <div>
                {pinnedItems.map(item => {
                  if (item.kind === 'group') {
                    const g = item.data as Group
                    return renderGroupItem(g, g.id === activeGroupId)
                  } else {
                    const s = item.data as DMSession
                    return renderDMItem(s, s.session_id === activeSessionId)
                  }
                })}
              </div>
            )}
          </>
        )}

        {/* ── 群聊区 ── */}
        <CollapsibleHeader
          label={t('chatlist:groups')}
          collapsed={groupsCollapsed}
          onToggle={() => setGroupsCollapsed(v => !v)}
          unreadCount={groupsUnreadTotal}
        />
        {!groupsCollapsed && (
          unpinnedGroups.length === 0 ? (
            listsStatus === 'loading' ? null : listsStatus === 'error' ? (
              <div className="px-3 pt-2">
                <EmptyState
                  icon={MessageCircle}
                  title={t('chatlist:loadFailed')}
                  description={t('chatlist:loadFailedHint')}
                  action={{ label: t('chatlist:retry'), onClick: retryChatLists }}
                />
              </div>
            ) : (
              <div className="px-3 pt-2">
                <EmptyState icon={MessageCircle} title="暂无群聊" description="新建一个群聊开始聊天吧" />
              </div>
            )
          ) : (
            unpinnedGroups.map(g => renderGroupItem(g, g.id === activeGroupId))
          )
        )}

        {/* ── 私信区 ── */}
        <CollapsibleHeader
          label={t('chatlist:dm')}
          collapsed={dmCollapsed}
          onToggle={() => setDmCollapsed(v => !v)}
          unreadCount={dmUnreadTotal}
        />
        {!dmCollapsed && (
          unpinnedDMs.length === 0 ? (
            listsStatus === 'loading' ? null : listsStatus === 'error' ? (
              <div className="px-3 pt-2">
                <EmptyState
                  icon={Inbox}
                  title={t('chatlist:loadFailed')}
                  description={t('chatlist:loadFailedHint')}
                  action={{ label: t('chatlist:retry'), onClick: retryChatLists }}
                />
              </div>
            ) : (
              <div className="px-3 pt-2">
                <EmptyState icon={Inbox} title="暂无私信" description="和好友或 AI 开始私聊吧" />
              </div>
            )
          ) : (
            unpinnedDMs.map(s => renderDMItem(s, s.session_id === activeSessionId))
          )
        )}
      </div>
      </>
      )}
    </div>
  )
})
export default ChatSidebar
