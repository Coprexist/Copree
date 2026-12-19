import { memo, useState, useMemo, useEffect, type ReactNode } from 'react'
import { emit } from '../utils/events'
import { useBubbleDark } from '../hooks/useBubbleDark'
import { FileIcon, Download, Globe, ShieldAlert, MessageSquare, MoreHorizontal } from 'lucide-react'
import { formatMessageTime } from '../utils/time'
import { formatFileSize } from '../utils/format'
import { avatarGradient } from '../utils/avatar'
import { copyText } from '../utils/clipboard'
import { isMarkdownFile } from '../utils/mime'
import { downloadMarkdownAsWord, wordDownloadErrorText } from '../utils/markdownExport'
import { useLang, useT } from '../i18n/I18nContext'
import { api, fileDownloadUrl } from '../api/client'
import { voiceCollectName } from '../utils/voiceCollectName'
import { attachmentImageSizing } from '../hooks/useAttachmentUpload'
import FilePreviewModal from './FilePreviewModal'
import InvitationCard from './InvitationCard'
import ChannelContent from './ChannelContent'
import VoiceMessage from './VoiceMessage'
import { parseChannelContent } from '../utils/channelText'
import { MenuItem, MenuPanel } from './ui'
import AvatarImage from './ui/AvatarImage'
import RemarkName from './RemarkName'
import { avatarInitial } from '../utils/remark'
import { useRemark } from '../hooks/useRemarks'
import { useTimeTick } from '../hooks/useTimeTick'
import type { ReplyPreview } from '../utils/replyPreview'
// CSS 变量：isMine 直接决定配色（不用 getComputedStyle，性能快）。
// 表格配色：浅色气泡走当前主题的 --tw-table-*；深色气泡取深色主题那套，避免亮色表格压在深底上。
const DARK_VARS = [
  '--b-link-r:255', '--b-link-g:255', '--b-link-b:255', '--b-link-a:0.85',
  '--b-code-r:255', '--b-code-g:255', '--b-code-b:255', '--b-code-a:0.15',
  '--b-pre-r:0',    '--b-pre-g:0',    '--b-pre-b:0',    '--b-pre-a:0.2',
  '--b-hr-r:255',   '--b-hr-g:255',   '--b-hr-b:255',   '--b-hr-a:0.2',
  '--b-thead:var(--tw-table-head-dark)', '--b-zebra:var(--tw-table-zebra-dark)',
  '--b-hover:var(--tw-table-hover-dark)', '--b-table-border:var(--tw-table-border-dark)',
  '--b-scrollbar-r:255_255_255', '--b-scrollbar-a:0.3',
  /* 气泡彩色文字（深色底用亮色） */
  '--b-text-red:255 100 100', '--b-text-orange:255 180 50', '--b-text-gold:255 215 0',
  '--b-text-green:80 220 120', '--b-text-blue:100 150 255', '--b-text-purple:180 130 255',
  '--b-text-pink:255 130 200', '--b-text-gray:180 180 180',
]

const LIGHT_VARS = [
  '--b-link-r:initial',
  /* 气泡彩色文字（浅色底用标准色） */
  '--b-text-red:220 50 50', '--b-text-orange:220 130 0', '--b-text-gold:180 140 0',
  '--b-text-green:20 150 60', '--b-text-blue:50 100 220', '--b-text-purple:130 80 200',
  '--b-text-pink:220 80 150', '--b-text-gray:100 100 100',
]

/** 「收进我的文件」在单个附件上的状态：收进去之后这一项就变成「移出」 */
type CollectState = 'idle' | 'keep' | 'remove' | 'done' | 'failed'

/** 弹跳三点 */
const BouncingDots = ({ className = '' }: { className?: string }) => (
  <span className={`inline-flex gap-0.5 ${className}`}>
    <span className="w-1 h-1 bg-current rounded-full animate-bounce" style={{ animationDelay: '0ms' }} />
    <span className="w-1 h-1 bg-current rounded-full animate-bounce" style={{ animationDelay: '150ms' }} />
    <span className="w-1 h-1 bg-current rounded-full animate-bounce" style={{ animationDelay: '300ms' }} />
  </span>
);

