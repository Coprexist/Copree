import { useState, useEffect, useLayoutEffect, useRef, useCallback, useMemo } from 'react'
import { emit, on } from '../utils/events'
import { createPortal } from 'react-dom'
import { useWebSocket, type WebSocketMessage } from '../hooks/useWebSocket'
import { useServiceStatus } from '../hooks/useServiceStatus'
import { api } from '../api/client'
import { useAuth } from '../context/AuthContext'
import { parseServerDate } from '../utils/time'
import MessageBubble from './MessageBubble'
import { renderMentions, type MentionNames } from '../utils/mentions'
import ChatInput from './ChatInput'
import QuotedMessage from './shared/QuotedMessage'
import NoticeStack, { NOTICE_H, type NoticeItem } from './shared/NoticeStack'
// 会话阅读状态：打开状态用于列表隐藏未读，跟随状态用于判断何时同步已读游标
import { conversationKey, isPageVisible, setFollowingConversation, setOpenedConversation, useFollowingConversationKey } from '../hooks/useReadingConversation'
import { getChatLists, markConversationRead, openConversationUnread, refreshChatLists, restoreConversationUnread, subscribeChatLists, type UnreadEntrySnapshot } from '../hooks/useChatLists'
import { useReadCursor } from '../hooks/useReadCursor'
import ActivityBar, { type ActivityUser } from './ActivityBar'
import MobileScrollbar from './MobileScrollbar'
import ProfileCard from './ProfileCard'
import MessageList, { type MessageListHandle } from './chat/MessageList'
import ChatSearch from './chat/ChatSearch'
import { Loader2, AlertTriangle, X, Settings, Gamepad2, Globe, WifiOff } from 'lucide-react'
import { clearDraft } from '../utils/draftStorage'
import type { Message } from '../types/chat'
import { applyMessageRevoked, replyIdToSend, resolveDraftReply, resolveReply, type ReplyPreview } from '../utils/replyPreview'
import { isOwnUnreadMessage } from '../utils/unreadViewport'
import { messageIdBounds } from '../utils/chatReadState'
import { SEARCH_AROUND_LIMIT, type MessageAroundResponse, type MessageSearchHit } from '../utils/messageSearch'
import { isImeComposing } from '../utils/chatKeys'
import { notifyFail } from '../utils/toast'
import { useT } from '../i18n/I18nContext'
import { tryOpenWorldWindow } from '../utils/worldView'
import { onKeyboardChange } from '../utils/tauri'
import { useAttachmentUpload } from '../hooks/useAttachmentUpload'
import { AttachmentChips, DropMask } from './AttachmentChips'

// 撤回窗口（与后端一致：2 分钟内、只能撤自己的）；这里只是别让人点了必然失败
const REVOKE_WINDOW_MS = 2 * 60 * 1000

// 「正在录音」的兜底清除：TTS 走的是外部服务，实测一次合成能到两分多钟。
// 给成一个"彻底没下文"的宽限（收到新的 speaking 事件会重新计时），
// 而不是一个"正常语速"的估计值——估计值小了，界面会在合成中途自己退回「思考中」
const SPEAKING_STALE_MS = 5 * 60 * 1000

interface ChatViewProps {
  conversationType: 'group' | 'dm'
  conversationId: number | string
  /** 我在这个群里的角色（owner/admin 才能撤别人的消息；私信没有这个） */
  myRole?: string
  /** 群聊面板容器：世界门要盖住整个面板（含面板顶部标题栏），本组件自己的 absolute 只到消息区 */
  overlayHost?: HTMLElement | null
}

const PAGE_SIZE = 20
// 一次补齐最多拉多少页：离开一天也就几百条；再多交给触底继续拉，别把首屏拖住
const CATCH_UP_MAX_PAGES = 50
// 跳到首条未读时，从当前最旧一条向前最多补这么多页（每页 20 条）。补到上限仍未到达时，
// 停在已加载的最旧一条
const JUMP_BACKFILL_MAX_PAGES = 20

// ── 模块级工具函数 ──

/** 检查 WebSocket 消息是否属于当前对话 */
function isMessageForThisConversation(
  data: { group_id?: number; session_id?: string },
  convType: 'group' | 'dm',
  convId: number | string,
): boolean {
  return (convType === 'group' && (data as any).group_id === convId) ||
         (convType === 'dm' && (data as any).session_id === convId)
}

/** 从 Map state setter 中移除指定 id */
function removeFromMap<K, V>(
  setter: React.Dispatch<React.SetStateAction<Map<K, V>>>,
  id: K,
) {
  setter((prev) => {
    const next = new Map(prev)
    next.delete(id)
    return next
  })
}

/** 向 Map state setter 中添加指定键值对 */
function addToMap<K, V>(
  setter: React.Dispatch<React.SetStateAction<Map<K, V>>>,
  id: K,
  value: V,
) {
  setter((prev) => {
    const next = new Map(prev)
    next.set(id, value)
    return next
  })
}

