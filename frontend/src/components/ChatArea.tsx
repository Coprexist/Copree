import { useState, useEffect, useRef, type CSSProperties } from 'react'
import { emit, on } from '../utils/events'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import ChatView from './ChatView'
import ChatSidebar from './ChatSidebar'
import DMChatView from './DMChatView'
import GroupSettingsPanel from './GroupSettingsPanel'
import { GroupAvatarHeader } from './GroupAvatar'
import ChatHeader from './shared/ChatHeader'
import RemarkName from './RemarkName'
import { CHAT_HEADER_INSET } from './shared/chatHeaderInset'
import ProfileCard from './ProfileCard'
import SearchOverlay from './SearchOverlay'
import { Bell, BellOff, UserPlus, Settings, Bot, User, Globe, X, Check, AlertTriangle, Search } from 'lucide-react'
import { useT } from '../i18n/I18nContext'
import { useResizableSidebar } from '../hooks/useResizableSidebar'
import { useRailCollapsed, RAIL_COLLAPSED_WIDTH as RAIL_W } from '../hooks/useRailCollapsed'
import { useChatSidebarPrefs, useResidentSidebar, useRoomySidebar } from '../hooks/useChatSidebarLayout'
import { resolveSidebarMode } from '../utils/chatSidebarMode'
import { refreshChatLists, updateGroup, useChatLists } from '../hooks/useChatLists'
import { isEmbedded } from '../embed/bridge'
import { Dialog } from './ui'

/** 嵌入模式（?embed=1）：隐藏聊天列表侧边栏，只渲染对话区，导航由宿主提供 */
const EMBED = isEmbedded()

interface Group {
  id: number
  name: string
  owner_type: string
  owner_id: number
  is_vector_accelerated: boolean
  announcement: string | null
  speak_limit_per_minute: number
  speak_limit_window_seconds: number
  is_paused: boolean
  is_pinned?: boolean
  concurrent_ai_limit: number
  my_role: string
  unread_count: number
  has_mention: boolean
  last_message_preview: string | null
  dnd_until: string | null
  created_at: string | null
  member_count: number
  online_count: number
  avatar_mode?: string
  avatar_url?: string | null
  include_ai_in_avatar?: boolean
  is_federated?: boolean
  remark?: string
  // 发现与入群三开关（GET /groups 已返回；可选是为了兼容旧缓存数据）
  searchable?: boolean
  auto_approve_join?: boolean
  approve_invites?: boolean
  // 外部通道（QQ）相关：群名是否跟随通道、接没接通道、通道叫什么
  name_from_channel?: boolean
  channel_bound?: boolean
  channel_labels?: string[]
}

interface ChatAreaProps {
  groupId: number | null
  dmSessionId: string | null
}