interface MessageBubbleProps {
  senderName: string
  senderAvatarUrl?: string | null
  content: string
  isMine: boolean
  createdAt: string
  state?: string
  senderType?: string
  senderId?: number
  thinking?: boolean
  isTyping?: boolean
  sourcePublicId?: string | null
  /** 消息入口通道：'qq' = 从 QQ 进来的（界面画来源标识用） */
  via?: string | null
  attachments?: Array<{file_id?: number, name?: string, size?: number, mime_type?: string, transcript?: string, type?: string, invitation_id?: number, group_name?: string, inviter_name?: string, status?: string,
    // 导入别处历史时，有些附件只有元数据：available=false 表示「无原文件」，
    // 它没有 file_id，不能走下载/预览，渲染成另一种胶囊（见 missingAtts）
    available?: boolean, reason?: string,
    // 表情身份：入口把 [表情:名字] 摘成了图片附件（见 plugin.catalog.take_image_faces），
    // 字节层面它和普通图片一样，只有这份元数据能区分。
    // size 是显示档位（后端 emoji_face 归一成 s/m/l）：s 是行内小表情，m/l 是贴纸级
    emoji?: { pack?: string; id?: string; name?: string; size?: 's' | 'm' | 'l' }}> | null
  messageType?: string
  messageId?: number
  /** 回复引用：image 是被引用那条里的第一张图，显示成小图（纯文字的消息没有）；revoked/missing 显示占位 */
  replyTo?: ReplyPreview | null
  onAvatarClick?: (type: string, id: number, name: string, state?: string) => void
  onReply?: (messageId: number, senderName: string, content: string) => void
  /** 点引用条跳回被引用的消息：由消息列表提供，消息列表按自身高度表定位（虚拟列表下目标可在渲染窗口外） */
  onJumpToMessage?: (messageId: number) => void
  /** 这条被撤回了：正文不再显示，只留一句占位 */
  revoked?: boolean
  onRevoke?: (messageId: number) => void
  /** 语音文稿：file_id → 说了什么（家在 file_metadata，按 id 取，不复存在消息里） */
  transcripts?: Record<number, string>
}

/** 气泡里表情的尺寸：s 是行内小表情（跟 unicode 那档对齐），m/l 是贴纸，按正常图片大小画。
 *
 *  2026-11-29 之前这里一律 1.15em，大肥鱼那种整张图也被压成行内小图——档位从后端附件快照的
 *  emoji.size 来（历史消息没带档位就按默认 m，与后端 EMOJI_SIZE_DEFAULT 一致）。
 */
const EMOJI_BUBBLE_SIZE: Record<string, string> = {
  s: 'inline-block w-[1.15em] h-[1.15em] align-[-0.2em]',
  m: 'inline-block w-28 h-28 align-middle object-contain',
  l: 'inline-block w-44 h-44 align-middle object-contain',
}

function fileIconColor(mimeType: string): string {
  if (mimeType.startsWith('image/')) return 'text-mint-400'
  if (mimeType.startsWith('video/')) return 'text-rose-400'
  if (mimeType.includes('pdf')) return 'text-rose-400'
  if (mimeType.includes('zip') || mimeType.includes('tar') || mimeType.includes('gz')) return 'text-accent-400'
  return 'text-primary-400'
}

// 共享 Markdown 渲染（GFM/公式/代码高亮/彩色文字），见 shared/MarkdownContent
import MarkdownContent from './shared/MarkdownContent'
import QuotedMessage from './shared/QuotedMessage'