export default function ChatView({ conversationType, conversationId, myRole, overlayHost }: ChatViewProps) {
  // ── 群视界：群聊绑定的世界（全屏入口弹窗，先不加载消息） ──
  const [boundWorldId, setBoundWorldId] = useState<number | null>(null)
  const [worldModalOpen, setWorldModalOpen] = useState(false)
  const t = useT()
  const { user } = useAuth()
  const userId = user?.id
  const [messages, setMessages] = useState<Message[]>([])
  const messagesRef = useRef<Message[]>([])
  messagesRef.current = messages
  const [revokeNotice, setRevokeNotice] = useState<string | null>(null)
  const [loadingState, setLoadingState] = useState<'initial' | 'older' | 'newer' | null>(null)
  /** 首屏消息加载失败：显示失败态与重试，不再退回「开始私信」空态 */
  const [loadFailed, setLoadFailed] = useState(false)
  const [inputHeight, setInputHeight] = useState<number | null>(null)  // 输入框高度（null=自动）
  const [hasMoreBefore, setHasMoreBefore] = useState(false)
  const [hasMoreAfter, setHasMoreAfter] = useState(false)
  const [isAtBottom, setIsAtBottom] = useState(true)
  // 进入会话时固定的未读快照；未读线只覆盖这段区间，入场后到达的实时消息单独记录
  const [entryUnread, setEntryUnread] = useState<UnreadEntrySnapshot | null>(null)
  const entryUnreadRef = useRef<UnreadEntrySnapshot | null>(null)
  // 会话列表中的未读快照已取完：自动标读等待该状态，避免刷新后列表请求尚未返回时先推进服务端已读位
  const [unreadSnapshotReady, setUnreadSnapshotReady] = useState(false)
  // 入场后到达、用户尚未看到的他人消息 id；页面不可见或未贴底时新增
  const [liveUnseenIds, setLiveUnseenIds] = useState<number[]>([])
  const liveUnseenRef = useRef<number[]>([])
  // 聊天内搜索：搜索栏显示状态与当前定位到的消息 id（高亮）
  const [searchOpen, setSearchOpen] = useState(false)
  const [searchHitId, setSearchHitId] = useState<number | null>(null)
  // 历史定位窗口期间到达的实时消息：窗口下方还有未加载消息时先暂存，加载到最新后合并
  const pendingLiveRef = useRef<Message[]>([])
  // 窗口下方是否还有未加载消息的同步镜像：实时消息分支与发送路径直接读取
  const hasMoreAfterRef = useRef(false)
  // 搜索定位窗口替换消息后，等新消息列表渲染完再定位到目标消息；
  // instant 表示窗口刚被替换，直接落到目标位置，不播放平滑滚动；seq 用于丢弃被新选择取代的定位
  const pendingSearchLocateRef = useRef<{ id: number; instant: boolean; seq: number } | null>(null)
  // 搜索定位请求序号：连续切换结果时只采用最后一次请求的响应
  const searchLocateSeqRef = useRef(0)
  const [profileCard, setProfileCard] = useState<{
    type: string; id: number; name: string; state?: string
  } | null>(null)
  const [thinkingAgents, setThinkingAgents] = useState<Map<number, { name: string; avatarUrl: string | null }>>(new Map())
  const [typingAgents, setTypingAgents] = useState<Map<number, { name: string; avatarUrl: string | null }>>(new Map())
  // 正在说话（发语音时的 TTS 合成那几秒）：与"输入中"分开一条状态，正文照旧走 typing
  const [speakingAgents, setSpeakingAgents] = useState<Map<number, { name: string; avatarUrl: string | null }>>(new Map())
  // 人类打字状态: userId → {name, avatarUrl}
  const [humanTyping, setHumanTyping] = useState<Map<number, { name: string; avatarUrl: string | null }>>(new Map())
  // 「录音中」的续期计时器：每个 AI 一条。TTS 合成是一次长等待，期间没有别的事件，
  // 所以每收到一次 state=speaking 就重新计时；被思考/落地/轮末收掉时一起清
  const speakingTimers = useRef<Map<number, ReturnType<typeof setTimeout>>>(new Map())
  const dropSpeaking = useCallback((id: number) => {
    const timer = speakingTimers.current.get(id)
    if (timer) { clearTimeout(timer); speakingTimers.current.delete(id) }
    removeFromMap(setSpeakingAgents, id)
  }, [])
  const holdSpeaking = useCallback((id: number, info: { name: string; avatarUrl: string | null }) => {
    addToMap(setSpeakingAgents, id, info)
    const timer = speakingTimers.current.get(id)
    if (timer) clearTimeout(timer)
    speakingTimers.current.set(id, setTimeout(() => {
      speakingTimers.current.delete(id)
      removeFromMap(setSpeakingAgents, id)
    }, SPEAKING_STALE_MS))
  }, [])

  // 合并所有活动用户（AI 思考 + AI 输入中 + 人类打字）
  const activityUsers: ActivityUser[] = useMemo(() => {
    const map = new Map<number, ActivityUser>()

    thinkingAgents.forEach((info, id) => {
      map.set(id, { id, name: info.name, avatarUrl: info.avatarUrl, status: 'thinking' })
    })
    typingAgents.forEach((info, id) => {
      const existing = map.get(id)
      if (existing) existing.status = 'typing'
      else map.set(id, { id, name: info.name, avatarUrl: info.avatarUrl, status: 'typing' })
    })
    // 说话覆盖前两者：它说的是"此刻在出声"，比"在想要说什么"更具体
    speakingAgents.forEach((info, id) => {
      map.set(id, { id, name: info.name, avatarUrl: info.avatarUrl, status: 'speaking' })
    })
    humanTyping.forEach(({ name, avatarUrl }, id) => {
      map.set(id, { id, name, avatarUrl, status: 'typing' })
    })

    return Array.from(map.values())
  }, [thinkingAgents, typingAgents, speakingAgents, humanTyping])

  // 有成员开始输入或思考时派发 typing 事件（结束也派发，运行时只处理 start）
  const hasActivity = activityUsers.length > 0
  const hadActivityRef = useRef(false)
  useEffect(() => {
    if (hadActivityRef.current === hasActivity) return
    hadActivityRef.current = hasActivity
    emit('typing', { phase: hasActivity ? 'start' : 'stop', scope: conversationType === 'dm' ? 'dm' : 'chat' })
  }, [hasActivity, conversationType])

  // 群成员（ChatInput 的 @提及 与成员状态点都用它）
  const [groupMembers, setGroupMembers] = useState<Array<{ type: string; id: number; name: string; state?: string }>>([])
  // 输入框引用草稿只保存目标消息 id；内容、撤回与缺失状态在渲染时从消息列表实时派生
  const [replyToId, setReplyToId] = useState<number | null>(null)

  // 文件附件：上传逻辑与群视界世界对话共用 useAttachmentUpload
  //（图片如何进 LLM 多模态由后端 app/utils/multimodal.py 统一处理）
  const attachments = useAttachmentUpload()
  const fileInputRef = useRef<HTMLInputElement>(null)

  // Refs
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const containerRef = useRef<HTMLDivElement>(null)
  // 输入区浮在消息之上（和手机端底部菜单同一个做法）：它不再占布局空间，
  // 所以要把自己的高度量出来，垫成消息列表的底部留白，最后一条才滚得出来
  const composerRef = useRef<HTMLDivElement>(null)
  // 初值给个近似高度（一行的输入区），首帧就按它留白；挂载后 ResizeObserver 立刻校准，
  // 免得刚打开会话时消息列表先按 0 留白、再跳一下
  const [composerH, setComposerH] = useState(112)
  useEffect(() => {
    const el = composerRef.current
    if (!el) return
    const update = () => setComposerH(el.offsetHeight)
    update()
    const ro = new ResizeObserver(update)
    ro.observe(el)
    return () => ro.disconnect()
  }, [conversationId, conversationType])

  // 消息列表的命令入口（定位、回到底部、锚点补偿）；滚动与虚拟窗口状态放在列表组件内部
  const listRef = useRef<MessageListHandle>(null)
  // 当前会话身份：异步请求返回时据此丢弃已经切换走的会话响应
  const activeConversationRef = useRef(conversationKey(conversationType, conversationId))
  activeConversationRef.current = conversationKey(conversationType, conversationId)
  // 已成功加载首屏的会话身份：切换会话的那次提交里，自动标读必须等新会话的加载完成
  const loadedConversationRef = useRef<string | null>(null)
  // 本会话是否已做过首屏自动标读
  const autoReadDoneRef = useRef(false)
  const { markRead } = useReadCursor(conversationType, conversationId)
  const isAtBottomRef = useRef(true)
  // 贴底状态只有这一个写入口：state 给渲染用，ref 供滚动 rAF 回调之外的同步读取使用。
  // 两处各写各的会互相覆盖。
  const setAtBottom = useCallback((value: boolean) => {
    if (isAtBottomRef.current === value) return
    isAtBottomRef.current = value
    setIsAtBottom(value)
  }, [])
  /** 记录一条入场后到达且尚未看到的他人消息。重复 id 会被忽略。 */
  const addLiveUnseen = useCallback((id: number) => {
    if (liveUnseenRef.current.includes(id)) return
    liveUnseenRef.current = [...liveUnseenRef.current, id]
    setLiveUnseenIds(liveUnseenRef.current)
  }, [])
  /** 消息列表确认这些实时消息已被看到：从本地未看集合中移除，并把服务端已读位推进到已看到的最大 id。 */
  const handleLiveSeen = useCallback((ids: number[]) => {
    if (ids.length === 0) return
    const remove = new Set(ids)
    const next = liveUnseenRef.current.filter((id) => !remove.has(id))
    if (next.length !== liveUnseenRef.current.length) {
      liveUnseenRef.current = next
      setLiveUnseenIds(next)
    }
    // 不贴底阅读时，实时消息被已读前沿覆盖后即算看过；补上已读上报，
    // 否则服务端未读位停在入场时刻，离开会话或刷新后会重新显示未读。
    markRead(Math.max(...ids))
  }, [markRead])
  // 会话边界（最早/最新一条的 id）只有一份来源：messageIdBounds 对有效消息 id 取最小与最大值。
  // 这两个 ref 只是它的镜像，只由下面这个同步 effect 写，供哨兵、断线补漏与离开会话收尾同步读取。
  // 以前每个分页各自改游标：往上翻一页会把 newest 拽成那一页的末条，断线补漏与卸载时的已读位
  // 也跟着退到旧位置。
  const messageBounds = useMemo(() => messageIdBounds(messages), [messages])
  const newestIdRef = useRef<number | null>(null)
  const oldestIdRef = useRef<number | null>(null)
  const typingRef = useRef(false)                       // 当前是否正在输入中，避免重复发送 typing 消息

  // 分页游标、断线补漏起点与会话最新消息共用同一份边界。
  useEffect(() => {
    oldestIdRef.current = messageBounds.oldestId
    newestIdRef.current = messageBounds.newestId
  }, [messageBounds])

  // 窗口下方是否还有未加载历史：与 hasMoreAfter 状态保持同步，供实时消息与发送路径读取
  useEffect(() => {
    hasMoreAfterRef.current = hasMoreAfter
  }, [hasMoreAfter])

  // 历史定位窗口向下加载到最新后，合并暂存的实时消息；只追加比当前窗口更新的消息，保证连续
  useEffect(() => {
    if (hasMoreAfter || pendingLiveRef.current.length === 0) return
    const newest = messageIdBounds(messages).newestId ?? 0
    const pending = pendingLiveRef.current.filter((m) => m.id > newest)
    pendingLiveRef.current = []
    if (pending.length === 0) return
    setMessages((prev) => {
      const byId = new Map(prev.map((m) => [m.id, m]))
      for (const m of pending) byId.set(m.id, m)
      return [...byId.values()].sort((a, b) => a.id - b.id)
    })
    for (const m of pending) {
      const own = isOwnUnreadMessage(m, conversationType, userId ?? 0)
      if (!own && !(isAtBottomRef.current && isPageVisible())) addLiveUnseen(m.id)
    }
  }, [hasMoreAfter, messages, conversationType, userId, addLiveUnseen])

  // 搜索定位窗口替换消息后，在绘制前定位到目标并居中；窗口刚替换时直接落位，不播放平滑滚动。
  // 定位完成时才更新高亮：移动过程中保留上一条命中的高亮，到达后新高亮与旧高亮同帧切换。
  useLayoutEffect(() => {
    const pending = pendingSearchLocateRef.current
    if (!pending) return
    if (!messages.some((m) => m.id === pending.id)) return
    pendingSearchLocateRef.current = null
    listRef.current?.scrollToMessage(pending.id, true, !pending.instant, () => {
      if (searchLocateSeqRef.current === pending.seq) setSearchHitId(pending.id)
    })
  }, [messages])

  // 移动端键盘弹出时滚动到输入框位置（visualViewport API，比 setTimeout 更精确）
  useEffect(() => {
    if (window.innerWidth >= 768 || !window.visualViewport) return
    return onKeyboardChange((visible) => {
      if (visible && textareaRef.current) {
        // 键盘弹出 → 等 visualViewport 重排完成后滚动到输入框
        requestAnimationFrame(() => {
          textareaRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
        })
      }
    })
  }, [])

  // 短延时任务是"这一屏的收尾动作"（滚到底、打字状态回退）：切对话时必须一起清掉，
  // 否则 50ms 后那个滚动会把刚进去的新对话也拽到底部，本该停在首个未读处
  const pendingTimers = useRef<Set<ReturnType<typeof setTimeout>>>(new Set())
  const schedule = useCallback((fn: () => void, ms: number) => {
    const id = setTimeout(() => {
      pendingTimers.current.delete(id)
      fn()
    }, ms)
    pendingTimers.current.add(id)
  }, [])

  useEffect(() => {
    const timers = pendingTimers.current
    return () => {
      timers.forEach(clearTimeout)
      timers.clear()
    }
  }, [conversationType, conversationId])

  // 顶栏搜索按钮派发 chat:search:open 打开当前会话的搜索栏
  useEffect(() => on('chat:search:open', () => setSearchOpen(true)), [])

  // 聊天内搜索快捷键：Ctrl/⌘+F 打开；Esc 关闭并清除命中高亮
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented) return
      if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey
          && event.key.toLowerCase() === 'f') {
        event.preventDefault()
        setSearchOpen(true)
        return
      }
      if (event.key === 'Escape' && searchOpen && !isImeComposing(event)) {
        setSearchOpen(false)
        setSearchHitId(null)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [searchOpen])

  const handleMessage = useCallback((msg: WebSocketMessage) => {
    if (msg.type === 'message') {
      const m = msg.data
      // 过滤：仅处理当前对话的消息（防止 DM 邀请卡闪现到群聊）
      if (!isMessageForThisConversation(m, conversationType, conversationId)) return
      if (hasMoreAfterRef.current) {
        // 当前窗口是搜索定位到的历史位置，下方还有未加载消息：新消息先暂存，
        // 向下加载到最新后再合并，避免把新消息直接接在历史窗口后面形成缺口
        if (!pendingLiveRef.current.some((existing) => existing.id === m.id)) {
          pendingLiveRef.current = [...pendingLiveRef.current, m]
        }
      } else {
        const known = messagesRef.current.some((existing) => existing.id === m.id)
        setMessages((prev) => {
          // 去重：防止 WebSocket 与 HTTP fetch 竞态导致同 ID 消息重复
          if (prev.some((existing) => existing.id === m.id)) return prev
          return [...prev, m]
        })
        if (!known) {
          // 表现事件延后到新消息提交后派发，运行时才能查到目标行
          const own = m.sender_type === 'human' && m.sender_id === userId
          const targetId = m.reply?.id ?? m.reply_to ?? null
          const mentioned = !!userId && typeof m.content === 'string' && m.content.includes('<@!' + String(userId) + '>')
          schedule(() => {
            if (own) emit('message:send', { messageId: m.id })
            else emit('message:appear', { messageId: m.id, replyTo: targetId })
            if (mentioned) emit('message:mention', { messageId: m.id })
            if (targetId != null) emit('message:reply', { messageId: m.id, targetMessageId: targetId })
          }, 30)
        }
        if (isAtBottomRef.current) {
          schedule(() => scrollToBottom(true), 50)
        }
        // 页面可见且贴底时，新消息已在视口内，视为已看到；其余情况计入本地未看列表
        const own = isOwnUnreadMessage(m, conversationType, userId ?? 0)
        if (!own && !(isAtBottomRef.current && isPageVisible())) addLiveUnseen(m.id)
      }
      // 不做任何列表广播：能收到**所有**会话推送的是常驻通知连接，会话列表由它就地改
      //（见 hooks/useChatLists）。在这里广播一次 = 三个消费者各拉一次列表，白费
      if (m.sender_type === 'ai' && m.sender_id) {
        removeFromMap(setThinkingAgents, m.sender_id)
        removeFromMap(setTypingAgents, m.sender_id)
        dropSpeaking(m.sender_id)
      }
    } else if (msg.type === 'message_revoked') {
      const d = msg.data
      if (!isMessageForThisConversation(d, conversationType, conversationId)) return
      // 先更新被撤回消息与所有引用它的消息的 reply 摘要，再刷新会话列表
      setMessages((prev) => applyMessageRevoked(prev, d.id))
      // 暂存区里的消息同样要处理撤回，合并到窗口时才能显示撤回占位
      if (pendingLiveRef.current.some((existing) => existing.id === d.id)) {
        pendingLiveRef.current = applyMessageRevoked(pendingLiveRef.current, d.id)
      }
      emit('message:revoke', { messageId: d.id })
      // 侧栏那一行预览也得跟着撤：它存的是列表接口给的字符串，不重拉就还挂着原话
      refreshChatLists()
    } else if (msg.type === 'ai_thinking') {
      const d = msg.data
      if (d.trigger === 'auto') return
      if (!isMessageForThisConversation(d, conversationType, conversationId)) return
      // 新一轮开始了：上一条语音的"正在录音"到这儿就该收
      dropSpeaking(d.user_id)
      addToMap(setThinkingAgents, d.user_id, { name: d.agent_name, avatarUrl: d.agent_avatar_url || null })
    } else if (msg.type === 'ai_thinking_end') {
      const d = msg.data
      if (d.trigger === 'auto') return
      if (!isMessageForThisConversation(d, conversationType, conversationId)) return
      removeFromMap(setThinkingAgents, d.user_id)
      removeFromMap(setTypingAgents, d.user_id)
      dropSpeaking(d.user_id)
    } else if (msg.type === 'ai_typing') {
      const d = msg.data
      if (d.trigger === 'auto') return
      if (!isMessageForThisConversation(d, conversationType, conversationId)) return
      const info = { name: d.agent_name, avatarUrl: d.agent_avatar_url || null }
      // 收到 ai_typing 就说明思考结束了：和下面的状态同一批 setState，不会闪；
      // 以前挂 1.5s 定时器，切对话时被清掉就成了永久「思考中」
      removeFromMap(setThinkingAgents, d.user_id)
      if (d.state === 'speaking') {
        holdSpeaking(d.user_id, info)
      } else {
        addToMap(setTypingAgents, d.user_id, info)
      }
    } else if (msg.type === 'typing') {
      // 人类打字状态
      const d = msg.data
      if (!isMessageForThisConversation(d, conversationType, conversationId)) return
      if (d.is_typing) {
        setHumanTyping(prev => {
          const next = new Map(prev)
          next.set(d.sender_id, { name: d.username, avatarUrl: d.avatar_url || null })
          return next
        })
      } else {
        setHumanTyping(prev => {
          const next = new Map(prev)
          next.delete(d.sender_id)
          return next
        })
      }
    } else if (msg.type === 'announcement') {
      const d = msg.data
      if (d.group_id !== conversationId) return
      setMessages((prev) => [...prev, {
        id: -Date.now(),
        sender_type: 'system',
        sender_id: 0,
        sender_name: t('groupSettings:announcement'),
        content: d.content,
        reply_to: null,
        created_at: new Date().toISOString(),
      } as Message])
    } else if (msg.type === 'avatar_updated') {
      const d = msg as any
      const etype = d.entity_type
      const eid = d.entity_id
      const newUrl = d.avatar_url
      if (etype && eid && newUrl) {
        setMessages((prev) =>
          prev.map((m) =>
            m.sender_type === etype && m.sender_id === eid
              ? { ...m, sender_avatar_url: newUrl }
              : m,
          ),
        )
      }
    } else if (msg.type === 'user_online' || msg.type === 'user_offline') {
      // 在线状态变化 → 通知 ChatArea 更新在线人数
      emit('online-count:changed', { type: msg.type, data: (msg as any).data })
    } else if (msg.type === 'state_change') {
      // DM 对方状态变化 → 通知 DMChatView 更新头部状态点
      emit('dm-partner-state:changed', msg.data)
    } else if (msg.type === 'dm_notification' || msg.type === 'unread_update') {
      emit('chat:refresh', msg as any)
    } else if (msg.type === 'maintenance_update') {
      // 全局广播：维护模式状态变化
      emit('maintenance:ws', msg as any)
    }
  }, [conversationType, conversationId, t, schedule, userId, addLiveUnseen])

  const { connected, reconnecting, gaveUp, retryNow, errors, sendMessage, sendTyping, clearErrors } = useWebSocket(
    conversationType, conversationId, { onMessage: handleMessage },
  )
  // 全局服务状态条已覆盖连接中断时，聊天内不再重复显示实时通道的重连条
  const serviceStatus = useServiceStatus()

  // 获取上传大小限制（缓存 5 分钟）
  useEffect(() => {
    const cached = sessionStorage.getItem('upload_limits')
    if (cached) {
      try {
        const parsed = JSON.parse(cached)
        if (Date.now() - parsed.ts < 300000) return // 缓存有效
      } catch {
        /* 损坏的缓存按未缓存处理，重新拉取 */
      }
    }
    api.get('/user/config/upload-limits').then((limits: any) => {
      sessionStorage.setItem('upload_limits', JSON.stringify({ ...limits, ts: Date.now() }))
    }).catch(() => {})
  }, [])

  // 切换对话 / 卸载时：清除输入中状态，避免对方看到残留的 typing 指示
  useEffect(() => {
    return () => {
      if (typingRef.current) {
        typingRef.current = false
        sendTyping(false)
      }
    }
  }, [conversationType, conversationId, sendTyping])

  // 稳定引用，配合 MessageBubble 的 React.memo 避免输入时重渲染消息列表
  const handleAvatarClick = useCallback((type: string, id: number, name: string, state?: string) => {
    setProfileCard({ type, id, name, state })
  }, [])

  // @令牌 <@!id> 要显示成名字：群聊有成员表，私信没有（也就没有 @）
  const mentionNames = useMemo(
    () => Object.fromEntries(groupMembers.map((m) => [m.id, m.name])) as MentionNames,
    [groupMembers]
  )

  // 撤回按钮只在窗口内出现（后端仍会二次校验——这里只是别让人点了必然失败）
  const isGroupAdmin = myRole === 'owner' || myRole === 'admin'
  // 是不是我发的：必须是稳定引用——每渲染新建一个函数会让 messageElements 的 memo 每次都失效；
  // 也必须跟着登录用户走，否则换账号后撤回判定还按旧 user.id
  const isOwnMessage = useCallback(
    (msg: Message) => msg.sender_type === 'human' && msg.sender_id === userId,
    [userId],
  )
  const canRevoke = useCallback(
    (msg: Message) =>
      !msg.revoked
      && (isOwnMessage(msg) || isGroupAdmin)   // 群主/管理员能撤别人的（口径与后端 is_group_admin 一致）
      // 必须按 UTC 解析：后端 DateTime 是 naive UTC，直接 new Date(...) 会当成本地时间
      //（UTC+8 下每条消息都被算成"过了 8 小时"，窗口判定永远不成立——2026-09-26 的教训）
      && Date.now() - parseServerDate(msg.created_at).getTime() < REVOKE_WINDOW_MS,
    [isGroupAdmin, isOwnMessage],
  )

  /** 撤回：服务端说了算（2 分钟内、只能撤自己的）；成功那条会经 WS 广播变成占位 */
  const handleRevoke = useCallback(async (messageId: number) => {
    const base = conversationType === 'dm' ? `/dm/${conversationId}` : `/gm/${conversationId}`
    try {
      const res: any = await api.post(`${base}/messages/${messageId}/revoke`)
      const failed = (res?.channel || []).filter((c: any) => !c.ok)
      if (failed.length) {
        // 通道侧没撤掉要如实说：QQ 只有 2 分钟窗口、还要求机器人有权限（站内已撤，别让人以为全撤了）
        setRevokeNotice(t('chat:revokedChannelFailed', {
          reason: failed.map((c: any) => c.reason).join('；'),
        }))
      }
      // 本地撤回成功路径先更新消息与引用它的消息的 reply 摘要，再刷新会话列表
      setMessages((prev) => applyMessageRevoked(prev, messageId))
      emit('message:revoke', { messageId })
      // 自己撤回时 WS 不会回到自己（私信广播按 exclude_user_id 排除了发起者），列表得自己刷
      refreshChatLists()
    } catch (e: any) {
      setRevokeNotice(e?.message || String(e))
    }
  }, [conversationType, conversationId, t])

  // 按 id 直取：窗口里每条都从头 find 一遍是 O(窗口 × 全量)，而每次滚动都会重算一遍
  const messageById = useMemo(() => new Map(messages.map((m) => [m.id, m])), [messages])

  // 引用条跳转复用列表组件的定位入口。回调保持稳定，MessageBubble 的 memo 不被每次渲染打断
  const handleJumpToMessage = useCallback((messageId: number) => {
    listRef.current?.scrollToMessage(messageId, true)
  }, [])

  // 回复某条消息：只记录目标消息 id，引用条内容由消息列表实时派生；稳定回调避免打断气泡 memo
  const handleReply = useCallback((id: number) => {
    setReplyToId(id)
  }, [])

  // 语音文稿按 file_id 取：文稿的家在 file_metadata（消息负载里不带它），
  // 这样转发、ASR 回填都只改一处，消息快照也不会变成 N 份。一次拿齐缺的那些，拿到就缓存。
  const [transcripts, setTranscripts] = useState<Record<number, string>>({})
  const transcriptFetchedRef = useRef<Set<number>>(new Set())
  const transcriptIds = useMemo(() => {
    const ids: number[] = []
    for (const m of messages) {
      for (const a of (m.attachments || []) as Array<{ file_id?: number; mime_type?: string }>) {
        if (a?.file_id && typeof a.mime_type === 'string' && a.mime_type.startsWith('audio/')) {
          ids.push(Number(a.file_id))
        }
      }
    }
    return Array.from(new Set(ids))
  }, [messages])
  useEffect(() => {
    const missing = transcriptIds.filter((id) => !transcriptFetchedRef.current.has(id))
    if (missing.length === 0) return
    missing.forEach((id) => transcriptFetchedRef.current.add(id))
    api.get<Record<string, string>>(`/fs/transcripts?file_ids=${missing.join(',')}`)
      .then((res) => {
        const patch: Record<number, string> = {}
        for (const [k, v] of Object.entries(res || {})) patch[Number(k)] = v
        if (Object.keys(patch).length > 0) setTranscripts((prev) => ({ ...prev, ...patch }))
      })
      .catch(() => { missing.forEach((id) => transcriptFetchedRef.current.delete(id)) })
  }, [transcriptIds])

  // 引用查本地消息的入口：仅在消息列表或成员名变化时重建
  const replyLookup = useMemo(() => ({
    findMessage: (id: number) => messageById.get(id),
    mentionNames,
  }), [messageById, mentionNames])

  // 引用数据按消息 id 预计算：优先后端 reply 摘要（跨页可用），缺失时回退本地消息列表；
  // 对象引用不变，MessageBubble 的 memo 才能命中
  const replyToMap = useMemo(() => {
    const map = new Map<number, ReplyPreview>()
    for (const msg of messages) {
      if (msg.reply_to == null && !msg.reply) continue
      const preview = resolveReply(msg, replyLookup)
      if (preview) map.set(msg.id, preview)
    }
    return map
  }, [messages, replyLookup])

  // 输入框引用草稿实时派生：目标撤回时显示「该消息已撤回」，目标缺失时显示「原消息不可用」
  const replyDraft = useMemo(
    () => resolveDraftReply(replyToId, replyLookup),
    [replyToId, replyLookup],
  )

  const renderMessage = useCallback((msg: Message) => (
    <MessageBubble
      senderName={msg.sender_name || `${msg.sender_type}:${msg.sender_id}`}
      senderAvatarUrl={msg.sender_avatar_url}
      content={renderMentions(msg.content, mentionNames)}
      isMine={isOwnMessage(msg)}
      revoked={msg.revoked}
      onRevoke={canRevoke(msg) ? handleRevoke : undefined}
      createdAt={msg.created_at}
      senderType={msg.sender_type}
      senderId={msg.sender_id}
      state={msg.sender_state ?? undefined}
      sourcePublicId={msg.source_public_id}
      via={msg.via}
      attachments={msg.attachments}
      messageType={msg.message_type}
      messageId={msg.id}
      replyTo={replyToMap.get(msg.id)}
      onAvatarClick={handleAvatarClick}
      onReply={handleReply}
      onJumpToMessage={handleJumpToMessage}
      transcripts={transcripts}
    />
  ), [replyToMap, mentionNames, isOwnMessage, canRevoke, handleRevoke, handleAvatarClick, handleReply, handleJumpToMessage, transcripts])

  // ============================================================
  // 消息加载器
  // ============================================================

  const loadMessages = useCallback(async (params: {
    before_id?: number
    after_id?: number
    mode: 'initial' | 'older' | 'newer'
  }) => {
    const { before_id, after_id, mode } = params
    const requestKey = conversationKey(conversationType, conversationId)
    // 避免 initial 模式重复设值（调用方已设过）
    if (mode !== 'initial') setLoadingState(mode)

    // 加载旧消息前由列表组件记录锚点：视口里最上面那条已渲染消息与它在屏幕上的位置
    if (mode === 'older') listRef.current?.captureAnchor()

    try {
      const queryParams = new URLSearchParams()
      queryParams.set('limit', String(PAGE_SIZE))
      if (before_id) queryParams.set('before_id', String(before_id))
      if (after_id) queryParams.set('after_id', String(after_id))

      let fetched: Message[]
      if (conversationType === 'group') {
        fetched = await api.get<Message[]>(
          `/gm/${conversationId}/messages?${queryParams.toString()}`
        )
      } else {
        fetched = await api.get<Message[]>(
          `/dm/${conversationId}/messages?${queryParams.toString()}`
        )
      }
      // 会话已切换时丢弃旧会话的响应，避免覆盖新会话的消息与加载状态
      if (activeConversationRef.current !== requestKey) return [] as Message[]

      const gotFullPage = fetched.length >= PAGE_SIZE
      if (mode === 'initial') {
        loadedConversationRef.current = conversationKey(conversationType, conversationId)
        // 首屏最新一条作为未读区间上界的兜底：列表接口未返回 last_message_id 时，
        // 仍能让未读线覆盖首屏已加载的全部未读消息。取 id 最大值，不依赖数组末项。
        const latestId = messageIdBounds(fetched).newestId
        if (latestId != null) {
          setEntryUnread((prev) => {
            if (!prev || prev.lastUnreadId >= latestId) return prev
            const next = { ...prev, lastUnreadId: latestId }
            entryUnreadRef.current = next
            return next
          })
        }
      }

      setMessages((prev) => {
        if (mode === 'initial') return fetched
        // 按 id 归并：两个方向都往同一份列表里插，谁在前谁在后由 id 说，不靠拼接顺序。
        // 「往前插 / 往后接」只在列表本身没有洞时成立；补丢消息补的正是洞，那时拼接会把
        // 新页塞到列表末尾（2026-10-04 群 69 那屏：10-03 的消息下面直接接 10-04 深夜的）
        const byId = new Map(prev.map((m) => [m.id, m]))
        for (const m of fetched) byId.set(m.id, m)
        return [...byId.values()].sort((a, b) => a.id - b.id)
      })

      if (mode === 'older') {
        setHasMoreBefore(gotFullPage)
        // 把刚才记的那条消息拉回原来的屏幕位置：新页插在头部，它会被往下推
        listRef.current?.restoreAnchor()
      } else if (mode === 'newer') {
        hasMoreAfterRef.current = gotFullPage
        setHasMoreAfter(gotFullPage)
      } else {
        // initial
        setHasMoreBefore(gotFullPage)
        hasMoreAfterRef.current = false
        setHasMoreAfter(false)
        setLoadFailed(false)
      }
      return fetched
    } catch (err) {
      console.error('加载消息失败:', err)
      if (activeConversationRef.current === requestKey && mode === 'initial') setLoadFailed(true)
      return [] as Message[]
    } finally {
      if (activeConversationRef.current === requestKey) setLoadingState(null)
    }
  }, [conversationId, conversationType])

  // 补齐游标之后丢掉的那段消息
  // 断线/漏推期间缺的那一截：分页只会往前翻，够不着中间（观感："16 分钟前上面直接是 2 天前"）。
  // 从游标处一页页往后拉、按 id 归并，直到不足一页。
  // 返回补齐段的第一条 id（红线画它上面，不是当页最旧那条）；没补到就是 null
  const catchUpFrom = useCallback(async (fromId: number | null): Promise<number | null> => {
    if (!fromId) return null
    let cursor = fromId
    let boundary: number | null = null
    for (let i = 0; i < CATCH_UP_MAX_PAGES; i++) {
      const page = await loadMessages({ after_id: cursor, mode: 'newer' })
      if (page.length > 0 && boundary === null) boundary = page[0].id
      if (page.length < PAGE_SIZE) return boundary
      const last = page[page.length - 1]?.id
      if (!last || last === cursor) return boundary
      cursor = last
    }
    return boundary
  }, [loadMessages])

  // 上下哨兵回调：游标只存在 ref 里，列表组件在哨兵进入视口时调用
  const loadOlder = useCallback(() => {
    const cursor = oldestIdRef.current
    if (cursor) void loadMessages({ before_id: cursor, mode: 'older' })
  }, [loadMessages])
  const loadNewer = useCallback(() => {
    const cursor = newestIdRef.current
    if (cursor) void loadMessages({ after_id: cursor, mode: 'newer' })
  }, [loadMessages])

  /** 回到底部或最新：窗口下方还有未加载历史时直接加载最新一页，否则滚动到底。 */
  const returnToLatest = useCallback(async () => {
    if (!hasMoreAfterRef.current) {
      listRef.current?.scrollToBottom(true)
      return
    }
    const requestKey = activeConversationRef.current
    await loadMessages({ mode: 'initial' })
    if (activeConversationRef.current !== requestKey) return
    schedule(() => listRef.current?.scrollToBottom(false), 80)
  }, [loadMessages, schedule])

  // ============================================================
  // 滚动辅助
  // ============================================================

  const scrollToBottom = useCallback((smooth = true) => {
    listRef.current?.scrollToBottom(smooth)
    // 程序化滚动期间列表的滚动监听不执行贴底判定，这里同步写入贴底状态
    setAtBottom(true)
  }, [setAtBottom])

  /** 定位到未读线目标；目标尚未加载时，从最旧一条开始逐页加载到目标所在页。 */
  const handleLocateUnread = useCallback(async (targetId: number) => {
    const requestKey = conversationKey(conversationType, conversationId)
    let cursor = oldestIdRef.current
    let hasTarget = messages.some((m) => m.id === targetId)
    if (hasTarget) {
      listRef.current?.scrollToUnread(targetId)
      schedule(() => emit('unread:locate', { messageId: targetId }), 120)
      return
    }
    for (let i = 0; !hasTarget && cursor && i < JUMP_BACKFILL_MAX_PAGES; i++) {
      const page = await loadMessages({ before_id: cursor, mode: 'older' })
      if (!page || page.length === 0) break
      hasTarget = page.some((m) => m.id === targetId)
      cursor = page[0].id
      if (page.length < PAGE_SIZE) break
      if (activeConversationRef.current !== requestKey) return
    }
    if (activeConversationRef.current !== requestKey) return
    // 用 schedule 延后定位，等待新页渲染与高度测量。
    // 切换会话后，定时器随 pendingTimers 一起清除，这次定位不会作用到新会话。
    schedule(() => {
      listRef.current?.scrollToUnread(targetId)
      schedule(() => emit('unread:locate', { messageId: targetId }), 100)
    }, 120)
  }, [conversationId, conversationType, loadMessages, messages, schedule])

  /**
   * 搜索定位：目标已在当前窗口时直接平滑滚动；否则取目标前后连续一页替换窗口并直接落位。
   * 高亮在定位到达后才切换，滚动期间保留上一条命中的高亮；被后续选择取代的请求不改变高亮与窗口。
   */
  const handleSearchHit = useCallback(async (hit: MessageSearchHit) => {
    const seq = ++searchLocateSeqRef.current
    const arrive = () => {
      if (searchLocateSeqRef.current === seq) setSearchHitId(hit.id)
    }
    const requestKey = activeConversationRef.current
    if (messagesRef.current.some((m) => m.id === hit.id)) {
      listRef.current?.scrollToMessage(hit.id, true, true, arrive)
      return
    }
    try {
      const around = await api.get<MessageAroundResponse>(
        `/${conversationType === 'group' ? 'gm' : 'dm'}/${conversationId}/messages/around?message_id=${hit.id}&limit=${SEARCH_AROUND_LIMIT}`,
      )
      if (searchLocateSeqRef.current !== seq || activeConversationRef.current !== requestKey) return
      const windowMessages = Array.isArray(around?.messages) ? around.messages : []
      if (!windowMessages.some((m) => m.id === hit.id)) {
        notifyFail(t('chat:searchJumpFailed'))
        return
      }
      setMessages(windowMessages)
      setHasMoreBefore(Boolean(around.has_more_before))
      hasMoreAfterRef.current = Boolean(around.has_more_after)
      setHasMoreAfter(Boolean(around.has_more_after))
      // 只保留比新窗口更新的暂存实时消息；窗口内的消息已由服务端返回
      const windowNewest = messageIdBounds(windowMessages).newestId ?? 0
      pendingLiveRef.current = pendingLiveRef.current.filter((m) => m.id > windowNewest)
      // 进入历史定位窗口：未读已自动标读时收起未读线，离开会话时不再恢复未读
      if (autoReadDoneRef.current) {
        entryUnreadRef.current = null
        setEntryUnread(null)
      }
      liveUnseenRef.current = []
      setLiveUnseenIds([])
      pendingSearchLocateRef.current = { id: hit.id, instant: true, seq }
    } catch (err) {
      if (searchLocateSeqRef.current !== seq) return
      console.error('加载搜索定位消息失败:', err)
      notifyFail(t('chat:searchJumpFailed'))
    }
  }, [conversationId, conversationType, t])

  const handleSearchClear = useCallback(() => {
    // 输入变化或重新搜索时取消尚未返回的定位请求，避免旧结果稍后替换当前窗口
    searchLocateSeqRef.current += 1
    setSearchHitId(null)
  }, [])
  const closeSearch = useCallback(() => {
    searchLocateSeqRef.current += 1
    pendingSearchLocateRef.current = null
    setSearchOpen(false)
    setSearchHitId(null)
  }, [])

  const firstUnreadLoaded = useMemo(
    () => entryUnread != null && messages.some((m) => m.id === entryUnread.firstUnreadId),
    [entryUnread, messages],
  )

  // 未读快照指向的消息已不存在且没有更早消息可加载时，清除本次未读快照
  useEffect(() => {
    if (loadingState !== null || messages.length === 0 || entryUnread == null) return
    if (firstUnreadLoaded || hasMoreBefore) return
    entryUnreadRef.current = null
    setEntryUnread(null)
  }, [loadingState, messages.length, entryUnread, firstUnreadLoaded, hasMoreBefore])

  // ============================================================
  // 初始加载
  // ============================================================

  const loadInitialMessages = useCallback(async () => {
    if (!conversationId) return
    if (conversationType === 'group') {
      try {
        const membersData = await api.get(`/groups/${conversationId}/members`)
        setGroupMembers(membersData)
      } catch (err) {
        // 成员表加载失败不阻断消息加载；@ 名称退化为 id
        console.error('加载群成员失败:', err)
      }
    }
    await loadMessages({ mode: 'initial' })
    // 首屏不再自动 catchUpFrom 补中间那段：补到的第一条会被当成「首条未读」定位到视口顶部，
    // 刷新后直接被拽回一周前；补到 CATCH_UP_MAX_PAGES 上限还会留下永久断层——上/下哨兵只在
    // 整页最顶和最底，缝里没人来加载。
    // 现在红线由 loadMessages 按 lastRead 画好（已读位落在这页之前就画本页最旧那条），
    // 想看更早的未读就往上翻（连续分页）或点「跳到首条未读」。
  }, [conversationType, conversationId, loadMessages])

  /** 首屏失败后的重试入口：清除失败态、回到加载态、重新执行初始加载 */
  const retryInitialMessages = useCallback(() => {
    setLoadFailed(false)
    setLoadingState('initial')
    void loadInitialMessages()
  }, [loadInitialMessages])

  // Tauri 那条"3 秒窗口没开成 → 整页兜底跳转"的待定标记：用户改选标准界面、切走对话后作废
  const immersivePending = useRef(false)

  // 全屏弹窗：选择「在此标准界面打开」→ 关弹窗 + 加载消息
  const closeWorldModal = useCallback(() => {
    immersivePending.current = false
    setWorldModalOpen(false)
    loadInitialMessages()
  }, [loadInitialMessages])

  // 沉浸界面：独立窗口打开（按世界复用）——桌面 Tauri 用 WebviewWindow，网页用 window.open 新窗口
  // 失败/被拦截 → 回退应用内全屏
  const openImmersive = useCallback(() => {
    if (boundWorldId == null) return
    const url = `/world-view/${boundWorldId}?group_id=${conversationId}`
    if ('__TAURI_INTERNALS__' in window) {
      ;(async () => {
        try {
          const { WebviewWindow } = await import('@tauri-apps/api/webviewWindow')
          const label = `world-immersive-${boundWorldId}`
          const existing = await WebviewWindow.getByLabel(label)
          if (existing) { existing.setFocus(); return }
          const win = new WebviewWindow(label, { url })
          immersivePending.current = true
          // 兜底跳转同样算"这一屏的收尾动作"：3 秒内切了对话，或用户改点「在此标准界面打开」，
          // 这次整页跳转已经不是用户要的了；created 事件也会把待定标记作废
          schedule(() => {
            if (immersivePending.current) window.location.href = url
          }, 3000)
          win.once('tauri://created', () => { immersivePending.current = false })
          win.once('tauri://error', () => { immersivePending.current = false; window.location.href = url })
        } catch {
          window.location.href = url  // 无权限/失败 → 回退应用内
        }
      })()
      return
    }
    // 网页端：命名窗口（同名复用+聚焦）；WebView/被弹窗拦截（返回 null）→ 回退应用内
    if (!tryOpenWorldWindow(boundWorldId, typeof conversationId === 'number' ? conversationId : undefined)) window.location.href = url
  }, [boundWorldId, conversationId, schedule])

  useEffect(() => {
    if (!conversationId) return
    const openedKey = conversationKey(conversationType, conversationId)
    setOpenedConversation(openedKey)
    setThinkingAgents(new Map())
    setTypingAgents(new Map())
    speakingTimers.current.forEach(clearTimeout)
    speakingTimers.current.clear()
    setSpeakingAgents(new Map())
    setMessages([])
    setReplyToId(null)
    newestIdRef.current = null
    oldestIdRef.current = null
    setHasMoreBefore(false)
    hasMoreAfterRef.current = false
    setHasMoreAfter(false)
    searchLocateSeqRef.current += 1
    setSearchOpen(false)
    setSearchHitId(null)
    pendingLiveRef.current = []
    pendingSearchLocateRef.current = null
    setEntryUnread(null)
    entryUnreadRef.current = null
    setUnreadSnapshotReady(false)
    setLiveUnseenIds([])
    liveUnseenRef.current = []
    setAtBottom(true)
    loadedConversationRef.current = null
    autoReadDoneRef.current = false
    // 进入会话时取一次未读快照，并立即清掉会话列表中的未读角标。
    // 列表尚未加载或尚未包含该会话时，等待列表加载后补取一次；快照之后不再随列表变化。
    const takeUnreadSnapshot = (): boolean => {
      const lists = getChatLists()
      if (!lists.loaded) return false
      const exists = conversationType === 'group'
        ? lists.groups.some((g: any) => g.id === Number(conversationId))
        : lists.sessions.some((s: any) => s.session_id === String(conversationId))
      if (!exists) return false
      const snapshot = openConversationUnread(conversationType, conversationId)
      entryUnreadRef.current = snapshot
      setEntryUnread(snapshot)
      setUnreadSnapshotReady(true)
      return true
    }
    let stopUnreadWatch: (() => void) | null = null
    if (!takeUnreadSnapshot()) {
      stopUnreadWatch = subscribeChatLists(() => {
        if (takeUnreadSnapshot()) {
          stopUnreadWatch?.()
          stopUnreadWatch = null
        }
      })
    }
    // 上一屏未完成的收尾动作不进入新会话：列表组件在会话身份变化时重置滚动与测量状态
    immersivePending.current = false
    // 世界门属于当前群：上一屏的绑定状态与弹窗不进入新会话
    setBoundWorldId(null)
    setWorldModalOpen(false)
    setLoadFailed(false)
    setLoadingState('initial')
    // 进入对话时查询当前 AI 思考、输入与说话状态，组件重建后恢复活动指示器
    const activityUrl = conversationType === 'group'
      ? `/groups/${conversationId}/activity`
      : `/dm/${conversationId}/activity`
    api.get<Record<string, {name: string; avatar_url: string | null; state?: string}>>(activityUrl).then(active => {
      if (activeConversationRef.current !== openedKey) return
      const thinking = new Map<number, {name: string; avatarUrl: string | null}>()
      const typing = new Map<number, {name: string; avatarUrl: string | null}>()
      // 恢复三种状态，正在合成语音的状态也要恢复为说话中
      Object.entries(active).forEach(([id, info]) => {
        const item = { name: info.name, avatarUrl: info.avatar_url }
        if (info.state === 'speaking') holdSpeaking(Number(id), item)
        else if (info.state === 'typing') typing.set(Number(id), item)
        else thinking.set(Number(id), item)
      })
      if (thinking.size > 0) setThinkingAgents(thinking)
      if (typing.size > 0) setTypingAgents(typing)
    }).catch(() => {})

    let cancelled = false
    const init = async () => {
      try {
        // 群视界门：群聊绑定世界时先显示全屏弹窗，选择标准界面后再加载消息
        if (conversationType === 'group') {
          try {
            const wr = await api.get<{ world_id: number }>(`/worlds/by-entity?entity_type=group&entity_id=${conversationId}`)
            if (wr.world_id) {
              if (cancelled) return
              setBoundWorldId(wr.world_id)
              setWorldModalOpen(true)
              return
            }
          } catch { /* 未绑定世界 */ }
          if (cancelled) return
        }
        await loadInitialMessages()
      } catch (err) {
        console.error('初始化失败:', err)
        if (!cancelled) {
          setLoadFailed(true)
          setLoadingState(null)
        }
      }
    }
    init()
    return () => {
      cancelled = true
      stopUnreadWatch?.()
      setOpenedConversation(null)
      // 离开会话时恢复本地未读，只处理服务端尚未确认的部分：页面始终不可见导致入场未读
      // 没有自动标读，或入场后未看到且尚未上报已读的实时消息。已经上报的已读由服务端快照校正；
      // 上报失败或响应缺少快照时，useReadCursor 重拉会话列表。
      const live = liveUnseenRef.current
      const entry = entryUnreadRef.current
      const entryPending = entry != null && !autoReadDoneRef.current
      if (entryPending || live.length > 0) {
        const firstCandidates = [
          entryPending ? entry.firstUnreadId : null,
          live.length > 0 ? live[0] : null,
        ].filter((n): n is number => n != null)
        restoreConversationUnread(conversationType, conversationId, {
          unreadCount: (entryPending ? entry.unreadCount : 0) + live.length,
          firstUnreadId: firstCandidates.length > 0 ? Math.min(...firstCandidates) : null,
          lastMessageId: newestIdRef.current,
        })
      }
    }
  }, [conversationId, conversationType, loadInitialMessages, setAtBottom])

  // 断线重连：把掉线期间漏掉的消息补上（WS 只推「此刻之后」的，掉线那一段没人补，
  // 不补的话列表就永久断成两截）。首次连接不算重连——那条路由初始加载负责。
  const wasConnectedRef = useRef(false)
  useEffect(() => {
    if (!connected) {
      wasConnectedRef.current = false
      return
    }
    // 历史定位窗口下方还有未加载消息：重连不补缺口，由向下滚动或回到底部分页加载
    if (wasConnectedRef.current && !hasMoreAfterRef.current) catchUpFrom(newestIdRef.current)
    wasConnectedRef.current = true
  }, [connected, catchUpFrom])

  // ============================================================
  // 未读：贴底 = 正在读
  // ============================================================

  // 上报贴底跟随的会话。只有贴底且页面可见时，已读游标才推进到最新一条。
  useEffect(() => {
    // 历史定位窗口下方还有未加载消息时不在跟随最新，避免把窗口内最新一条当作会话已读位
    if (!conversationId || !isAtBottom || hasMoreAfter) {
      setFollowingConversation(null)
      return
    }
    setFollowingConversation(conversationKey(conversationType, conversationId))
    return () => setFollowingConversation(null)
  }, [conversationType, conversationId, isAtBottom, hasMoreAfter])

  const reading = useFollowingConversationKey() === conversationKey(conversationType, conversationId)

  // 贴底且页面可见时，入场后到达的未看消息全部视为已看到，本地列表未读同时清零
  useEffect(() => {
    if (!reading) return
    if (liveUnseenRef.current.length > 0) {
      liveUnseenRef.current = []
      setLiveUnseenIds([])
    }
    markConversationRead(conversationType, conversationId)
  }, [reading, liveUnseenIds.length, conversationType, conversationId])

  // 贴底跟随期间收到新消息或回到最新时，把已读游标延迟上报到客户端已知最新一条；
  // 合并窗口内的多次触发只发送一个请求，目标取最大消息 id；服务端已确认的更大已读位会跳过本次上报。
  const newestId = messageBounds.newestId
  useEffect(() => {
    if (!reading || newestId == null) return
    markRead(newestId)
  }, [reading, newestId, markRead])

  // 打开会话即标读：页面可见且首屏加载完成后，请求服务端把本人已读位推进到请求时的最新一条，
  // 不要求先滚到底部，也不依赖客户端已加载消息的末项。页面不可见时不标，切回前台时补一次；
  // 之后的新消息仍由贴底逻辑上报。成功响应的权威快照会覆盖会话列表未读。
  // 未读快照与未读线保留到本次会话结束，供回看时定位。
  useEffect(() => {
    if (!conversationId || loadingState !== null || messages.length === 0 || loadFailed) return
    if (!unreadSnapshotReady) return
    if (loadedConversationRef.current !== conversationKey(conversationType, conversationId)) return
    if (autoReadDoneRef.current) return
    const mark = () => {
      if (autoReadDoneRef.current || !isPageVisible()) return
      autoReadDoneRef.current = true
      document.removeEventListener('visibilitychange', mark)
      markRead(null, true)
    }
    mark()
    if (autoReadDoneRef.current) return
    document.addEventListener('visibilitychange', mark)
    return () => document.removeEventListener('visibilitychange', mark)
  }, [conversationId, conversationType, loadingState, messages.length, loadFailed, unreadSnapshotReady, markRead])

  // ============================================================
  // Mermaid 错误报告
  // ============================================================
  // 用 ref 存 handleSend，避免每次渲染重建事件监听
  const handleSendRef = useRef<typeof handleSend>(null as any)
  // handleSendRef.current 在后面 handleSend 定义后赋值
  useEffect(() => on('mermaid:report-error', (payload) => {
    if (payload?.message) {
      handleSendRef.current(payload.message)
    }
  }), [])

  // ============================================================
  // @提及逻辑（仅群聊）
  // ============================================================

  // 文件上传处理（超限/失败记成错误态附件，不再 alert 打断流程）
  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files?.length) attachments.pick(e.target.files)
    // 清空 input 以便重复选择同一文件
    e.target.value = ''
  }


  const handleSend = async (text: string) => {
    if (!text.trim() && attachments.items.length === 0) return
    if (!conversationId) return
    if (!connected) return

    // 还有上传中 / 上传失败的文件 → 不发（hook 已把状态标在附件条上）
    if (attachments.uploading || attachments.hasError) return

    const readyAttachments = attachments.ready
    // 历史定位窗口中发送消息前先回到最新，避免新消息与当前窗口之间出现缺口
    if (hasMoreAfterRef.current) await returnToLatest()
    // 引用目标已撤回或不存在时自动去掉该 reply_to，正文仍正常发送
    sendMessage(text.trim(), replyIdToSend(replyDraft), readyAttachments.length > 0 ? readyAttachments : undefined)
    setReplyToId(null)
    // 发送后清除输入中状态
    if (typingRef.current) {
      typingRef.current = false
      sendTyping(false)
    }
    clearDraft(conversationType, conversationId)
    attachments.clear()
    emit('chat:refresh', { type: 'message_sent' })
  }
  // 故意在 render 里赋值（不放进 effect）：mermaid 错误事件可能在本轮 effect 跑完前就到，
  // 走 effect 同步会在那之前拿到 null
  handleSendRef.current = handleSend

  // ============================================================
  // 渲染
  // ============================================================

  // 世界门是「群聊面板」级浮层：本组件里的 absolute 只到消息区，面板顶部标题栏会露在遮罩外面，
  // 所以整块交给 ChatArea 的面板容器渲染；宿主还没就绪时就地渲染，避免门没出现而消息也不加载
  // 头部下面是常驻的「在沉浸式界面打开」入口（只在绑定世界的群里）。它不占布局，
  // 但消息顶部要给它让出高度：WORLD_STRIP_H 就是这条的高度
  const showWorldStrip = conversationType === 'group' && boundWorldId != null && !worldModalOpen
  // 顶部提示条：统一交给 NoticeStack 排（order 小的在上）。重连比世界入口更急，所以压在它上面；
  // 它的总高度由下面 --header-strip 让给消息区，条浮着、消息不会钻到条底下。
  // 全局服务状态条可见时由它说明连接问题；实时通道单独断开（HTTP 正常）时仍由本组件提示
  const notices: NoticeItem[] = []
  if (reconnecting && !serviceStatus.visible) {
    notices.push({
      id: 'reconnecting', order: 10, tone: 'accent',
      icon: <Loader2 size={12} className="animate-spin" />,
      text: t('chat:reconnecting'),
    })
  } else if (gaveUp && !serviceStatus.visible) {
    // 自动重连到上限后必须给出口：否则用户面对的是一个永远不动的「正在重连」
    notices.push({
      id: 'reconnect-failed', order: 10, tone: 'accent',
      icon: <WifiOff size={12} />,
      text: t('chat:reconnectFailed'),
      onClick: retryNow,
    })
  }
  if (showWorldStrip) {
    notices.push({
      id: 'world-immersive', order: 20, tone: 'primary',
      icon: <Gamepad2 size={12} />,
      text: t('chat:worldEnterImmersive'),
      onClick: openImmersive,
    })
  }
  const worldGate = worldModalOpen && boundWorldId != null && conversationType === 'group' ? (
    <div className="absolute inset-0 z-toast flex items-center justify-center bg-black/70 backdrop-blur-sm">
      <div className="w-full max-w-md mx-4 max-h-full overflow-y-auto bg-surface rounded-dialog border border-primary-500/30 elev-2xl p-8 text-center">
        <div className="mb-4"><Globe size={48} className="mx-auto text-primary-400" /></div>
        <h2 className="text-lg font-semibold text-textPrimary">{t('chat:worldGateTitle')}</h2>
        <p className="text-sm text-textMuted mt-2 mb-7">{t('chat:worldGateSubtitle')}</p>
        <div className="space-y-2.5">
          <button onClick={openImmersive} className="btn btn-md btn-primary w-full gap-1.5">
            <Gamepad2 size={14} /> {t('chat:worldGateImmersive')}
          </button>
          <button
            onClick={closeWorldModal}
            className="btn btn-md btn-outline w-full"
          >
            <Settings size={12} /> {t('chat:worldGateStandard')}
          </button>
        </div>
      </div>
    </div>
  ) : null

  return (
    // min-h-0 不能省：没有它 flex 项的 min-height 是 auto，消息区会按内容撑高、
    // 底部输入区被顶到它下面去，看着就是"输入框压住了最后几条消息"（玻璃改成透明后才看得见）
    <div
      className="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden relative"
      style={{ '--composer-inset': `${composerH}px` } as React.CSSProperties}
    >
      {/* 顶部提示条：统一一处渲染、按 order 从上往下排，高度由 --header-strip 让给消息区 */}
      <NoticeStack items={notices} />

      {/* 聊天内消息搜索：顶栏搜索栏覆盖头部，结果面板浮在消息上方 */}
      {searchOpen && (
        <ChatSearch
          conversationType={conversationType}
          conversationId={conversationId}
          onClose={closeSearch}
          onSelectHit={handleSearchHit}
          onClearHit={handleSearchClear}
        />
      )}

      {/* 隐藏的文件输入（附件按钮触发） */}
      <input
        ref={fileInputRef}
        type="file"
        multiple
        className="hidden"
        onChange={handleFileSelect}
      />

      {/* 错误 Toast */}
      {errors.length > 0 && (
        <div className="absolute right-4 z-modal space-y-1 max-w-sm" style={{ top: 'calc(var(--header-inset, 0px) + 1rem)' }}>
          {errors.map((err) => (
            <div
              key={err.timestamp}
              className="flex items-start gap-2 bg-rose-500/10 border border-rose-500/20 text-rose-400 rounded-card px-3 py-2 text-sm elev-lg "
            >
              <AlertTriangle size={14} className="shrink-0 mt-0.5" />
              <span className="flex-1">{err.message}</span>
              <button onClick={clearErrors} className="shrink-0 text-rose-400/60 hover:text-rose-400">
                <X size={14} />
              </button>
            </div>
          ))}
        </div>
      )}

      {/* 撤回提示：通道侧没撤掉这类"半成功"必须让人看见，不能假装全撤了 */}
      {revokeNotice && (
        <div className="absolute right-4 z-modal max-w-sm" style={{ top: 'calc(var(--header-inset, 0px) + 0.75rem)' }}>
          <div className="flex items-start gap-2 bg-amber-500/10 border border-amber-500/20 text-amber-500 rounded-card px-3 py-2 text-sm elev-lg ">
            <AlertTriangle size={14} className="shrink-0 mt-0.5" />
            <span className="flex-1">{revokeNotice}</span>
            <button onClick={() => setRevokeNotice(null)} className="shrink-0 text-amber-500/60 hover:text-amber-500">
              <X size={14} />
            </button>
          </div>
        </div>
      )}

      {/* 群视界全屏入口：渲染进群聊面板（见 worldGate），先弹窗、不加载消息；选「标准界面」才关并加载 */}
      {worldGate && (overlayHost ? createPortal(worldGate, overlayHost) : worldGate)}

      {/* 消息列表：外层不滚动，专门用来挂拖拽蒙版（放进滚动容器会随内容滚走）；
          containerRef 必须留在内层——虚拟列表靠它读 scrollTop */}
      <div
        className="flex-1 min-h-0 relative"
        // 输入区浮在消息上，它占掉的高度只有 composerH 一个来源，但要用两种载体送出去：
        // ① --composer-inset（CSS 变量，给 .chat-scroll 的 padding-bottom 用——只有 CSS 能读变量）
        // ② data-composer-inset（下一层滚动容器上的属性，给 MobileScrollbar 量轨道用——
        //    它在滚动回调里读数，读 dataset 是纯 JS，读变量得 getComputedStyle，每帧强制一次样式重算）
        // 两处都是同一个数字，改高度时不用管这里，ResizeObserver 会把两者一起刷新
        style={{
          '--composer-inset': `${composerH}px`,
          // 头部下面压着的提示条（重连、沉浸入口…）：条数 × 每条高度，一起算进顶部留白
          '--header-strip': notices.length ? `calc(${notices.length} * ${NOTICE_H})` : '0px',
        } as React.CSSProperties}
        {...attachments.zoneProps('list')}
      >
        <DropMask {...attachments.dropState('list')} label={t('chat:dropToAdd')} />
        <MessageList
          ref={listRef}
          conversationKey={`${conversationType}:${conversationId}`}
          conversationType={conversationType}
          messages={messages}
          renderMessage={renderMessage}
          entryUnread={hasMoreAfter ? null : entryUnread}
          liveUnseenIds={hasMoreAfter ? [] : liveUnseenIds}
          userId={userId ?? 0}
          hasMoreBefore={hasMoreBefore}
          hasMoreAfter={hasMoreAfter}
          loadingState={loadingState}
          loadFailed={loadFailed}
          onRetryInitial={retryInitialMessages}
          onLoadOlder={loadOlder}
          onLoadNewer={loadNewer}
          onAtBottomChange={setAtBottom}
          onLiveSeen={handleLiveSeen}
          onLocateUnread={handleLocateUnread}
          composerH={composerH}
          containerRef={containerRef}
          highlightMessageId={searchHitId}
          onReturnToLatest={returnToLatest}
        />
      </div>

      {/* 输入区浮在消息之上：不占布局空间，消息从它底下滚过去（和手机端底部菜单同一个做法）。
          高度由 ResizeObserver 量出来，垫进消息列表的 paddingBottom */}
      <div
        ref={composerRef}
        className="absolute inset-x-0 bottom-0 z-10 px-3 pt-1 pb-3"
        // 与手机端悬浮菜单同一条安全区规则：刘海屏底部留白算进去，胶囊才不会被手势条压住
        style={{ paddingBottom: 'calc(0.75rem + env(safe-area-inset-bottom, 0px))' }}
        {...attachments.zoneProps('input')}
        {...attachments.pasteProps}
      >
        <DropMask {...attachments.dropState('input')} label={t('chat:dropToAdd')} />
        {/* 活动状态栏：贴输入框上沿，跟输入区一起浮起来（它的高度会被 composerH 量进去，
            消息区留白自动让开，不会压住最后一条） */}
        <ActivityBar users={activityUsers} />

        {/* 附件预览列表（与群视界世界对话共用同一组件） */}
        <AttachmentChips items={attachments.items} onRemove={attachments.remove} errorText={t('chat:uploadFailed')} />

        {replyDraft && (
          <div className="flex items-center gap-2 px-3 py-1.5 rounded-t-xl border border-border bg-surface/50">
            {/* 与气泡里的引用同一份实现：竖线、名字在前、缩略图跟名字后面；撤回/缺失只显示占位文案 */}
            <QuotedMessage
              sender={replyDraft.sender}
              content={replyDraft.content}
              image={replyDraft.image}
              revoked={replyDraft.revoked}
              missing={replyDraft.missing}
              prefix="回复 "
              lines={1}
              thumbClass="w-7 h-7"
            />
            <button onClick={() => setReplyToId(null)} className="icon-btn icon-btn-sm shrink-0">
              <X size={14} />
            </button>
          </div>
        )}
        {/* 输入框自带高度拖拽手柄（见 ChatInput 的 onResizeHeight）：手柄贴在输入框顶边，
            活动状态栏、附件预览与引用条排在它上方 */}
        <ChatInput
          ref={textareaRef}
          conversationType={conversationType}
          conversationId={conversationId}
          t={t}
          onSend={handleSend}
          connected={connected}
          onSendFile={() => fileInputRef.current?.click()}
          hasAttachments={attachments.items.length > 0}
          groupMembers={groupMembers}
          inputHeight={inputHeight}
          onResizeHeight={setInputHeight}
        />
      </div>

      {/* 资料卡 */}
      {/* 手机端滚动条：轨道止于浮起的输入区上沿（底边读容器上的 data-composer-inset） */}
      {/* 全端同一根：手机上它为了绕开悬浮输入区，桌面上同样没有原生条（.chat-scroll 已收起） */}
      <MobileScrollbar containerRef={containerRef} always />

      {profileCard && (
        <ProfileCard
          entityType={profileCard.type as 'human' | 'ai'}
          entityId={profileCard.id}
          entityName={profileCard.name}
          state={profileCard.state}
          onClose={() => setProfileCard(null)}
        />
      )}
    </div>
  )
}