export default function ChatArea({ groupId, dmSessionId }: ChatAreaProps) {
  const t = useT()
  const lists = useChatLists()
  // 从详情返回列表页会重新挂载本组件：先用会话列表缓存垫上，否则会先画一屏空列表再等请求
  const [groups, setGroups] = useState<Group[]>(() => (lists.groups as Group[]) || [])
  const [showCreateGroup, setShowCreateGroup] = useState(false)
  const [showInvite, setShowInvite] = useState(false)
  const [showSettings, setShowSettings] = useState(false)
  const [profileGroup, setProfileGroup] = useState<Group | null>(null)
  const [showAddFriend, setShowAddFriend] = useState(false)
  const navigate = useNavigate()


  const sidebarRef = useRef<HTMLDivElement>(null)
  // 世界门要盖住整个群聊面板（含面板顶部的标题栏），所以把面板节点交给 ChatView 当浮层宿主。
  // 用 state 而不是 ref：首次渲染时 ref.current 还是空，浮层拿不到宿主
  const [groupPanelEl, setGroupPanelEl] = useState<HTMLDivElement | null>(null)
  const { sidebarWidth, handleResizeStart } = useResizableSidebar('chat_sidebar_width', sidebarRef)
  // 聊天列表收起：和管理页、设置页、DSH 共用一份存法
  // 两个门槛都来自 media query 订阅（跨断点会重渲，不在渲染里读 window.innerWidth）
  const resident = useResidentSidebar()
  const roomy = useRoomySidebar()

  // 平板与桌面**各记各的收起状态**：共用一份时，桌面展开过会把平板也带成「展开」，
  // 于是平板一进来列表就铺满（实测踩过两次）。平板没存过时默认收起成头像列。
  const [collapsed, toggleRail] = useRailCollapsed(
    roomy ? 'chat_sidebar_collapsed' : 'chat_sidebar_collapsed_tablet',
    !roomy,
  )

  // 加载群聊列表
  useEffect(() => {
    // 首屏数据到位 = 进入平台的过场可以撤幕了。网慢时这个请求慢，紫幕就多挡一会儿，
    // 总比提前撤幕露出一片空列表好（成功失败都算「这一轮结束了」，所以放 finally）。
    api.get('/groups')
      .then(setGroups)
      .catch(console.error)
      .finally(() => emit('app:data-ready'))
  }, [])

  // 首次进入时缓存还是空的：等它到了再接一次。只在本地为空时接，别盖掉在线数、免打扰这些乐观更新
  useEffect(() => {
    if (groups.length === 0 && lists.groups.length > 0) setGroups(lists.groups as Group[])
  }, [lists.groups, groups.length])

  // 监听群设置面板发出的邀请事件
  useEffect(() => on('invite:open', () => setShowInvite(true)), [])

  // 监听在线状态变化 → 更新群列表中的 online_count
  useEffect(() => on('online-count:changed', (payload) => {
    if (!payload?.data?.group_id) return
    setGroups((prev) => prev.map((g) => {
      if (g.id !== payload.data!.group_id) return g
      const delta = payload.type === 'user_online' ? 1 : -1
      return { ...g, online_count: Math.max(0, (g.online_count || 0) + delta) }
    }))
  }), [])

  const currentGroup = groups.find((g) => g.id === groupId)

  const hasActiveConversation = !!(groupId || dmSessionId)

  const { visibility, expand } = useChatSidebarPrefs()

  // 窄屏：抽屉开/关（跟路由自动走，不记忆）。常驻：收起/展开（记在 localStorage）
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(() => {
    return !hasActiveConversation && !resident
  })
  const sidebarOpen = resident ? !collapsed : mobileSidebarOpen

  /**
   * 这一页是列表页还是对话页——先于形态判定：
   *   /chat（没有选中会话）= **列表页**，列表就是这一页的主体；
   *   /chat/:id          = **对话页**，列表才有 rail / push / overlay / hidden 这回事。
   */
  const listPage = !hasActiveConversation

  /**
   * 形态只在 chatSidebarMode 里算一次，组件这边照着画。
   * 以前容器用 fillList、内容用 mode，两个判断源各算一遍——
   * 平板列表页于是变成「铺满的容器里一条居中的头像列」（fillList=true 但 mode='rail'）。
   * 现在列表页铺满就是 mode='full' 这一种形态，rail 不可能同时成立。
   */
  const mode = resolveSidebarMode({ resident, roomy, visibility, expand, open: sidebarOpen, listPage })
  const fillList = mode === 'full'

  // 活跃对话状态变化时，自动切换移动端侧边栏
  useEffect(() => {
    // 只有窄屏需要跟着路由自动开合；常驻时不改用户手动收起的状态
    if (resident) return
    setMobileSidebarOpen(!hasActiveConversation)
  }, [hasActiveConversation, resident])

  /** 浮层打开时点遮罩关闭：常驻档是「收起」，抽屉档是「关掉」 */
  const closeOverlay = () => {
    if (resident) { if (!collapsed) toggleRail() } else setMobileSidebarOpen(false)
  }

  return (
    <div className="flex h-full relative">
      {/* 统一侧边栏：群聊 + 私信列表（桌面端可拖拽调整宽度；嵌入模式隐藏，由宿主导航） */}
      {/* 浮层的遮罩：面板 z-drawer(40) 盖在它上面，点空白处收起列表 */}
      {!listPage && mode === 'overlay' && (
        <div className="absolute inset-0 z-overlay bg-black/40" onClick={closeOverlay} />
      )}
      {!EMBED && (
      <div
        ref={sidebarRef}
        // 形态由 resolveSidebarMode 决定，这里只照着画：push/rail 占布局、
        // overlay 浮在上面、hidden 滑到屏幕外（保留平移，返回时才有动画）。
        // 宽度只在占布局时设——浮层同时改 width 会触发重排，把 transform 过渡的帧吃掉。
        // 浮层是**一条 left 面板**（宽 200–500，默认 320），不是铺满整屏——
        // 铺满就成了「拉通」，用户看到的是一整屏列表而不是盖在聊天上的抽屉。
        // 收起态滑到屏幕外时也保留同样的宽度，滑出距离才和它一致。
        className={`shrink-0 transition-transform duration-200 ease-out ${
          fillList
            ? 'relative w-full'
            : mode === 'push' || mode === 'rail'
              ? 'relative'
              : mode === 'overlay'
                ? 'absolute inset-y-0 left-0 z-drawer translate-x-0 elev-2xl '
                : 'absolute inset-y-0 left-0 -translate-x-full pointer-events-none'
        }`}
        style={fillList ? undefined
          : mode === 'rail' ? { width: RAIL_W } : { width: sidebarWidth }}
      >
        <ChatSidebar
          activeGroupId={groupId}
          activeSessionId={dmSessionId}
          onCreateGroup={() => setShowCreateGroup(true)}
          onAddFriend={() => setShowAddFriend(true)}
          // 显隐交给 translate-x 控制：留 hidden 会让列表内容在滑出动画开始前就消失
          hideOnMobile={false}
          onMobileBack={mode === 'overlay' && !resident ? () => setMobileSidebarOpen(false) : undefined}
          mobileFullscreen={mode === 'overlay' && !resident}
          // 窄屏没有「收起成头像列」这回事；列表页整页就是列表，也没有，
          // 所以这两种情况都不给收起按钮
          onCollapse={resident && !fillList ? toggleRail : undefined}
          railCollapsed={mode === 'rail'}
          // 浮层展开时点了另一个会话：先收起再跳，别把面板盖在聊天上带过去。
          // 列表页不在此列——那一页的列表本来就不收起
          onItemNavigate={!listPage && mode === 'overlay' ? closeOverlay : undefined}
        />
        {/* 拖拽手柄（仅桌面端；收起后没有宽度可拖） */}
        {mode === 'push' && (
          <div
            className="absolute top-0 -right-1.5 w-1.5 h-full cursor-col-resize hover:bg-primary-400/30 active:bg-primary-400/50 transition-colors z-overlay"
            onMouseDown={handleResizeStart}
          />
        )}
      </div>
      )}

      {/* ── 右侧主区域 ──
          窄档的列表页整页只有列表（mode === 'full'），右侧不渲染：否则离屏的 DMChatView
          仍会挂载 ChatView 与它自己的 MobileScrollbar，和列表的滚动条叠成两条。
          桌面的列表页仍然是「列表 + 右侧空态」两栏，和改动前一模一样。 */}
      {fillList ? null : !hasActiveConversation ? (
        <div className="chat-canvas flex flex-1 items-center justify-center bg-canvas relative">
          <div className="text-center px-4">
            <MessageBubblePlaceholder />
            <p className="mt-4 text-base md:text-lg text-textSecondary font-medium">{t('chat:selectConversation')}</p>
            {groups.length === 0 ? (
              <button
                onClick={() => setShowCreateGroup(true)}
                className="btn btn-md btn-primary mt-5 elev-lg "
              >
                {t('chat:createFirstGroup')}
              </button>
            ) : (
              <p className="mt-2 text-xs text-textMuted">{t('chat:selectFromListHint')}</p>
            )}
          </div>
        </div>
      ) : groupId ? (
        /* ── 群聊 ──
           头部浮在消息上（见 shared/ChatHeader）：容器声明让位量 --header-inset，
           消息从条底下滚过去，滚动区顶部留白按它让 */
        <div
          ref={setGroupPanelEl}
          className="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden relative"
          style={{ '--header-inset': CHAT_HEADER_INSET } as CSSProperties}
        >
          <ChatHeader
            // 非桌面（<1024）的对话页都给返回：一键回列表页。
            // 桌面上两栏并排、列表一直在，不需要。
            onBack={roomy ? undefined : () => navigate('/chat')}
            backTitle={t('chat:sessionList')}
            avatar={currentGroup ? <GroupAvatarHeader g={currentGroup} onClick={() => setProfileGroup(currentGroup)} /> : null}
            title={currentGroup
              ? <><span className="text-textMuted"># </span><RemarkName remark={currentGroup.remark} name={currentGroup.name} /></>
              : '# ' + t('chat:loading')}
            chips={currentGroup?.is_federated ? (
              <span className="chip chip-primary shrink-0" title={t('chat:federatedGroup')}>
                <Globe size={11} />
                {t('chat:federated')}
              </span>
            ) : null}
            status={
              // 状态一律「圆点 + 文案」（ui_system §5）
              <span className={'inline-flex items-center gap-1 ' + ((currentGroup?.online_count ?? 0) === 0 ? 'text-textMuted' : 'text-mint-400')}>
                <span className={'w-1.5 h-1.5 rounded-full ' + ((currentGroup?.online_count ?? 0) === 0 ? 'bg-textMuted' : 'bg-mint-400')} />
                {t('chat:onlineCount')}: {currentGroup?.online_count ?? 0}
              </span>
            }
            actions={<>
              <button onClick={() => emit('chat:search:open')} className="icon-btn" title={t('chat:searchMessages')} aria-label={t('chat:searchMessages')}>
                <Search size={18} />
              </button>
              <button onClick={() => setShowInvite(true)} className="icon-btn" title={t('chat:inviteMembers')}>
                <UserPlus size={18} />
              </button>
              <button
                onClick={async () => {
                  if (!currentGroup) return
                  try {
                    if (currentGroup.dnd_until) {
                      await api.post('/groups/' + currentGroup.id + '/dnd/cancel')
                      setGroups(prev => prev.map(g => g.id === currentGroup.id ? { ...g, dnd_until: null } : g))
                      updateGroup(currentGroup.id, { dnd_until: null })
                    } else {
                      await api.post('/groups/' + currentGroup.id + '/dnd', { group_id: currentGroup.id, duration_minutes: null })
                      setGroups(prev => prev.map(g => g.id === currentGroup.id ? { ...g, dnd_until: 'permanent' } : g))
                      updateGroup(currentGroup.id, { dnd_until: 'permanent' })
                    }
                  } catch { /* 通道对免打扰不该让整条头部失灵 */ }
                }}
                className={'icon-btn' + (currentGroup?.dnd_until ? ' is-alert' : '')}
                title={currentGroup?.dnd_until ? t('chat:unmute') : t('chat:mute')}
              >
                {currentGroup?.dnd_until ? <BellOff size={18} /> : <Bell size={18} />}
              </button>
              {currentGroup && (
                <button onClick={() => setShowSettings(true)} className="icon-btn" title={t('chat:groupSettings')}>
                  <Settings size={18} />
                </button>
              )}
            </>}
          />
          <ChatView conversationType="group" conversationId={groupId} myRole={currentGroup?.my_role} overlayHost={groupPanelEl} />
        </div>
      ) : (
        /* ── 私信 ── */
        <div className="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden">
          {/* 手机端返回必须真的回到列表路由：只把侧栏抽屉打开的话 URL 还停在
              /chat/dm/<id>，Layout 据此判定「聊天详情」而不渲染底部导航 —— 用户看到的
              就是"回到列表了，但下面的导航不见了"。改走 navigate 后，
              hasActiveConversation 变空，下面的 effect 会自己把侧栏全屏铺开 */}
          {/* 与群聊同一条判据：非桌面都给返回 */}
          <DMChatView sessionId={dmSessionId!}
            onMobileBack={roomy ? undefined : () => navigate('/chat')} />
        </div>
      )}

      {/* 添加好友弹窗 */}
      {showAddFriend && (
        <Dialog onClose={() =>  setShowAddFriend(false)} className="flex items-center justify-center">
          <div
            className="bg-elevated border border-border rounded-dialog p-6 w-full max-w-md mx-4 elev-2xl  pb-[calc(env(safe-area-inset-bottom)+1rem)] md:pb-6"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-lg font-semibold text-textPrimary">{t('list:add')}</h2>
              <button onClick={() => setShowAddFriend(false)} className="icon-btn icon-btn-sm" aria-label={t('common:close')} title={t('common:close')}>
                <X size={18} />
              </button>
            </div>
            <SearchOverlay />
          </div>
        </Dialog>
      )}

      {profileGroup && (
        <ProfileCard
          entityType="group"
          entityId={profileGroup.id}
          entityName={profileGroup.name}
          avatar_url={profileGroup.avatar_url}
          onClose={() => setProfileGroup(null)}
        />
      )}

      {/* 创建群聊弹窗 */}
      {showCreateGroup && (
      <CreateGroupModal
          onClose={() => setShowCreateGroup(false)}
          onCreated={(newGroup) => {
            setShowCreateGroup(false)
            setGroups((prev) => [...prev, newGroup])
            // 侧栏那份列表要跟上（它平时靠事件增量更新，新群这件事只有这里知道）
            refreshChatLists()
            navigate(`/chat/gm/${newGroup.id}`)
          }}
        />
      )}

      {/* 邀请成员弹窗 */}
      {showInvite && (
        <InviteMemberModal
          groupId={groupId!}
          onClose={() => setShowInvite(false)}
        />
      )}

      {/* 群设置面板 */}
      {showSettings && currentGroup && (
        <GroupSettingsPanel
          // 整份透传：面板要用的字段由服务端那份 JSON 说了算。这里手抄字段清单，
          // 就等于每次加设置项都得记得回来补一笔——漏一个的表现正是"设置项没出现"
          group={{
            ...currentGroup,
            is_pinned: currentGroup.is_pinned ?? false,
            avatar_mode: currentGroup.avatar_mode || 'default',
            include_ai_in_avatar: currentGroup.include_ai_in_avatar ?? true,
            searchable: currentGroup.searchable ?? false,
            auto_approve_join: currentGroup.auto_approve_join ?? true,
            approve_invites: currentGroup.approve_invites ?? false,
          }}
          onClose={() => setShowSettings(false)}
          onUpdate={(updated) => {
            setGroups((prev) =>
              prev.map((g) => (g.id === currentGroup.id ? { ...g, ...updated } : g))
            )
          }}
          onLeave={() => {
            setShowSettings(false)
            setGroups((prev) => prev.filter((g) => g.id !== currentGroup.id))
            // 退群/解散之后侧栏那份列表要把它去掉（列表平时靠增量更新，这件事只有这里知道）
            refreshChatLists()
            navigate('/chat')
          }}
        />
      )}
    </div>
  )
}