const MessageBubble = memo(function MessageBubble({
  senderName, senderAvatarUrl, content, isMine, createdAt, state,
  senderType, senderId, thinking, isTyping, sourcePublicId, via, attachments, messageType, onAvatarClick, messageId, replyTo, onReply, onJumpToMessage, revoked, onRevoke, transcripts,
}: MessageBubbleProps) {
  const lang = useLang()
  const t = useT()
  useTimeTick()  // 全局 tick，驱动相对时间更新（不需要返回值）

  const [previewFile, setPreviewFile] = useState<{ file_id: number; name: string; size: number; mime_type: string } | null>(null)
  const [invStatus, setInvStatus] = useState<string | null>(null)
  // 哪一层的菜单开着：'msg' = 这条消息，'a:{file_id}' = 某一个附件。
  // 一条消息能带好几份文件，操作单位是附件，所以不能只有一个布尔。
  const [openMenuKey, setOpenMenuKey] = useState<string | null>(null)
  // 「收进我的文件」按附件记状态：收完那一项变成「移出我的文件」，
  // 别的附件不受影响（多附件消息里这不是一条整体状态）
  const [collect, setCollect] = useState<Record<number, CollectState>>({})
  // 文稿默认展开；收了之后这条消息记住（只在这一条上生效，不落库）
  const [showTranscript, setShowTranscript] = useState(true)
  const [copied, setCopied] = useState(false)
  const [wordError, setWordError] = useState('')
  useEffect(() => {
    if (!wordError) return
    const timer = setTimeout(() => setWordError(''), 4000)
    return () => clearTimeout(timer)
  }, [wordError])
  // 发送者备注：群里的成员被设过备注时，头像首字与名字都按「备注（原名）」显示
  const { value: senderRemark } = useRemark('user', senderId ?? 0)

  /** 复制这条消息的正文（就是界面上看到的那份：@ 已经渲染成名字） */
  const handleCopy = async () => {
    if (!(await copyText(content))) return
    setCopied(true)
    // 让「已复制」在菜单里停留一下再收起，不然点完什么都没有只剩下安静
    setTimeout(() => {
      setCopied(false)
      setOpenMenuKey(null)
    }, 900)
  }

  // 操作菜单：点外面或按 Esc 就收。菜单现在有多个（消息一个、每个附件一个），
  // 靠 data-menu-anchor 认"点的是不是当前这层"——点别的附件的三点时直接切过去，不该先关再点。
  useEffect(() => {
    if (!openMenuKey) return
    const onDown = (e: MouseEvent) => {
      const anchor = (e.target as Element | null)?.closest?.('[data-menu-anchor]')
      if (!anchor || anchor.getAttribute('data-menu-anchor') !== openMenuKey) setOpenMenuKey(null)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpenMenuKey(null)
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [openMenuKey])

  // 气泡里表格/代码/链接的昼夜配色，转成 inline style 挂在气泡上。
  // 深浅判定只有 useBubbleDark 一处：它读主题上下文而非 <html> 的 dark class（那个 class 由
  // ThemeProvider 在 effect 里同步，渲染阶段读到的还是上一个主题），正文彩色文字用的是同一个函数
  const darkBubble = useBubbleDark(isMine)
  const tableVars = useMemo(() => {
    const vars = darkBubble ? DARK_VARS : LIGHT_VARS
    const obj: Record<string, string> = {}
    for (const v of vars) {
      const idx = v.indexOf(':')
      if (idx !== -1) obj[v.slice(0, idx).trim()] = v.slice(idx + 1).trim()
    }
    return obj
  }, [darkBubble])


  const invAtt = attachments?.find(a => a.type === 'group_invitation')
  const isInvitation = messageType === 'group_invitation' && invAtt
  const currentStatus = invStatus || invAtt?.status || 'pending'
  // 附件分两类：能下载的（有 file_id）与「只有元数据」的（导入的历史里常见）。
  // 后者的 available=false，统一渲染成「无原文件」胶囊，不假装有原图。
  const allFileAtts = attachments?.filter(a => a.type !== 'group_invitation') || []
  const missingAtts = allFileAtts.filter(a => a.available === false)
  const fileAtts = allFileAtts.filter(a => a.available !== false)
  // 可下载的附件（邀请卡片不是文件）。单附件下它自己，多附件一次下全部：
  // 菜单文案跟着数量走，不能还写"下载"却只给第一个
  const downloadable = fileAtts.filter(a => a.file_id)
  const downloadAttachments = () => {
    // 一次手势里连续点多个 <a download>：浏览器会排队，Chrome 首次多问一句"允许下载多个文件"，
    // 比让我们自己 setTimeout 更稳（延时后就不再算作同一次用户手势了）
    for (const att of downloadable) {
      const a = document.createElement('a')
      a.href = fileDownloadUrl(att.file_id!)
      a.download = att.name || 'file'
      a.click()
    }
  }
  // 「收进我的文件」：操作单位是**附件**——一条消息能带好几份语音/图/文件，
  // 收哪一份必须说清楚。语音的标题是「谁发的 + 前几个字」，因为收进去之后
  // 文件名就是它在存储里的标题（见 utils/voiceCollectName）。
  const transcriptOf = (att: { file_id?: number; transcript?: string }) =>
    (att.file_id ? transcripts?.[att.file_id] : undefined) ?? att.transcript
  const collectStateOf = (fid: number): CollectState => collect[fid] ?? 'idle'
  const collectLabelFor = (fid: number) => {
    const state = collectStateOf(fid)
    return state === 'remove' ? t('chat:removing')
      : state === 'done' ? t('chat:removeFromMine')
        : state === 'keep' ? t('chat:collecting')
          : state === 'failed' ? t('chat:collectFailed')
            : t('chat:collectToMine')
  }
  /** 收藏或移出这一份：收进去之后菜单项就变「移出我的文件」，再点就是移出 */
  const collectAttachment = async (att: {
    file_id?: number
    name?: string
    mime_type?: string
    transcript?: string
  }) => {
    const fid = att.file_id
    if (!fid) return
    const current = collectStateOf(fid)
    if (current === 'keep' || current === 'remove') return
    const removing = current === 'done'
    // 标题在收藏与移出两边必须同一个：移出按「我的空间里叫这个名字的那一条」精确删，
    // 只凭内容哈希会误伤我自己上传过的同字节文件
    const name = String(att.mime_type || '').startsWith('audio/')
      ? voiceCollectName({ sender: senderName, transcript: transcriptOf(att), createdAt })
      : (att.name || null)
    setCollect((v) => ({ ...v, [fid]: removing ? 'remove' : 'keep' }))
    try {
      if (removing) {
        await api.post('/fs/unkeep', name ? { file_id: fid, name } : { file_id: fid })
      } else {
        await api.post('/fs/keep', name ? { file_id: fid, name } : { file_id: fid })
      }
      setCollect((v) => ({ ...v, [fid]: removing ? 'idle' : 'done' }))
    } catch {
      setCollect((v) => ({ ...v, [fid]: 'failed' }))
      setTimeout(() => setCollect((v) => ({ ...v, [fid]: 'idle' })), 2000)
    }
  }
  /** 只下载这一份（多附件时的"全部下载"在消息菜单里，这里不做第二遍） */
  const downloadAttachment = (att: { file_id?: number; name?: string }) => {
    if (!att.file_id) return
    const a = document.createElement('a')
    a.href = fileDownloadUrl(att.file_id)
    a.download = att.name || 'file'
    a.click()
  }
  /** 把这份 Markdown 附件下载为 Word；失败提示走后端返回的可读原因 */
  const downloadAttachmentAsWord = async (att: { file_id?: number; name?: string }) => {
    if (!att.file_id) return
    setWordError('')
    try {
      await downloadMarkdownAsWord(att.file_id, att.name || 'document.md')
    } catch (e) {
      setWordError(wordDownloadErrorText(e, t('common:downloadAsWordFailed')))
    }
  }

  // 通道把卡片/聊天记录拍平成了正文：能还原就还原，认不出就照原样显示（解析器是纯函数，见 utils/channelText）
  const channelBlock = useMemo(
    () => (fileAtts.length ? null : parseChannelContent(content)),
    [content, fileAtts.length],
  )

  // 正文里的占位（[图片]、[表情:没钱]…）和附件是同一件事的两种说法。通道入站时把
  // "[图片]" 写进了正文（AI 需要知道"这里有一张图"），但人不需要同时看到图和这行字：
  // 有附件时把纯占位剥掉，剩下的话照常显示。
  // 附件名（用来判断正文里的"[文件] 名字"是不是在重复下面的附件卡片）
  const attachmentNames = useMemo(
    () => fileAtts.map((a) => String(a.name || '').trim()).filter(Boolean),
    [fileAtts],
  )
  const displayContent = useMemo(() => {
    if (!fileAtts.length) return content
    let text = content
      // 表情名本身可能自带方括号（QQ 里真有叫「[没钱]」的：正文是 [表情:[没钱]]），
      // 所以不能"遇到 ] 就收"，要多吃掉一个结尾括号，否则会剩一个孤零零的 ]
      .replace(/\[(?:图片|语音|视频|文件)\]|\[表情(?::[^\n]*?)?\]\]?/g, '')
    // "[文件] 名字"：名字已经写在下面的附件卡片上了，"清掉占位符"只做了一半。
    // 只在名字和某个附件完全一致时剥——否则正文里可能真有一句「[文件] 你自己看」。
    for (const name of attachmentNames) {
      text = text.split('[文件] ' + name).join('').split('[文件]' + name).join('')
    }
    return text
      .replace(/[ \t]+/g, ' ')
      .replace(/\n{3,}/g, '\n\n')
      .trim()
  }, [content, fileAtts.length, attachmentNames])

  // 只发媒体、没有文字的消息不套气泡：图片自己就是内容，外面再包一层圆角底只会显得脏。
  // 邀请卡与转发卡片**一律留气泡**：它们自己不画壳（见 InvitationCard / ChannelContent），
  // 气泡就是那张卡片的外框。两边都画，才是「框里套框」。
  // 撤回已在下面早返回，这里不再判 revoked
  const bareShell = !displayContent && !isTyping && fileAtts.length > 0
  // 无气泡的纯附件消息没有深色底可依：文字与控件按页面级浅底配色，不再套用深色气泡样式
  const onDarkBubble = darkBubble && !bareShell

  const handleAcceptInvitation = async (invitationId: number) => {
    try {
      await api.post(`/group-invitations/${invitationId}/accept`)
      setInvStatus('accepted')
      emit('group:list-changed')
    } catch (_) { /* ignore */ }
  }
  const handleRejectInvitation = async (invitationId: number) => {
    try {
      await api.post(`/group-invitations/${invitationId}/reject`)
      setInvStatus('rejected')
    } catch (_) { /* ignore */ }
  }

  // 气泡样式拆两层：背景层（上色+圆角边框+阴影，参与魔视界旋转）与内容层（文字颜色+布局）
  // 背景层 absolute inset-0 铺满外层，尺寸由内容层撑起，圆角边框天然对齐。
  // 外观本身（背景/边框/投影/圆角，含各自的夜间档与样式覆盖）都在 index.css 的 .bubble-face / .bubble-self 里，
  // 这里只挑语义名——改气泡长相不用进这个文件。系统提示保留独立的浅红样式。
  const bubbleBg = bareShell
    ? ''
    : isMine
      ? 'bubble-self'
      : senderType === 'system'
        ? 'bg-rose-50 dark:bg-rose-900/20 rounded-dialog rounded-tl-md border border-rose-200 dark:border-rose-800'
        : 'bubble-face'
  // 操作球（···）挂在哪：有气泡时是右上/左上的角标，纯媒体（语音、图）没有气泡可依，
  // 就退成"媒体行末尾的操作"，垂直居中落在那 20px 留白里（content 的 pr-5）
  const menuAnchor = bareShell
    ? 'top-1/2 -translate-y-1/2 right-0'
    : `-top-2 ${isMine ? '-left-2' : '-right-3'}`
  const menuAlign = bareShell || !isMine ? 'right-0' : 'left-0'
  // 有气泡时这颗球是"探出角标"，带一点投影才立得住；无气泡时它只是行尾操作，扁的才对
  const menuShadow = bareShell ? '' : 'elev-md'

  // 气泡正文文字色由样式的排版变量控制；无气泡的媒体行与系统提示保留各自的固定配色。
  const bubbleText = bareShell
    ? isMine ? 'text-bubbleInk' : 'text-textPrimary'
    : senderType === 'system'
      ? 'text-rose-900 dark:text-rose-300 text-sm leading-relaxed'
      : isMine
        ? 'text-[color:var(--tw-bubble-self-ink)]'
        : 'text-[color:var(--tw-bubble-face-ink)]'

  // 菜单分两层：'msg' 管这条消息（回复/复制/撤回/全部下载），'a:{file_id}' 管某一个附件
  // （下载这一份 / 收进我的文件 / 这一份的文稿）。一条消息发三份文件时，
  // 操作单位是附件——"收进我的文件"必须能指到具体哪一份。
  const showMenu = messageId != null
    && (onReply || onRevoke || displayContent || fileAtts.length > 0)
  const messageMenuKey = 'msg'
  // 纯语音消息的三点插在语音行尾（VoiceMessage 的 menuSlot）；此时气泡角上不再重复一颗
  const onlyVoice = fileAtts.length > 0
    && fileAtts.every(a => String(a.mime_type || '').startsWith('audio/'))
  // 气泡角上的消息级三点：有正文、或根本没有附件时才出现。
  // 纯附件消息（只发一张图/一条语音）已经有附件自己的三点，再来一颗就是两个三点并排，
  // 人还得猜哪个是哪个——消息级的「回复/撤回」这时并进附件菜单里。
  const messageMenuAtCorner = showMenu && (!!displayContent || fileAtts.length === 0)
  const bubbleMenu = messageMenuAtCorner

  /** 三点触发器：气泡角上是圆球，语音行尾是扁的，附件卡片角上是小圆点 */
  const menuTrigger = (key: string, variant: 'bubble' | 'media' | 'attach') => (
    <button
      type="button"
      onClick={() => setOpenMenuKey(v => (v === key ? null : key))}
      className={
        variant === 'bubble'
          ? `w-[22px] h-[22px] rounded-full bg-surface/90 text-primary-500 border border-primary-500/20 dark:border-primary-400/25 flex items-center justify-center hover:bg-primary-500/10 dark:hover:bg-elevated transition-colors ${menuShadow}`
          : variant === 'media'
            ? `w-6 h-6 rounded-control grid place-items-center shrink-0 transition-colors text-textMuted hover:text-textPrimary hover:bg-elevated ${menuShadow}`
            : 'w-6 h-6 rounded-full bg-surface/90 border border-border text-textMuted grid place-items-center hover:text-textPrimary hover:bg-elevated transition-colors elev-sm'
      }
      title={t('chat:actions')}
    >
      <MoreHorizontal size={variant === 'bubble' ? 13 : 14} />
    </button>
  )

  /** 一层菜单 = 触发器 + 面板；key 就是这一层的身份，data-menu-anchor 让外点关闭认得它 */
  const menuLayer = (key: string, variant: 'bubble' | 'media' | 'attach', items: ReactNode) => (
    <span data-menu-anchor={key} className="relative shrink-0">
      {menuTrigger(key, variant)}
      {openMenuKey === key && (
        <MenuPanel className={`absolute top-full mt-1 min-w-[6rem] w-max max-w-[14rem] z-modal ${menuAlign}`}>
          {items}
        </MenuPanel>
      )}
    </span>
  )

  /** 消息层的菜单：只有"这条消息"才有意义的事 */
  const messageMenuItems = (
    <>
      {onReply && (
        <MenuItem onClick={() => { setOpenMenuKey(null); onReply(messageId!, senderName, content) }}>
          {t('chat:reply')}
        </MenuItem>
      )}
      {!!content && (
        <MenuItem onClick={handleCopy}>{copied ? t('chat:copied') : t('chat:copy')}</MenuItem>
      )}
      {/* 单附件的下载在附件菜单里，这里只在多附件时给"全部" */}
      {downloadable.length > 1 && (
        <MenuItem onClick={() => { setOpenMenuKey(null); downloadAttachments() }}>
          {t('chat:downloadAll')}
        </MenuItem>
      )}
      {onRevoke && (
        <MenuItem onClick={() => { setOpenMenuKey(null); onRevoke(messageId!) }}>
          {t('chat:revoke')}
        </MenuItem>
      )}
    </>
  )

  /** 附件层的菜单：这一份能不能下载、能不能收进我的文件、有没有文稿 */
  const attachmentMenuItems = (att: {
    file_id?: number
    name?: string
    mime_type?: string
    transcript?: string
  }) => {
    const fid = att.file_id!
    return (
      <>
        <MenuItem onClick={() => { setOpenMenuKey(null); downloadAttachment(att) }}>
          {t('chat:download')}
        </MenuItem>
        {isMarkdownFile(att.name || '', att.mime_type || '') && (
          <MenuItem onClick={() => { setOpenMenuKey(null); void downloadAttachmentAsWord(att) }}>
            {t('common:downloadAsWord')}
          </MenuItem>
        )}
        <MenuItem onClick={() => collectAttachment(att)}>{collectLabelFor(fid)}</MenuItem>
        {String(att.mime_type || '').startsWith('audio/') && transcriptOf(att) && (
          <MenuItem onClick={() => { setOpenMenuKey(null); setShowTranscript(v => !v) }}>
            {showTranscript ? t('chat:hideTranscript') : t('chat:showTranscript')}
          </MenuItem>
        )}
        {/* 没有正文的纯附件消息：回复/撤回没有别的入口，跟着附件菜单走，
            这样一颗三点就把这条消息能做的事说完了（有正文时这些在气泡角那颗上） */}
        {!messageMenuAtCorner && onReply && (
          <MenuItem onClick={() => { setOpenMenuKey(null); onReply(messageId!, senderName, content) }}>
            {t('chat:reply')}
          </MenuItem>
        )}
        {!messageMenuAtCorner && onRevoke && (
          <MenuItem onClick={() => { setOpenMenuKey(null); onRevoke(messageId!) }}>
            {t('chat:revoke')}
          </MenuItem>
        )}
        {!messageMenuAtCorner && downloadable.length > 1 && (
          <MenuItem onClick={() => { setOpenMenuKey(null); downloadAttachments() }}>
            {t('chat:downloadAll')}
          </MenuItem>
        )}
      </>
    )
  }

  // 头像地址坏掉（文件被删、格式不对）时退回首字母渐变，别把浏览器的裂图图标露给用户
  const hasAvatar = !!senderAvatarUrl

  // 撤回不是"谁说的话"，是"这条没了"的系统提示：居中灰胶囊，不带头像、名字与气泡。
  // 以前它在气泡里按发信人左右对齐，看起来像对方还在说这句话。
  // 胶囊外观不在这里另拼——ui_system.md 的规矩是只用 .chip 这一处来源。
  // 这里是撤回的**唯一出口**：下面的气泡代码不必再判 revoked（判了也是死条件）。
  if (revoked) {
    return (
      <div className="flex justify-center mb-[var(--msg-mb)] msg-enter">
        {/* 名字与后半句分开排：宽度不够时先缩名字（truncate），后半句不缩 */}
        <span className="chip chip-muted select-none max-w-full">
          <span className="min-w-0 truncate">{senderName}</span>
          <span className="shrink-0">{t('chat:revokedSuffix')}</span>
        </span>
      </div>
    )
  }

  // Katex/表格/pre 溢出等不适合用 CSS 变量的样式继续用 Tailwind
  const layoutCls = [
    '[&_.katex-display]:overflow-x-auto',
    '[&_.katex-display]:-mx-1',
    '[&_.katex-display]:px-1',
    '[&_.katex]:text-inherit',
    '[&_.katex]:max-w-full',
    '[&_.katex]:overflow-x-auto',
    '[&_.katex]:overflow-y-hidden',
    '[&_.katex]:align-middle',
    '[&_pre]:overflow-x-auto',
    '[&_pre]:-mx-1',
    '[&_pre]:px-1',
    '[&_img]:max-w-full',
    '[&_img]:rounded-control',
    // 表格圆角（overflow 由 index.css overflow-x-auto 控制）
    '[&_.markdown-table-wrapper]:rounded-control',
    '[&_.markdown-table-wrapper]:border',
    '[&_.markdown-table-wrapper]:border-border',
    // 移除 wrapper 额外间距
    '[&_.markdown-table-wrapper]:my-0',
  ].join(' ')

  return (<>
    <div className={`flex gap-[var(--msg-gap)] mb-[var(--msg-mb)] msg-enter group ${isMine ? 'flex-row-reverse' : ''}`}>
      <div className="relative shrink-0">
        {!isMine && (thinking || isTyping) && (
          <div className="absolute -inset-0.5 rounded-full ai-pulse-active" />
        )}
        {hasAvatar ? (
          <div
            onClick={() => { if (onAvatarClick && senderType && senderId && senderType !== 'system' && senderType !== 'assistant') onAvatarClick(senderType, senderId, senderName, state) }}
            className={`relative w-[var(--avatar-size)] h-[var(--avatar-size)] rounded-full overflow-hidden ${senderType !== 'system' && senderType !== 'assistant' ? 'cursor-pointer hover:scale-105 transition-transform' : ''} elev-sm`}
            title={t('chat:viewProfile').replace('{name}', senderName)}
          >
            <div className={`absolute inset-px rounded-full ${avatarGradient(senderType, isMine, true)}`} />
            <AvatarImage
              src={senderAvatarUrl}
              alt={senderName}
              className="relative w-full h-full rounded-full object-cover"
              fallback={(
                <span className="relative w-full h-full flex items-center justify-center text-[length:var(--avatar-text-size)] font-bold text-white">
                  {senderType === 'system' ? <ShieldAlert size={16} className="text-white" /> : avatarInitial(senderRemark, senderName)}
                </span>
              )}
            />
          </div>
        ) : (
          <div
            onClick={() => { if (onAvatarClick && senderType && senderId && senderType !== 'system' && senderType !== 'assistant') onAvatarClick(senderType, senderId, senderName, state) }}
            className={`relative w-[var(--avatar-size)] h-[var(--avatar-size)] rounded-full flex items-center justify-center text-[length:var(--avatar-text-size)] font-bold ${avatarGradient(senderType, isMine, false)} ${senderType !== 'system' && senderType !== 'assistant' ? 'cursor-pointer hover:scale-105 transition-transform' : ''} elev-sm overflow-hidden`}
            title={senderType === 'system' ? '系统通知' : thinking ? t('chat:thinking') : isTyping ? t('chat:typing') : t('chat:viewProfile').replace('{name}', senderName)}
          >
            {senderType === 'system' ? <ShieldAlert size={16} className="text-white" />
              : (thinking || isTyping) ? <BouncingDots className="text-white/80" />
              : avatarInitial(senderRemark, senderName)}
          </div>
        )}
      </div>

      <div className={`max-w-[72%] ${isMine ? 'items-end' : 'items-start'}`}>
        <div className={`flex items-center gap-2 mb-1 flex-wrap ${isMine ? 'flex-row-reverse' : ''}`}>
          <span className={`text-xs font-medium ${senderType === 'system' ? 'text-rose-500' : 'text-textSecondary'}`}>
            <RemarkName remark={senderRemark} name={senderName} />
          </span>
          {via === 'qq' && (
            <span className="chip chip-primary shrink-0" title={t('chat:fromQq')}>
              <MessageSquare size={10} className="inline" /> {t('chat:fromQq')}
            </span>
          )}
          {via === 'import' && (
            <span className="chip chip-mint shrink-0" title={t('chat:fromImportHint')}>
              <Download size={10} className="inline" /> {t('chat:fromImport')}
            </span>
          )}
          {sourcePublicId && (
            <span className="chip chip-primary shrink-0" title={t('chat:fromInstance').replace('{publicId}', sourcePublicId)}>
              <Globe size={10} className="inline" /> {sourcePublicId.length > 15 ? sourcePublicId.slice(0, 15) + '...' : sourcePublicId}
            </span>
          )}
          <span className="text-3xs text-textMuted">{formatMessageTime(createdAt, lang)}</span>
          {thinking && <span className="text-3xs text-primary-400 animate-pulse font-medium">{t('chat:thinking')}</span>}
          {isTyping && <span className="text-3xs text-mint-400 animate-pulse font-medium">{t('chat:typing')}</span>}
        </div>
        <div className={`relative ${thinking || isTyping ? 'opacity-70' : ''}`}>
          {/* 背景层：只上色/圆角/边框/阴影，不含图片 → 天然被魔视界选中旋转；尺寸由外层决定 */}
          <div data-mv-force className={`absolute inset-0 ${bubbleBg}`} aria-hidden="true" />
          {/* 内容层：文字/图片/布局，不参与旋转（图片保持清晰） */}
          {/* 媒体消息右侧留出一点空：操作菜单（···）浮在内容右上角，不留空会压住时长 */}
          <div className={`bubble-content relative ${bareShell ? (onlyVoice ? '' : 'pr-5') : 'px-2.5 py-2 md:px-4 md:py-2.5'} break-words ${bubbleText} ${layoutCls}${darkBubble ? ' bubble-ink-light' : ''}`} style={tableVars}>
          {replyTo != null && (
            <div className={`flex items-start gap-1.5 mb-1.5 pb-1.5 border-b ${onDarkBubble ? 'border-white/20' : 'border-border'} cursor-pointer hover:opacity-80 transition-opacity`}
              onClick={() => onJumpToMessage?.(replyTo.id)}>
              {/* 引用的样子只有一处实现（shared/QuotedMessage）：竖线、顺序、配色都跟着那边走 */}
              <QuotedMessage
                sender={replyTo.sender}
                content={replyTo.content}
                image={replyTo.image}
                revoked={replyTo.revoked}
                missing={replyTo.missing}
                inverse={onDarkBubble}
              />
            </div>
          )}
          {isInvitation && invAtt ? (
            <InvitationCard invitationId={invAtt.invitation_id!} groupName={invAtt.group_name || ''} inviterName={invAtt.inviter_name || ''} message={undefined} status={currentStatus as 'pending' | 'accepted' | 'rejected'} onAccept={handleAcceptInvitation} onReject={handleRejectInvitation} isMine={darkBubble} />
          ) : isTyping ? (
            <BouncingDots className="text-primary-400 align-middle" />
          ) : channelBlock ? (
            <ChannelContent data={channelBlock} content={content} isMine={darkBubble} />
          ) : (
            displayContent ? <MarkdownContent content={displayContent} isMine={isMine} /> : null
          )}
          {fileAtts.length > 0 && (
            <div className={`${displayContent ? 'mt-2 pt-2 border-t' : ''} flex flex-wrap gap-1.5 ${onDarkBubble ? 'border-white/20' : 'border-border'}`}>
              {fileAtts.map(att => {
                const dlUrl = fileDownloadUrl(att.file_id!)
                const fid = att.file_id!
                const fname = att.name!
                const fsize = att.size!
                const fmime = att.mime_type!
                const menuKey = 'a:' + fid
                // 表情按自己的档位画：s 档是行内小表情（与 Markdown 里的表情图、单行预览的
                // EmojiText 同一档），m/l 档是贴纸，按正常图片大小铺开——整张图的表情不该被压成行内大小
                if (att.emoji) return (
                  <span key={fid} className="relative inline-block group/att">
                    <img
                      src={dlUrl}
                      alt={att.emoji.name || fname}
                      title={att.emoji.name || fname}
                      loading="lazy"
                      className={EMOJI_BUBBLE_SIZE[att.emoji.size || 'm'] || EMOJI_BUBBLE_SIZE.m}
                    />
                    <span className={`absolute -top-4 ${isMine ? 'left-0' : 'right-0'} opacity-0 group-hover/att:opacity-100 transition-opacity`}>
                      {menuLayer(menuKey, 'attach', attachmentMenuItems(att))}
                    </span>
                  </span>
                )
                if (fmime.startsWith('image/')) return (
                  // 每张图带自己的三点：图多的时候"收进我的文件"得知道是哪张
                  <span key={fid} className="relative inline-block max-w-full group/att">
                    <button type="button" onClick={() => setPreviewFile({ file_id: fid, name: fname, size: fsize, mime_type: fmime })} className="block max-w-full">
                      <img src={dlUrl} alt={fname} className={`max-w-[280px] max-h-[200px] rounded-control cursor-pointer hover:opacity-90 transition-opacity border border-white/10 ${attachmentImageSizing(att)}`} title={fname} loading="lazy" />
                    </button>
                    {/* 三点跟着气泡的方向走：自己的消息在左（和气泡角标同一侧），对方在右 */}
                    <span className={`absolute top-1.5 ${isMine ? 'left-1.5' : 'right-1.5'} opacity-0 group-hover/att:opacity-100 transition-opacity`}>
                      {menuLayer(menuKey, 'attach', attachmentMenuItems(att))}
                    </span>
                  </span>
                )
                if (fmime.startsWith('audio/')) return (
                  // 没有气泡当底时（只发语音）按浅色底配色，否则白字白底看不见
                  <VoiceMessage
                      key={fid}
                      fileId={fid}
                      name={fname}
                      isMine={bareShell ? false : darkBubble}
                      transcript={transcripts?.[fid] ?? att.transcript}
                      showTranscript={showTranscript}
                      menuSlot={menuLayer(menuKey, 'media', attachmentMenuItems(att))}
                    />
                )
                return (
                  // 每个文件胶囊也有自己的三点：这条消息发了三个文件时，收哪一个得点哪一个
                  <span key={fid} className="relative inline-flex items-center gap-0.5 group/att">
                    {/* 自己的消息：三点在胶囊左侧，和气泡角标同一边；对方在右侧 */}
                    {isMine && (
                      <span className="opacity-0 group-hover/att:opacity-100 transition-opacity">
                        {menuLayer(menuKey, 'attach', attachmentMenuItems(att))}
                      </span>
                    )}
                    {/* ui-standard-ignore: 气泡内文件胶囊（配色随气泡明暗切换），不是按钮形态 */}
                    <button onClick={() => setPreviewFile({ file_id: fid, name: fname, size: fsize, mime_type: fmime })}
                      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-control text-xs transition-colors ${onDarkBubble ? 'bg-white/10 hover:bg-white/20 text-white/90' : 'bg-canvas hover:bg-elevated text-textSecondary hover:text-textPrimary border border-border'}`}
                      title={`${fname} (${formatFileSize(fsize)})`}>
                      <FileIcon size={12} className={onDarkBubble ? 'text-white/80' : fileIconColor(fmime)} />
                      <span className="max-w-[100px] truncate">{fname}</span>
                      <span className="text-3xs opacity-60">{formatFileSize(fsize)}</span>
                      <Download size={11} className="opacity-60" />
                    </button>
                    {!isMine && (
                      <span className="opacity-0 group-hover/att:opacity-100 transition-opacity">
                        {menuLayer(menuKey, 'attach', attachmentMenuItems(att))}
                      </span>
                    )}
                  </span>
                )
              })}
            </div>
          )}
          {wordError && (
            <p className="mt-1 text-3xs text-rose-400 break-words" role="alert">{wordError}</p>
          )}
          {/* 只有元数据的附件：说清「无原文件」——它有名字、但没有原图可打开。
              不做成按钮，因为点开也没有东西；悬停给一句解释就够。 */}
          {missingAtts.length > 0 && (
            <div className={`${displayContent ? 'mt-2 pt-2 border-t' : ''} flex flex-wrap gap-1.5 ${onDarkBubble ? 'border-white/20' : 'border-border'}`}>
              {missingAtts.map((att, i) => (
                <span
                  key={'missing-' + i}
                  className={`inline-flex items-center gap-1 rounded-control border px-2.5 py-1 text-xs ${onDarkBubble ? 'border-white/20 bg-white/5 text-white/70' : 'border-border bg-canvas text-textMuted'}`}
                  title={t('chat:attachmentNoSourceHint')}
                >
                  <FileIcon size={12} className="shrink-0 opacity-70" />
                  <span className="max-w-[140px] truncate">{att.name || t('chat:fromImport')}</span>
                  <span className="text-3xs opacity-70">· {t('chat:attachmentNoSource')}</span>
                </span>
              ))}
            </div>
          )}

          {/* 消息层的菜单浮在气泡角上；附件各挂各的（语音在行尾、图和文件在卡片角） */}
          {bubbleMenu && (
            <div
              className={`absolute ${menuAnchor} transition-opacity md:opacity-0 group-hover:opacity-100 ${openMenuKey === messageMenuKey ? 'md:opacity-100' : ''}`}
            >
              {menuLayer(messageMenuKey, 'bubble', messageMenuItems)}
            </div>
          )}
        </div>
        </div>
      </div>
    </div>
    {previewFile && <FilePreviewModal fileId={previewFile.file_id} fileName={previewFile.name} fileSize={previewFile.size} mimeType={previewFile.mime_type} onClose={() => setPreviewFile(null)} />}
  </>)
})
export default MessageBubble