function MessageBubblePlaceholder() {
  return (
    <svg className="mx-auto" width="80" height="80" viewBox="0 0 80 80" fill="none">
      <rect x="10" y="15" width="60" height="45" rx="12" className="fill-elevated" />
      <circle cx="30" cy="37" r="8" className="fill-border" />
      <circle cx="50" cy="37" r="8" className="fill-border" />
    </svg>
  )
}

function CreateGroupModal({
  onClose,
  onCreated,
}: {
  onClose: () => void
  onCreated: (group: Group) => void
}) {
  const t = useT()
  const [name, setName] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  // 成员搜索
  interface SearchResult { id: number; type: 'human' | 'ai'; name: string; state?: string }
  const [memberQuery, setMemberQuery] = useState('')
  const [memberResults, setMemberResults] = useState<SearchResult[]>([])
  const [memberSearchLoading, setMemberSearchLoading] = useState(false)
  const [selectedMembers, setSelectedMembers] = useState<Map<string, SearchResult>>(new Map())

  useEffect(() => {
    if (memberQuery.length < 1) { setMemberResults([]); return }
    const timer = setTimeout(async () => {
      setMemberSearchLoading(true)
      try {
        const data = await api.get<{ results: SearchResult[] }>(`/search?q=${encodeURIComponent(memberQuery)}`)
        setMemberResults(data.results)
      } catch { /* ignore */ }
      finally { setMemberSearchLoading(false) }
    }, 300)
    return () => clearTimeout(timer)
  }, [memberQuery])

  const toggleMember = (r: SearchResult) => {
    const key = `${r.type}:${r.id}`
    setSelectedMembers(prev => {
      const next = new Map(prev)
      if (next.has(key)) next.delete(key)
      else next.set(key, r)
      return next
    })
  }
  const removeMember = (key: string) => {
    setSelectedMembers(prev => { const next = new Map(prev); next.delete(key); return next })
  }

  const canCreate = name.trim() && selectedMembers.size > 0 && !loading

  const handleCreate = async () => {
    if (!canCreate) return
    setLoading(true)
    setError('')
    try {
      const initialMembers = Array.from(selectedMembers.values()).map(m => ({ type: m.type, id: m.id }))
      const newGroup = await api.post('/groups', { name: name.trim(), initial_members: initialMembers })
      onCreated(newGroup)
    } catch (err: any) {
      setError(err.message || t('chat:createFailed'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <Dialog onClose={onClose} className="flex items-center justify-center">
      <div
        className="bg-elevated border border-border rounded-dialog p-6 w-full max-w-md mx-4 elev-2xl "
        onClick={(e) => e.stopPropagation()}
      >
        <h2 className="text-lg font-semibold mb-4 text-textPrimary">{t('chat:createNewGroup')}</h2>
        <div className="mb-3">
          <label className="block text-xs font-medium mb-1.5 text-textSecondary">{t('chat:groupName')}</label>
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleCreate()}
            className="field field-lg w-full"
            placeholder={t('chat:groupNamePlaceholder')}
            autoFocus
          />
        </div>

        {/* 成员搜索 */}
        <div className="mb-2">
          <label className="block text-xs font-medium mb-1.5 text-textSecondary">
            {t('chat:addMembers')} <span className="text-rose-400">*</span>
          </label>
          <input
            type="text" value={memberQuery}
            onChange={(e) => setMemberQuery(e.target.value)}
            className="field w-full"
            placeholder={t('chat:searchMembers')}
          />
          {memberResults.length > 0 && (
            <div className="mt-1 border border-border rounded-card bg-canvas max-h-40 overflow-y-auto">
              {memberResults.map(r => {
                const key = `${r.type}:${r.id}`
                const sel = selectedMembers.has(key)
                return (
                  // ui-standard-ignore: 成员搜索结果行（整行可点，含勾选框），不是按钮形态
                  <button key={key} onClick={() => toggleMember(r)}
                    className={`w-full flex items-center gap-2 px-3 py-2 text-sm text-left hover:bg-elevated transition-colors ${sel ? 'bg-primary-500/10' : ''}`}>
                    <span className={`w-4 h-4 rounded border-2 flex items-center justify-center shrink-0 ${sel ? 'bg-primary-500 border-primary-500' : 'border-border'}`}>
                      {sel && <Check size={10} className="text-white" />}
                    </span>
                    <span className="text-textPrimary truncate flex-1">{r.name}</span>
                    <span className="text-3xs text-textMuted shrink-0">{r.type === 'ai' ? 'AI' : t('chat:human')}</span>
                  </button>
                )
              })}
            </div>
          )}
          {memberSearchLoading && <div className="mt-1 text-xs text-textMuted">{t('common:searching')}...</div>}
        </div>

        {/* 已选成员 */}
        {selectedMembers.size > 0 && (
          <div className="flex flex-wrap gap-1.5 mb-3">
            {Array.from(selectedMembers.entries()).map(([key, r]) => (
              <span key={key} className="inline-flex items-center gap-1 px-2 py-1 bg-primary-500/10 border border-primary-500/20 rounded-control text-xs text-textPrimary">
                {r.type === 'ai' ? <Bot size={10} className="text-mint-400" /> : <User size={10} className="text-primary-400" />}
                {r.name}
                <button onClick={() => removeMember(key)} className="ml-0.5 hover:text-rose-400 transition-colors"><X size={12} /></button>
              </span>
            ))}
          </div>
        )}

        {error && <div className="text-sm text-rose-400 mb-3">{error}</div>}
        <div className="flex gap-2 mt-4">
          <button
            onClick={onClose}
            className="btn btn-md btn-outline flex-1"
          >
            {t('common:cancel')}
          </button>
          <button
            onClick={handleCreate}
            disabled={!canCreate}
            className="btn btn-md btn-primary flex-1"
          >
            {loading ? t('chat:creating') : t('chat:create')}
          </button>
        </div>
      </div>
    </Dialog>
  )
}

function InviteMemberModal({
  groupId,
  onClose,
}: {
  groupId: number
  onClose: () => void
}) {
  const t = useT()
  interface SearchResult {
    id: number
    type: 'human' | 'ai'
    name: string
    state?: string
  }

  const [query, setQuery] = useState('')
  const [results, setResults] = useState<SearchResult[]>([])
  const [searchLoading, setSearchLoading] = useState(false)
  // 好友预加载（空输入时显示；滚动到底加载更多）
  const [friends, setFriends] = useState<SearchResult[]>([])
  const [friendsOffset, setFriendsOffset] = useState(0)
  const [friendsLoading, setFriendsLoading] = useState(false)
  const [, setFriendsHasMore] = useState(true)
  const friendsLoadingRef = useRef(false)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [selectedEntries, setSelectedEntries] = useState<Map<string, SearchResult>>(new Map())
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState<string[]>([])
  const [showManual, setShowManual] = useState(false)
  const [manualType, setManualType] = useState<'ai' | 'human'>('ai')
  const [manualId, setManualId] = useState('')

  const loadFriends = async (reset = false) => {
    if (friendsLoadingRef.current) return
    friendsLoadingRef.current = true
    setFriendsLoading(true)
    try {
      const offset = reset ? 0 : friendsOffset
      const data = await api.get<
        { id: number; friend_type: string; friend_id: number; friend_name: string; state?: string }[]
      >(`/friends?limit=30&offset=${offset}`)
      const items: SearchResult[] = (Array.isArray(data) ? data : []).map((f) => ({
        id: f.friend_id,
        type: (f.friend_type === 'ai' ? 'ai' : 'human') as 'human' | 'ai',
        name: f.friend_name, state: f.state,
      }))
      setFriends((prev) => (reset ? items : [...prev, ...items]))
      setFriendsOffset(offset + items.length)
      setFriendsHasMore(items.length >= 30)
    } catch { /* ignore */ } finally {
      friendsLoadingRef.current = false
      setFriendsLoading(false)
    }
  }
  // 空输入 → 预加载好友；清空搜索时重置
  useEffect(() => {
    if (query.length < 1) loadFriends(true)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query])

  // 防抖搜索
  useEffect(() => {
    if (query.length < 1) {
      setResults([])
      return
    }
    const timer = setTimeout(async () => {
      setSearchLoading(true)
      try {
        const data = await api.get<{ results: SearchResult[] }>(
          `/search?q=${encodeURIComponent(query)}`
        )
        setResults(data.results)
      } catch {
        // 静默失败
      } finally {
        setSearchLoading(false)
      }
    }, 300)
    return () => clearTimeout(timer)
  }, [query])

  const toggleMember = (r: SearchResult) => {
    const key = `${r.type}:${r.id}`
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(key)) {
        next.delete(key)
        setSelectedEntries((prevEntries) => {
          const nextEntries = new Map(prevEntries)
          nextEntries.delete(key)
          return nextEntries
        })
      } else {
        next.add(key)
        setSelectedEntries((prevEntries) => new Map(prevEntries).set(key, r))
      }
      return next
    })
  }

  const handleInviteSelected = async () => {
    if (selected.size === 0) return
    setLoading(true)
    setError('')
    setSuccess([])
    const ok: string[] = []
    const failedNames: string[] = []
    for (const key of selected) {
      const [member_type, idStr] = key.split(':')
      const member_id = parseInt(idStr)
      try {
        const res = await api.post(`/groups/${groupId}/invite`, { member_type, member_id })
        const entry = selectedEntries.get(key)
        const name = entry?.name || `${member_type}:${idStr}`
        if (res.method === 'invitation') {
          ok.push(`${name} ${t('chat:invitationSent')}`)
        } else {
          ok.push(`${name} ${t('chat:joined')}`)
        }
      } catch (err: any) {
        const entry = selectedEntries.get(key)
        const name = entry?.name || `${member_type}:${idStr}`
        const msg = err.message || t('chat:inviteFailed')
        const reason = msg.includes('已在群聊') || msg.includes('already') ? t('chat:alreadyInGroup') : msg
        failedNames.push(`${name} ${reason}`)
      }
    }
    setSuccess(ok)
    if (ok.length === selected.size) {
      setTimeout(onClose, 1200)
    } else if (ok.length === 0) {
      setError(failedNames.join('；'))
    } else {
      setError(failedNames.join('；'))
    }
    setLoading(false)
  }

  const handleManualInvite = async () => {
    const id = parseInt(manualId)
    if (!id || id <= 0) {
      setError(t('chat:enterValidId'))
      return
    }
    setLoading(true)
    setError('')
    try {
      await api.post(`/groups/${groupId}/invite`, {
        member_type: manualType,
        member_id: id,
      })
      setSuccess([`${manualType}:${id}`])
      setTimeout(onClose, 1000)
    } catch (err: any) {
      const msg = err.message || t('chat:inviteFailed')
      // 后端返回"该成员已在群聊中" → 友好显示
      setError(msg.includes('已在群聊') || msg.includes('already') ? `${manualType === 'ai' ? 'AI' : '用户'} ID:${id} ${t('chat:alreadyInGroup')}` : msg)
    } finally {
      setLoading(false)
    }
  }

  // 在线状态：CSS 圆点（不用 emoji）
  const stateDot = (s?: string) => {
    switch (s) {
      case 'active': return <span className="inline-block w-2 h-2 rounded-full bg-mint-400 shrink-0" title="在线" />
      case 'dnd': return <span className="inline-block w-2 h-2 rounded-full bg-rose-400 shrink-0" title="忙碌" />
      case 'inactive': return <span className="inline-block w-2 h-2 rounded-full bg-textMuted shrink-0" title="离线" />
      default: return null
    }
  }

  // 统一列表项渲染（好友列表 / 搜索结果共用）
  const renderEntry = (r: SearchResult) => {
    const key = `${r.type}:${r.id}`
    const checked = selected.has(key)
    return (
      <label
        key={key}
        className={`flex items-center gap-3 px-3 py-2.5 cursor-pointer transition-colors ${
          checked ? 'bg-primary-500/10' : 'hover:bg-elevated'
        }`}
      >
        <input
          type="checkbox"
          checked={checked}
          onChange={() => toggleMember(r)}
          className="w-4 h-4 rounded border-border bg-canvas text-primary-500 focus:ring-primary-500/50"
        />
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2">
            <span className="text-sm font-medium text-textPrimary truncate">{r.name}</span>
            <span className="text-xs">{stateDot(r.state)}</span>
          </div>
        </div>
        <span className="text-xs text-textMuted shrink-0">
          {r.type === 'ai' ? <><Bot size={12} className="inline" /> AI</> : <User size={12} className="inline" />}
        </span>
      </label>
    )
  }

  return (
    <Dialog onClose={onClose} layer="toast" className="flex items-center justify-center">
      <div
        className="bg-elevated border border-border rounded-dialog p-6 w-full max-w-md mx-4 elev-2xl  max-h-[80vh] flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        <h2 className="text-lg font-semibold mb-1 text-textPrimary">{t('chat:inviteMembers')}</h2>
        <p className="text-xs text-textMuted mb-4">{t('chat:inviteSearchHint')}</p>

        {/* 搜索框 */}
        <div className="relative mb-3">
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t('chat:searchNamePlaceholder')}
            className="field w-full"
          />
        </div>

        {/* 搜索结果 */}
        <div
          className="flex-1 overflow-y-auto border border-border rounded-card divide-y divide-border/50 mb-4 max-h-64"
          onScroll={(e) => {
            const el = e.currentTarget
            // 空输入（好友列表）滚到底 → 加载更多；搜索模式不加载
            if (query.length > 0) return
            if (el.scrollTop + el.clientHeight >= el.scrollHeight - 40) loadFriends()
          }}
        >
                    {query.length < 1 ? (
            friendsLoading && friends.length === 0 ? (
              <div className="flex items-center justify-center py-6">
                <div className="animate-spin rounded-full h-5 w-5 border-b-2 border-primary-500" />
              </div>
            ) : friends.length === 0 ? (
              <div className="py-6 text-center text-xs text-textMuted">
                {t('chat:inviteSearchPrompt')}
              </div>
            ) : (
              friends.map(renderEntry)
            )
          ) : searchLoading ? (
            <div className="flex items-center justify-center py-6">
              <div className="animate-spin rounded-full h-5 w-5 border-b-2 border-primary-500" />
            </div>
          ) : results.length === 0 ? (
            <div className="py-6 text-center text-xs text-textMuted">{t('common:noResults')}</div>
          ) : (
            results.map(renderEntry)
          )}
          {/* 底部加载更多指示（好友列表滚动加载） */}
          {query.length < 1 && friendsLoading && friends.length > 0 && (
            <div className="py-2.5 text-center text-xs text-textMuted">加载中…</div>
          )}
        </div>

        {/* 已选成员列表（独立区域，搜索不影响） */}
        {selected.size > 0 && (
          <div className="mb-3">
            <div className="text-xs text-textMuted mb-1.5">{t('chat:selectedMembers').replace('{size}', String(selected.size))}</div>
            <div className="flex flex-wrap gap-1.5">
              {Array.from(selectedEntries.entries()).map(([key, r]) => (
                <span key={key} className="inline-flex items-center gap-1 px-2 py-1 bg-primary-500/10 border border-primary-500/20 rounded-control text-xs text-textPrimary">
                  {r.type === 'ai' ? <Bot size={10} className="text-mint-400" /> : <User size={10} className="text-primary-400" />}
                  {r.name}
                  <button onClick={() => toggleMember(r)} className="ml-0.5 hover:text-rose-400 transition-colors" title="取消选择"><X size={12} /></button>
                </span>
              ))}
            </div>
          </div>
        )}

        {!showManual ? (
          <button
            onClick={() => setShowManual(true)}
            className="text-xs text-textMuted hover:text-primary-400 mb-3 self-start"
          >
            {t('chat:manualId')}
          </button>
        ) : (
          <div className="space-y-2 mb-3 border border-dashed border-border rounded-card p-3">
            <div className="flex gap-2">
              {(['ai', 'human'] as const).map((type) => (
                <button
                  key={type}
                  onClick={() => setManualType(type)}
                  className={`btn btn-sm btn-outline flex-1 ${manualType === type ? 'is-active' : ''}`}
                >
                  {type === 'ai' ? <><Bot size={12} className="inline" /> AI</> : <><User size={12} className="inline" /> {t('list:human')}</>}
                </button>
              ))}
            </div>
            <div className="flex gap-2">
              <input
                type="number"
                value={manualId}
                onChange={(e) => setManualId(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && handleManualInvite()}
                className="field flex-1 min-w-0"
                placeholder={t('chat:manualIdPlaceholder')}
                min={1}
              />
              <button
                onClick={handleManualInvite}
                disabled={!manualId.trim() || loading}
                className="btn btn-sm btn-outline"
              >
                {t('chat:invite')}
              </button>
            </div>
            <button onClick={() => setShowManual(false)} className="text-xs text-textMuted hover:text-textSecondary">
              {t('common:collapse')}
            </button>
          </div>
        )}

        {error && (
          <div className="text-sm text-rose-400 bg-rose-500/10 border border-rose-500/30 rounded-control px-3 py-2.5 mb-3 flex items-start gap-2 whitespace-pre-line">
            <AlertTriangle size={14} className="shrink-0 mt-0.5" />
            <span>{error}</span>
          </div>
        )}
        {success.length > 0 && (
          <div className="text-sm text-mint-400 mb-2">{t('chat:inviteSuccess').replace('{success}', String(success.length))}</div>
        )}

        <div className="flex gap-2">
          <button
            onClick={onClose}
            className="btn btn-md btn-outline flex-1"
          >
            {t('common:cancel')}
          </button>
          <button
            onClick={handleInviteSelected}
            disabled={selected.size === 0 || loading}
            className="btn btn-md btn-primary flex-1"
          >
            {loading ? t('chat:inviting') : t('chat:inviteCount').replace('{count}', String(selected.size))}
          </button>
        </div>
      </div>
    </Dialog>
  )
}
