import { useState, useEffect, useCallback, type ReactNode } from 'react'
import { useParams, useNavigate, useSearchParams } from 'react-router-dom'
import { api, authHeaders, errorMessage, errorText } from '../api/client'
import { useAuth } from '../context/AuthContext'
import { STATE_BADGE_COLORS, AI_TYPE_LABEL } from '../constants'
import Toggle from '../components/Toggle'
import { useT, useLang } from '../i18n/I18nContext'
import { fmtDate, fmtDateTime } from '../utils/time'
import { formatFileSize } from '../utils/format'
import { getStatusTextStyle, BG_CANVAS_LIGHT, BG_CANVAS_DARK } from '../utils/statusColor.tsx'
import { useIsDark } from '../hooks/useIsDark'
import { useElementWidth } from '../hooks/useElementWidth'
import {
  ArrowLeft, Trash2, Download, Upload, Key, Edit3,
  Image, HardDrive, Brain, Copy, Check, X, RefreshCw, Bot, Settings, User,
  ScrollText, Loader2, ChevronRight, ChevronDown, Bookmark, Tag, Database,
  MessageSquare, Users, UserRound,
} from 'lucide-react'
import AgentSettingsModal from '../components/AgentSettingsModal'
import AgentProfileDialog from '../components/AgentProfileDialog'
import AvatarEditor from '../components/AvatarEditor'
import AgentApiPanel from '../components/AgentApiPanel'
import AgentEndpointPanel from '../components/AgentEndpointPanel'
import { Button, ContentColumn, Dialog, EditableText, EmptyState, IconButton, Select, UnderlineTabs, confirmAsync } from '../components/ui'
import TintedCard from '../components/ui/TintedCard'
import AvatarImage from '../components/ui/AvatarImage'
import FilePreviewModal from '../components/FilePreviewModal'
import ChannelCard from '../components/channels/ChannelCard'
import EmojiPacksPanel from '../components/EmojiPacksPanel'

import LogBrowser from '../components/shared/LogBrowser'
import KnowledgePanel from '../components/KnowledgePanel'
import { notifyFail } from '../utils/toast'

/** 扩展名→MIME 类型映射（后端未返回 mime_type 时 fallback） */
const EXT_MIME_MAP: Record<string, string> = {
  png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', gif: 'image/gif',
  webp: 'image/webp', svg: 'image/svg+xml', bmp: 'image/bmp',
  pdf: 'application/pdf',
  docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  json: 'application/json', xml: 'application/xml', yaml: 'application/x-yaml', yml: 'application/x-yaml',
  js: 'application/javascript', ts: 'text/typescript', py: 'text/x-python',
  sh: 'application/x-shellscript', bash: 'application/x-shellscript',
  md: 'text/markdown', txt: 'text/plain', html: 'text/html', css: 'text/css',
  csv: 'text/csv', log: 'text/plain',
  mp4: 'video/mp4', webm: 'video/webm', mp3: 'audio/mpeg', wav: 'audio/wav',
  zip: 'application/zip', tar: 'application/x-tar', gz: 'application/gzip',
}

/** 获取文件 MIME 类型：优先后端返回值，缺失时从文件名推断 */
function getMimeType(file: { name: string; mime_type?: string }): string {
  if (file.mime_type) return file.mime_type
  const ext = file.name.split('.').pop()?.toLowerCase() || ''
  return EXT_MIME_MAP[ext] || ''
}

/** 角色卡切竖排的宽度：卡片实测宽 < 648 就竖排（手机上必须竖排，宽屏才左右两栏）。 */
const CARD_TWO_COLUMN_MIN = 648

/** 角色卡里的三个小指标格：浅色底 + 图标标签在上、数值在下，三格等宽 */
const STAT_TONES = {
  // 日间用深一档（-400 在浅底上偏淡、小字号更明显），夜间仍用亮色
  primary: 'bg-primary-500/[0.06] text-primary-500 dark:text-primary-400',
  mint: 'bg-mint-500/[0.06] text-mint-600 dark:text-mint-400',
  accent: 'bg-accent-500/[0.06] text-accent-600 dark:text-accent-400',
} as const

function CardStat({ icon, value, label, tone }: {
  icon: ReactNode; value: ReactNode; label: string; tone: keyof typeof STAT_TONES
}) {
  return (
    <div className={`rounded-xl px-3 py-2.5 ${STAT_TONES[tone]}`}>
      <div className="flex items-center gap-1.5 text-3xs">{icon}{label}</div>
      <div className="mt-1 text-base font-semibold tabular-nums text-textPrimary">{value}</div>
    </div>
  )
}

/** 操作区按钮统一形态：尺寸/描边/悬停强调只在这里定一份，六颗按钮不再各写一套 */
const ACTION_BTN = 'btn btn-sm btn-outline gap-1.5 hover:border-primary-500/30'
const ACTION_BTN_DANGER = 'btn btn-sm btn-outline-danger gap-1.5'

interface Agent {
  id: number
  owner_id: number
  name: string
  state: string
  original_system_prompt: string | null
  original_temperature: number
  original_top_p: number
  original_presence_penalty: number
  original_frequency_penalty: number
  current_system_prompt: string | null
  current_temperature: number
  current_top_p: number
  current_presence_penalty: number
  current_frequency_penalty: number
  chat_model: string | null
  work_model: string | null
  thinking_enabled: boolean
  hide_ai_identity: boolean
  ai_type: string
  config_profile: string
  delay_reply_enabled: boolean | null
  max_tool_rounds: number
  alarm_max_tool_rounds: number
  force_alarm_on_end: boolean
  retire_handover_self: boolean
  max_alarms: number
  allow_friend_requests: boolean
  auto_respond_friend_request: boolean
  api_credit_cost: number
  api_base_url: string | null
  has_api_key: boolean
  avatar_url: string | null
  bio: string | null
  status_text: string | null
  status_color: string | null
  api_token: string | null
  is_ai_editable: boolean
  reminder_grace: string
  discoverable: boolean
  memory_load_mode: string
  memory_recent_count: number
  memory_shared_scope: string
  created_at: string
}

interface StorageInfo {
  total_size: number
  file_count: number
  quota_bytes: number
  quota_mb: number
  usage_percent: number
  files: Array<{ id: number; name: string; size: number; path: string; mime_type?: string }>
}

interface FileReference {
  referrer_type: string
  referrer_id: number
  ref_type: string
  display: string
}

interface MemoryItem {
  id: number
  title: string
  content: string | null
  scope: string
  group_id: number | null
  created_at: string | null
}

interface WorkspaceFiles {
  todo: string
  plan: string
  journal: string
}

// ── 向量记忆卡片（可折叠内容 + scope 彩色标签） ──

function VectorMemoryCard({ mem, t: _t }: { mem: MemoryItem; t: any }) {
  const lang = useLang()
  const [showFull, setShowFull] = useState(false)
  const scopeColor: Record<string, string> = {
    private: 'bg-primary-500/10 text-primary-400 border-primary-500/20',
    group: 'bg-mint-500/10 text-mint-400 border-mint-500/20',
    cross_user: 'bg-sky-500/10 text-sky-400 border-sky-500/20',
  }
  const scopeLabel: Record<string, string> = {
    private: '私有', group: '群组', cross_user: '跨用户',
  }
  return (
    <div className="p-3 rounded-control bg-canvas border border-border">
      <button onClick={() => setShowFull(!showFull)} className="w-full text-left">
        <div className="flex items-center justify-between mb-0.5">
          <span className="text-sm font-medium text-textPrimary">{mem.title}</span>
          <span className={`text-3xs px-1.5 py-0.5 rounded border ${scopeColor[mem.scope] || scopeColor.private}`}>
            {scopeLabel[mem.scope] || mem.scope}
          </span>
        </div>
      </button>
      {showFull && mem.content && (
        <p className="text-xs text-textSecondary mt-2 pt-2 border-t border-border/50 leading-relaxed whitespace-pre-wrap">
          {mem.content}
        </p>
      )}
      <p className="text-3xs text-textMuted mt-1">
        {mem.created_at ? fmtDateTime(mem.created_at, lang) : ''}
      </p>
    </div>
  )
}

// ── 结构化记忆视图 ──

interface StructuredCategory {
  category: string
  record_count: number
  sub_count: number
  subs: StructuredSub[]
}

interface StructuredSub {
  sub_key: string
  field_count: number
  last_update: string | null
  fields: Record<string, string>
}

function StructuredMemoryView({ agentId }: { agentId: number }) {
  const lang = useLang()
  const [data, setData] = useState<StructuredCategory[] | null>(null)
  const [loading, setLoading] = useState(true)
  const [expandedCat, setExpandedCat] = useState<string | null>(null)
  const [expandedSub, setExpandedSub] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    api.get<{ categories: StructuredCategory[] }>(`/agents/${agentId}/structured-records`)
      .then(res => { if (!cancelled) setData(res.categories) })
      .catch(() => {})
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [agentId])

  if (loading) return <div className="flex justify-center py-8"><Loader2 size={18} className="animate-spin text-textMuted" /></div>

  if (!data || data.length === 0) return (
    <EmptyState icon={Database} title="暂无结构化记忆" description="AI 还没有记录任何结构化信息，随着对话进行会自动生成" />
  )

  // 为不同类别分配不同图标
  const CAT_ICONS: Record<string, React.ElementType> = {
    user_profile: User, user: User,
    preferences: Bookmark, preference: Bookmark,
    knowledge: Brain, facts: Brain,
    tags: Tag, labels: Tag,
  }

  return (
    <div className="space-y-1.5 max-h-[500px] overflow-y-auto">
      {data.map((cat) => {
        const isCatOpen = expandedCat === cat.category
        const CatIcon = CAT_ICONS[cat.category] || Bookmark
        return (
          <div key={cat.category} className="rounded-control border border-border overflow-hidden">
            {/* ui-standard-ignore: 折叠标题行（整行可点：图标+分类+条数），不是按钮形态 */}
            <button
              onClick={() => setExpandedCat(isCatOpen ? null : cat.category)}
              className="w-full flex items-center gap-2.5 px-3.5 py-2.5 hover:bg-elevated transition-colors text-left"
            >
              <CatIcon size={15} className="text-primary-400 shrink-0" />
              <span className="text-sm font-medium text-textPrimary">{cat.category}</span>
              <span className="text-2xs text-textMuted bg-canvas px-1.5 py-0.5 rounded ml-auto">{cat.record_count} 条</span>
              {isCatOpen ? <ChevronDown size={14} className="text-textMuted shrink-0" /> : <ChevronRight size={14} className="text-textMuted shrink-0" />}
            </button>
            {isCatOpen && (
              <div className="border-t border-border bg-canvas/40">
                {cat.subs.map((sub) => {
                  const isSubOpen = expandedSub === `${cat.category}/${sub.sub_key}`
                  return (
                    <div key={sub.sub_key}>
                      {/* ui-standard-ignore: 折叠标题行（整行可点），不是按钮形态 */}
                      <button
                        onClick={() => setExpandedSub(isSubOpen ? null : `${cat.category}/${sub.sub_key}`)}
                        className="w-full flex items-center gap-2 px-7 py-1.5 hover:bg-elevated transition-colors text-left"
                      >
                        {isSubOpen ? <ChevronDown size={11} className="text-textMuted shrink-0" /> : <ChevronRight size={11} className="text-textMuted shrink-0" />}
                        <span className="text-xs text-textPrimary font-medium">{sub.sub_key}</span>
                        <span className="text-3xs text-textMuted ml-auto">{sub.field_count} 项</span>
                        {sub.last_update && (
                          <span className="text-3xs text-textMuted/60">{fmtDate(sub.last_update, lang)}</span>
                        )}
                      </button>
                      {isSubOpen && (
                        <div className="border-t border-border/40 ml-9 py-1.5 px-3 space-y-1">
                          {Object.entries(sub.fields).map(([field, value]) => (
                            <div key={field} className="flex gap-2 text-xs py-0.5">
                              <span className="text-primary-400 font-medium shrink-0 min-w-[70px] text-2xs">{field}</span>
                              <span className="text-textSecondary/90 break-words leading-relaxed">{value.length > 120 ? value.slice(0, 120) + '…' : value}</span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

// 「api」= 这个 AI 用哪家 LLM + 哪家语音（凭据不属于"这 AI 是谁"，单开一页；
// 原来的「语音」页签已并进这里，旧 ?tab=voice 会就地切过来）
// 「endpoint」= 外驻：这只 AI 的本体驻到用户自己的运行时上（与「通道」方向相反：
// 通道把外面的消息接进来，外驻把这只 AI 送出去）
const TABS = ['info', 'channels', 'emoji', 'api', 'endpoint', 'memories', 'knowledge', 'storage', 'workspace', 'logs', 'collaborators'] as const
type Tab = (typeof TABS)[number]

export default function AgentDetailPage() {
  const t = useT()
  const lang = useLang()
  const isDark = useIsDark()
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const { user, refreshUser } = useAuth()
  const agentId = parseInt(id || '0')

  const [agent, setAgent] = useState<Agent | null>(null)
  const [loading, setLoading] = useState(true)
  // 角色卡那一行小指标（消息/群/好友）：详情接口不带计数，单独取一次轻量数据
  const [overview, setOverview] = useState<{ message_count: number; group_count: number; friend_count: number } | null>(null)
  // 布局只看卡片自己的实测宽度：宽屏放得下就是左右两栏（头像在左），窄屏/手机竖排。
  // 不用 window.innerWidth（容器被侧栏挤窄时会把可用空间算大），
  // 触屏只在"还没量到宽度"时兜底（手机浏览器可能报 ~980px 的视口，宽度会骗人）。
  const isTouch = typeof window !== 'undefined' && !!window.matchMedia?.('(pointer: coarse)').matches
  const [cardRef, cardWidth] = useElementWidth()
  // 角色卡的品牌色与其浓度不在这里：已收进 .card-tinted 的 --card-tint / -a / -mid
  // （见 index.css 的「层级契约」注释），组件只决定「横排还是竖排」。
  const stacked = cardWidth > 0 ? cardWidth < CARD_TWO_COLUMN_MIN : isTouch
  // 页签写在 URL 上（?tab=channels）：刷新、收藏、后退都回到原来那一步，
  // 也才看得出这个链接指向的是通道还是对话日志
  const [searchParams, setSearchParams] = useSearchParams()
  const tabParam = searchParams.get('tab')
  // 「语音」页签已并进 API：老收藏/老分享的 ?tab=voice 就地切到 API，
  // 不掉到"基本信息"（那样用户会以为配置丢了），也不用改 URL 再多压一条历史
  useEffect(() => {
    if (tabParam !== 'voice') return
    const next = new URLSearchParams(searchParams)
    next.set('tab', 'api')
    setSearchParams(next, { replace: true })
  }, [tabParam, searchParams, setSearchParams])
  const activeTab = (TABS as readonly string[]).includes(tabParam ?? '') ? (tabParam as Tab) : 'info'
  // 访问令牌页的「添加外驻」会跳到 ?tab=endpoint&create=1；外驻面板消费这个参数后
  // 立即从地址里删掉，刷新页面不会再次弹出创建弹窗。
  const autoCreateEndpoint = activeTab === 'endpoint' && searchParams.get('create') === '1'
  const clearAutoCreateEndpoint = useCallback(() => {
    if (searchParams.get('create') !== '1') return
    const next = new URLSearchParams(searchParams)
    next.delete('create')
    setSearchParams(next, { replace: true })
  }, [searchParams, setSearchParams])
  const setActiveTab = (tab: Tab) => {
    const next = new URLSearchParams(searchParams)
    if (tab === 'info') next.delete('tab')
    else next.set('tab', tab)
    // 换页签等于换一屏，日志那段状态的选择不该跟着漂过去
    next.delete('log')
    // 创建外驻是跳到外驻页签时的一次性动作，换页签后不应残留
    next.delete('create')
    setSearchParams(next, { replace: true })
  }
  // 页签文案：一张表代替七层三元表达式；每项都写成字面量 key（不要用变量拼），
  // i18n 静态检查只认源码里的字面量调用，加页签只动一行
  const tabLabels: Record<string, string> = {
    info: t('agentDetail:tabInfo'),
    channels: t('agentDetail:tabChannels'),
    emoji: t('agentDetail:tabEmoji'),
    api: t('agentDetail:tabApi'),
    endpoint: t('agentEndpoint:tab'),
    memories: t('agentDetail:tabMemories'),
    knowledge: t('agentDetail:tabKnowledge'),
    storage: t('agentDetail:tabStorage'),
    workspace: t('agentDetail:tabWorkspace'),
    logs: t('agentDetail:tabLogs'),
    collaborators: t('agentDetail:tabCollaborators'),
  }
  const [showFullSettings, setShowFullSettings] = useState(false)
  const [modelOptions, setModelOptions] = useState<{ value: string; label: string; provider_name?: string; provider_key?: string }[]>([])
  const [providersList, setProvidersList] = useState<{ name: string; provider: string; base_url: string; thinking_supported: boolean; is_default: boolean; models: { value: string; label: string }[] }[]>([])
  const [defaultModels, setDefaultModels] = useState({ chat_model: '', work_model: '' })
  const [thinkingSupported, setThinkingSupported] = useState(true)
  // 文件删除确认
  const [deleteFileTarget, setDeleteFileTarget] = useState<{ id: number; name: string } | null>(null)
  const [deleteFileRefs, setDeleteFileRefs] = useState<{ reference_count: number; references: FileReference[] } | null>(null)
  const [deleteFileLoading, setDeleteFileLoading] = useState(false)
  const [deletingFile, setDeletingFile] = useState(false)

  // Delete
  const [showDelete, setShowDelete] = useState(false)
  const [deleteConfirmName, setDeleteConfirmName] = useState('')
  const [deleting, setDeleting] = useState(false)

  // Prompt edit

  // Token
  const [token, setToken] = useState<string | null>(null)
  const [tokenMasked, setTokenMasked] = useState<string | null>(null)
  const [generatingToken, setGeneratingToken] = useState(false)

  // Export / Import
  const [copied, setCopied] = useState(false)
  const [importing, setImporting] = useState(false)

  // Avatar
  // 点头像进来的「编辑资料」弹窗（与「我的」同构，换头像只是其中一步）
  const [profileOpen, setProfileOpen] = useState(false)
  // 页面下方那颗「更换头像」：同样是先看大图，再进选图器
  const [avatarEditorOpen, setAvatarEditorOpen] = useState(false)
  const [previewFile, setPreviewFile] = useState<{ id: number; name: string; size: number; mime: string } | null>(null)

  // Storage
  const [storage, setStorage] = useState<StorageInfo | null>(null)

  // Logs：列表/状态/详情都由 LogBrowser 自己管，页面只提供导出入口
  const [, setLogExporting] = useState(false)

  // Memories
  const [memories, setMemories] = useState<MemoryItem[]>([])
  const [memPage, setMemPage] = useState(1)
  const [memTotal, setMemTotal] = useState(0)
  const [memSubTab, setMemSubTab] = useState<'structured' | 'vector'>('structured')

  // Workspace
  const [workspace, setWorkspace] = useState<WorkspaceFiles>({ todo: '', plan: '', journal: '' })
  const [wsActive, setWsActive] = useState<'todo' | 'plan' | 'journal'>('todo')

  // Collaborators
  interface Collaborator {
    id: number; agent_id: number; user_id: number; username?: string; avatar_url?: string | null
    can_edit: boolean; can_delete: boolean; can_manage_collaborators: boolean
    created_at: string | null
  }
  const [collaborators, setCollaborators] = useState<Collaborator[]>([])
  const [isOwner, setIsOwner] = useState(false)
  /** 通道配置（机器人凭据）是否允许合作者查看与编辑：默认关，只有主人能改 */
  const [collabChannelAccess, setCollabChannelAccess] = useState(false)
  const [collabEmojiAccess, setCollabEmojiAccess] = useState(false)
  const [collabSearch, setCollabSearch] = useState('')
  const [collabSearchResults, setCollabSearchResults] = useState<Array<{id:number;username:string;avatar_url:string|null}>>([])
  const [addingCollab, setAddingCollab] = useState(false)
  const [newCollabPerms, setNewCollabPerms] = useState({ can_edit: true, can_delete: false, can_manage_collaborators: false })

  const loadWorkspace = useCallback(async () => {
    try {
      const data = await api.get<WorkspaceFiles>(`/agents/${agentId}/workspace`)
      setWorkspace(data)
    } catch { /* ignore */ }
  }, [agentId])

  const loadCollaborators = useCallback(async () => {
    try {
      const data = await api.get<{ collaborators: Collaborator[]; is_owner: boolean }>(`/agents/${agentId}/collaborators`)
      setCollaborators(data.collaborators || [])
      setIsOwner(data.is_owner)
      // 通道配置（机器人凭据）是否对合作者开放：主人可在下面单独打开
      const access = await api.get<{ allow_collaborators: boolean }>(`/agents/${agentId}/channel-access`)
      setCollabChannelAccess(!!access.allow_collaborators)
      // 表情包开关（这个 AI 能用哪些包）是另一件事，单独一个授权
      const emoji = await api.get<{ allow_collaborators: boolean }>(`/agents/${agentId}/emoji-access`)
      setCollabEmojiAccess(!!emoji.allow_collaborators)
    } catch { /* ignore */ }
  }, [agentId])

  const toggleChannelAccess = async (value: boolean) => {
    setCollabChannelAccess(value)
    try {
      await api.put(`/agents/${agentId}/channel-access`, { allow_collaborators: value })
    } catch {
      setCollabChannelAccess(!value)   // 保存失败就退回原值，不让界面说谎
    }
  }

  const toggleEmojiAccess = async (value: boolean) => {
    setCollabEmojiAccess(value)
    try {
      await api.put(`/agents/${agentId}/emoji-access`, { allow_collaborators: value })
    } catch {
      setCollabEmojiAccess(!value)
    }
  }

  const searchUsers = useCallback(async (q: string) => {
    if (q.length < 1) { setCollabSearchResults([]); return }
    try {
      const data = await api.get<{ users: Array<{id:number;username:string;avatar_url:string|null}> }>(`/user/search?q=${encodeURIComponent(q)}`)
      setCollabSearchResults(data.users || [])
    } catch { setCollabSearchResults([]) }
  }, [])

  const handleAddCollaborator = async (userId: number) => {
    setAddingCollab(true)
    try {
      await api.post(`/agents/${agentId}/collaborators`, { user_id: userId, ...newCollabPerms })
      setCollabSearch(''); setCollabSearchResults([])
      setNewCollabPerms({ can_edit: true, can_delete: false, can_manage_collaborators: false })
      await loadCollaborators()
    } catch (e: any) { notifyFail(errorMessage(e) || '添加失败') }
    finally { setAddingCollab(false) }
  }

  const handleRemoveCollaborator = async (userId: number) => {
    const ok = await confirmAsync({ message: '确认移除该合作者？', danger: true })
    if (!ok) return
    try {
      await api.delete(`/agents/${agentId}/collaborators/${userId}`)
      await loadCollaborators()
    } catch (e: any) { notifyFail(errorMessage(e) || '移除失败') }
  }

  const handleUpdateCollaborator = async (userId: number, perms: Partial<typeof newCollabPerms>) => {
    try {
      await api.put(`/agents/${agentId}/collaborators/${userId}`, perms)
      await loadCollaborators()
    } catch (e: any) { notifyFail(errorMessage(e) || '更新失败') }
  }

  const loadAgent = useCallback(async () => {
    try {
      const data = await api.get(`/agents/${agentId}`)
      setAgent(data)
    } catch {
      navigate('/agents')
    } finally {
      setLoading(false)
    }
  }, [agentId, navigate])

  const loadToken = useCallback(async () => {
    try {
      const data = await api.get(`/agents/${agentId}/token`)
      setTokenMasked(data.api_token)
    } catch { /* ignore */ }
  }, [agentId])

  const loadOverview = useCallback(async () => {
    try {
      const data = await api.get(`/agents/${agentId}/overview`)
      setOverview(data)
    } catch { /* 角色卡少一行数字不影响主信息 */ }
  }, [agentId])

  const loadStorage = useCallback(async () => {
    try {
      const data = await api.get(`/agents/${agentId}/storage`)
      setStorage(data)
    } catch { /* ignore */ }
  }, [agentId])

  const exportLog = async (logId: number, format: 'json' | 'md') => {
    setLogExporting(true)
    try {
      await api.download(`/conversation-log/agents/${agentId}/logs/${logId}/export?format=${format}`,
                         `log-${logId}.${format === 'md' ? 'md' : 'json'}`)
    } catch { /* ignore */ }
    finally { setLogExporting(false) }
  }

  const loadMemories = useCallback(async (page: number) => {
    try {
      const data = await api.get(`/agents/${agentId}/memories?page=${page}&page_size=20`)
      setMemories(data.items)
      setMemTotal(data.total)
      setMemPage(data.page)
    } catch { /* ignore */ }
  }, [agentId])

  useEffect(() => {
    loadAgent()
    loadToken()
    loadOverview()
    // 加载模型选项（供完整设置弹窗使用）
    api.get<{ models: { value: string; label: string }[]; defaults: { chat_model: string; work_model: string }; thinking_supported: boolean }>('/agents/models')
      .then(data => {
        setModelOptions(data.models || [])
        setProvidersList((data as any).providers || [])
        setDefaultModels(data.defaults || { chat_model: '', work_model: '' })
        setThinkingSupported(data.thinking_supported !== false)
      })
      .catch(() => {})
  }, [loadAgent, loadToken, loadOverview])

  useEffect(() => {
    if (activeTab === 'storage') loadStorage()
    if (activeTab === 'memories') loadMemories(1)
    if (activeTab === 'workspace') loadWorkspace()
    if (activeTab === 'collaborators') loadCollaborators()
  }, [activeTab, loadStorage, loadMemories, loadWorkspace, loadCollaborators])

  // Delete handler
  const handleDelete = async () => {
    if (deleteConfirmName !== agent?.name) return
    setDeleting(true)
    try {
      await api.delete(`/agents/${agentId}`)
      refreshUser()
      navigate('/agents')
    } catch (err: any) {
      notifyFail(errorMessage(err) || t('error:saveFailed'))
    } finally {
      setDeleting(false)
    }
  }

  // 文件操作
  const handleOpenDeleteConfirm = async (file: { id: number; name: string }) => {
    setDeleteFileTarget(file)
    setDeleteFileRefs(null)
    setDeleteFileLoading(true)
    try {
      const data = await api.get<{ reference_count: number; references: FileReference[] }>(`/fs/${file.id}/references-detail`)
      setDeleteFileRefs(data)
    } catch {
      setDeleteFileRefs({ reference_count: 0, references: [] })
    } finally {
      setDeleteFileLoading(false)
    }
  }

  const handleDeleteFile = async () => {
    if (!deleteFileTarget) return
    setDeletingFile(true)
    try {
      await api.delete(`/fs/delete/${deleteFileTarget.id}`)
      setDeleteFileTarget(null)
      setDeleteFileRefs(null)
      loadStorage()
    } catch (err: any) {
      notifyFail(errorMessage(err) || t('error:saveFailed'))
    } finally {
      setDeletingFile(false)
    }
  }

  /** 系统提示词：交给 EditableText 的保存按钮，返回是否成功（失败时保持展开，别把改了一半的内容收掉） */
  const savePrompt = async (text: string) => {
    try {
      const data = await api.put(`/agents/${agentId}/config`, { system_prompt: text })
      setAgent(data)
      return true
    } catch (err: any) {
      notifyFail(errorMessage(err) || t('error:saveFailed'))
      return false
    }
  }

  // delay_reply_enabled toggle (auto-save)
  const handleToggleDelayReply = async (value: boolean | null) => {
    try {
      const data = await api.put(`/agents/${agentId}/config`, { delay_reply_enabled: value })
      setAgent(data)
    } catch (err: any) {
      notifyFail(errorMessage(err) || t('error:saveFailed'))
    }
  }

  const handleUpdateAgentField = async (field: string, value: any): Promise<boolean> => {
    try {
      const data = await api.put(`/agents/${agentId}/config`, { [field]: value })
      setAgent(data)
      return true
    } catch (err: any) {
      notifyFail(errorMessage(err) || t('error:saveFailed'))
      return false
    }
  }

  // Token generation
  const handleGenerateToken = async () => {
    setGeneratingToken(true)
    try {
      const data = await api.post(`/agents/${agentId}/token`, {})
      setToken(data.api_token)
      setTokenMasked(null) // refresh
      await loadToken()
    } catch (err: any) {
      notifyFail(errorMessage(err) || t('error:operationFailed'))
    } finally {
      setGeneratingToken(false)
    }
  }

  // Export
  const handleExport = async () => {
    try {
      await api.download(`/agents/${agentId}/export`, `soul_${agent?.name || 'agent'}.json`)
    } catch (err: any) {
      notifyFail(t('error:exportFailed'))
    }
  }

  // Copy JSON
  const handleCopyExport = async () => {
    try {
      const res = await fetch(`/api/agents/${agentId}/export`, {
        headers: authHeaders(),
      })
      if (!res.ok) {
        let detail: unknown
        try { detail = (await res.json())?.detail } catch { /* 非 JSON 就用状态码 */ }
        throw new Error(errorText(detail, `HTTP ${res.status}`))
      }
      const text = await res.text()
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch (e) {
      notifyFail(errorMessage(e))
    }
  }

  // Import
  const handleImport = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    setImporting(true)
    try {
      const formData = new FormData()
      formData.append('file', file)
      const res = await fetch(`/api/agents/import?import_memories=true`, {
        method: 'POST',
        headers: authHeaders(),
        body: formData,
      })
      if (!res.ok) {
        const err = await res.json()
        throw new Error(err.detail || t('error:operationFailed'))
      }
      const data = await res.json()
      navigate(`/agents/${data.id}`)
    } catch (err: any) {
      notifyFail(errorMessage(err) || t('error:operationFailed'))
    } finally {
      setImporting(false)
    }
  }

  // 头像上传：成功返回新地址（预览组件据此换大图）
  const handleAgentAvatarPickerUpload = async (blob: Blob) => {
    const ext = blob.type === 'image/gif' ? 'gif' : blob.type === 'image/png' ? 'png' : 'jpg'
    const res = await api.upload(`/agents/${agentId}/avatar`, new File([blob], `avatar.${ext}`, { type: blob.type || 'image/jpeg' }))
    await loadAgent()
    return res.avatar_url as string
  }

  if (loading) {
    return (
      <div className="h-full flex items-center justify-center bg-canvas">
        <div className="animate-spin w-6 h-6 border-2 border-primary-500 border-t-transparent rounded-full" />
      </div>
    )
  }

  if (!agent) return null

  // 本页自己滚动（不铺在 Layout 的 main 里），底部余量按悬浮胶囊的高度留
  return (
    <div className="h-full overflow-y-auto p-4 pb-nav md:p-6 bg-canvas">
      {/* 表单页 content 够用；日志是长文加两列，给 wider 档（组件内部的 xl 断点也才够得着） */}
      <ContentColumn width={activeTab === 'logs' ? 'wider' : 'content'}>
        {/* 返回：身份信息全在角色卡里（头像/名字/状态/简介），这里只留一个安静的后退键 */}
        <button
          onClick={() => navigate('/agents')}
          className="flex items-center gap-1.5 mb-4 text-sm text-textMuted hover:text-textPrimary transition-colors"
        >
          <ArrowLeft size={18} />
          {t('agentDetail:backToList')}
        </button>

        {/* Tabs */}
        <UnderlineTabs
          className="mb-4"
          items={TABS.map((tab) => ({
            key: tab,
            label: tabLabels[tab],
          }))}
          value={activeTab}
          onChange={setActiveTab}
        />

        {/* Tab Content */}
        {activeTab === 'info' && (
          <div className="space-y-4">
            {/* 角色卡：左身份区（浅底 + 右边界）+ 右信息区（三格指标 + 简介），
                底部系统提示词。两栏只在"宽且非触屏"时出现，其余竖排 */}
            {/* 顶线 + 卡面渐变走平台标准类 .card-tinted（浓档）：与原来手写的那两个 div
                同一套合成顺序，改造前后逐像素一致（compare 验过） */}
            <TintedCard tone="primary" deep rootRef={cardRef}>
              <div className={stacked ? 'flex flex-col' : 'flex items-stretch'}>
                {/* 身份区：点头像打开「编辑资料」（与「我的 → 编辑资料」同构） */}
                <div className={`relative flex shrink-0 flex-col items-center justify-center overflow-hidden card-tint-surface ${
                  stacked
                    ? 'w-full border-b border-primary-500/20 px-5 pt-6 pb-5 dark:border-primary-400/25'
                    : 'w-[172px] border-r border-primary-500/20 px-4 py-6 dark:border-primary-400/25'
                }`}
                >

                  <button
                    type="button"
                    onClick={() => setProfileOpen(true)}
                    title={t('agentDetail:editProfileTitle')}
                    aria-label={t('agentDetail:editProfileTitle')}
                    className="relative z-10 shrink-0 rounded-3xl bg-primary-500/10 grid place-items-center overflow-hidden ring-2 ring-primary-500/20 transition-transform hover:scale-[1.02]"
                    style={{
                      width: stacked ? 'clamp(112px, 34vw, 176px)' : 'clamp(96px, 12vw, 128px)',
                      height: stacked ? 'clamp(112px, 34vw, 176px)' : 'clamp(96px, 12vw, 128px)',
                    }}
                  >
                    <AvatarImage
                      src={agent.avatar_url}
                      alt={agent.name}
                      className="w-full h-full object-cover"
                      fallback={<Bot className="text-primary-400" style={{ width: '42%', height: '42%' }} />}
                    />
                  </button>

                  {/* 排版：头像 → 状态徽章 → 名称 → 个性状态，四行居中（名称不再和徽章挤一行）
                      徽章上提 8px 压在头像底边上，只露下半个、上沿被切平（上直下圆的挂牌）。
                      AI 类型（通用 / 半通用）**不放这一格**：它是内部档位，挂在头像下面最容易
                      跟着截图漏给外人；挪到下方「模型配置」的参数清单，与配置档位、AI 身份同类。
                      裁切交给这层 overflow-hidden：它的顶边就是头像底边，所以「设了头像」和
                      「没设头像（底色只有 10% 主色、是透光的）」切在同一位置——先前靠头像 img
                      不透明来遮，没头像时就整块透出来，是两副样子。 */}
                  <div className="relative shrink-0 overflow-hidden">
                    <div className="-mt-2 flex justify-center">
                      <span className={`text-xs px-2.5 pt-1.5 pb-0.5 rounded-b-xl border ${STATE_BADGE_COLORS[agent.state] || ''}`}>
                        {agent.state}
                      </span>
                    </div>
                  </div>

                  <div className="relative mt-1 flex w-full min-w-0 items-center justify-center px-1">
                    {/* 名字断行优先选空格：keep-all 让中文不再逐字乱断（"Deepseek 大/肥鱼"），
                        anywhere 只兜底"单个词比这一栏还宽"的情况，不会把英文单词从中间劈开 */}
                    <span className="break-keep text-center text-lg font-semibold text-textPrimary [overflow-wrap:anywhere]">{agent.name}</span>
                  </div>

                  {agent.status_text && (
                    // 没自选颜色时给品牌色：状态文字是「这个 AI 此刻在干嘛」，
                    // 继承正文色会淡到看不出它是一条状态（背景色参数也要跟主题走，不能写死深色）
                    <span
                      className={'relative mt-1.5 text-xs font-medium' + (agent.status_color ? '' : ' text-primary-400')}
                      style={agent.status_color
                        ? getStatusTextStyle(agent.status_color, isDark ? BG_CANVAS_DARK : BG_CANVAS_LIGHT)
                        : undefined}
                    >
                      {agent.status_text}
                    </span>
                  )}
                </div>

                {/* 信息区：三个指标格 + 简介 */}
                <div className={`relative min-w-0 flex-1 ${stacked ? 'px-5 pb-5 pt-4' : 'p-5'}`}>
                  {/* 右区底色从最右端向左淡出：最右边不铺 surface，露出底下渐变的收尾 */}
                  {/* 右区："实"的一侧同样用品牌淡紫 —— 与头像块、提示词区共用 .card-tinted 的 --card-tint */}
                  <div
                    aria-hidden
                    className={`pointer-events-none absolute inset-0 ${stacked ? 'card-tint-body-stacked' : 'card-tint-body-row'}`}
                  />
                  <div className="relative">
                  <div className="grid grid-cols-3 gap-2">
                    <CardStat
                      tone="primary"
                      icon={<MessageSquare size={12} />}
                      value={overview?.message_count ?? '—'}
                      label={t('agentDetail:statMessages')}
                    />
                    <CardStat
                      tone="mint"
                      icon={<Users size={12} />}
                      value={overview?.group_count ?? '—'}
                      label={t('agentDetail:statGroups')}
                    />
                    <CardStat
                      tone="accent"
                      icon={<UserRound size={12} />}
                      value={overview?.friend_count ?? '—'}
                      label={t('agentDetail:statFriends')}
                    />
                  </div>

                  <div className="mt-4">
                    <div className="text-3xs font-medium uppercase tracking-wider text-textMuted">
                      {t('agentDetail:bioLabel')}
                    </div>
                    {agent.bio ? (
                      <p className="mt-1.5 text-sm text-textSecondary leading-relaxed line-clamp-4">{agent.bio}</p>
                    ) : (
                      <p className="mt-1.5 text-sm text-textMuted">{t('agentDetail:bioPlaceholder')}</p>
                    )}
                  </div>

                  <div className="mt-3 text-3xs text-textMuted">
                    {t('agentDetail:createdOn')} {fmtDate(agent.created_at, lang)}
                  </div>
                  </div>
                </div>
              </div>

              {/* 系统提示词：收成内嵌的浅底块，标题与「简介」用同一套小标签，
                  与上方靠底色差分开，不再用一条硬线横切整卡。
                  左侧与头像块同宽（172px）保持满色，过了这一段再向右淡到全透 ——
                  与身份区「顶透明、底满色」的竖直渐变在交界处接上。 */}
              <div
                className={`relative px-5 py-4 text-left ${stacked ? 'card-tint-foot-stacked' : 'card-tint-foot-row'}`}
              >
                <div className="mb-1.5 text-3xs font-medium uppercase tracking-wider text-textMuted">
                  {t('agentDetail:systemPrompt')}
                </div>
                <EditableText
                  multiline
                  rows={8}
                  clampLines={3}
                  value={agent.current_system_prompt || ''}
                  emptyText={t('agentDetail:notSet')}
                  onSave={savePrompt}
                />
              </div>
            </TintedCard>

            {/* 完整设置入口 */}
            <Button
              variant="tinted"
              size="md"
              className="w-full"
              icon={<Settings size={16} />}
              onClick={() => setShowFullSettings(true)}
            >
              {t('agentDetail:fullSettings')}
              <span className="text-textMuted text-xs font-normal">— {t('agentDetail:fullSettingsDesc')}</span>
            </Button>

            {/* Config Info */}
 <div className="card p-4">
              <h3 className="font-medium text-textPrimary text-sm mb-3">{t('agentDetail:modelConfig')}</h3>
              <div className="grid grid-cols-2 gap-3 text-sm">
                <div>
                  <span className="text-textMuted">{t('agentDetail:chatModel')}</span>
                  <span className="text-textPrimary">{agent.chat_model || t('common:default')}</span>
                </div>
                <div>
                  <span className="text-textMuted">{t('agentDetail:workModel')}</span>
                  <span className="text-textPrimary">{agent.work_model || t('common:default')}</span>
                </div>
                <div>
                  <span className="text-textMuted">{t('agentDetail:temperature')}</span>
                  <span className="text-textPrimary">{agent.current_temperature}</span>
                </div>
                <div>
                  <span className="text-textMuted">{t('agentDetail:topP')}</span>
                  <span className="text-textPrimary">{agent.current_top_p}</span>
                </div>
                <div>
                  <span className="text-textMuted">{t('agentDetail:thinking')}</span>
                  <span className="text-textPrimary">{agent.thinking_enabled ? t('agentDetail:enabled') : t('agentDetail:disabled')}</span>
                </div>
                <div>
                  <span className="text-textMuted">{t('agentDetail:aiIdentity')}</span>
                  <span className="text-textPrimary">{agent.hide_ai_identity ? t('agentDetail:hidden') : t('agentDetail:normal')}</span>
                </div>
                <div>
                  <span className="text-textMuted">{t('agentDetail:configProfile')}</span>
                  <span className="text-textPrimary">
                    {agent.config_profile === 'chat' ? t('agentDetail:profileChat') :
                     agent.config_profile === 'immersive' ? t('agentDetail:profileImmersive') :
                     t('agentDetail:profileDigitalLife')}
                  </span>
                </div>
                {/* AI 类型从身份卡的挂牌挪到这里：与「配置档位」「AI 身份」同属内部参数，
                    共振档也照常列出——参数清单缺一行比多一行更奇怪 */}
                <div>
                  <span className="text-textMuted">{t('agentDetail:aiType')}</span>
                  <span className="text-textPrimary">
                    {AI_TYPE_LABEL[agent.ai_type] ? t(AI_TYPE_LABEL[agent.ai_type].key) : agent.ai_type}
                  </span>
                </div>
                <div>
                  <span className="text-textMuted">{t('agentDetail:delayReply')}</span>
                  <Select
                    fieldSize="sm"
                    className="field-inline"
                    value={agent.delay_reply_enabled === null ? 'inherit' : agent.delay_reply_enabled ? 'on' : 'off'}
                    onChange={(e) => {
                      const v = e.target.value
                      handleToggleDelayReply(v === 'inherit' ? null : v === 'on')
                    }}
                    options={[
                      { value: 'inherit', label: t('agentDetail:inheritGlobal') },
                      { value: 'on', label: t('agentDetail:enabled') },
                      { value: 'off', label: t('agentDetail:disabled') },
                    ]}
                  />
                </div>
              </div>
              {/* 工具调用 & 闹钟 */}
              <div className="mt-4 pt-4 border-t border-border/60">
                <h4 className="text-xs font-medium text-textSecondary mb-3">{t('agentDetail:toolCallsAndAlarms')}</h4>
                <div className="grid grid-cols-2 gap-3 text-sm">
                  <div>
                    <span className="text-textMuted">{t('agentDetail:maxToolRounds')}</span>
                    <span className="inline-flex items-center gap-1 ml-1">
                      <button
                        onClick={() => handleUpdateAgentField('max_tool_rounds', Math.max(1, (agent.max_tool_rounds || 3) - 1))}
                        className="w-5 h-5 rounded bg-canvas border border-border text-textMuted hover:text-textPrimary text-xs"
                      >−</button>
                      <span className="text-textPrimary font-mono w-5 text-center">{agent.max_tool_rounds || 3}</span>
                      <button
                        onClick={() => handleUpdateAgentField('max_tool_rounds', Math.min(20, (agent.max_tool_rounds || 3) + 1))}
                        className="w-5 h-5 rounded bg-canvas border border-border text-textMuted hover:text-textPrimary text-xs"
                      >+</button>
                    </span>
                  </div>
                  <div>
                    <span className="text-textMuted">{t('agentDetail:alarmMaxRounds')}</span>
                    <span className="inline-flex items-center gap-1 ml-1">
                      <button
                        onClick={() => handleUpdateAgentField('alarm_max_tool_rounds', Math.max(1, (agent.alarm_max_tool_rounds || 10) - 1))}
                        className="w-5 h-5 rounded bg-canvas border border-border text-textMuted hover:text-textPrimary text-xs"
                      >−</button>
                      <span className="text-textPrimary font-mono w-5 text-center">{agent.alarm_max_tool_rounds || 10}</span>
                      <button
                        onClick={() => handleUpdateAgentField('alarm_max_tool_rounds', Math.min(50, (agent.alarm_max_tool_rounds || 10) + 1))}
                        className="w-5 h-5 rounded bg-canvas border border-border text-textMuted hover:text-textPrimary text-xs"
                      >+</button>
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-textMuted">{t('agentDetail:forceAlarm')}</span>
                    <Toggle checked={agent.force_alarm_on_end} onChange={(v) => handleUpdateAgentField('force_alarm_on_end', v)} />
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-textMuted">{t('agentDetail:retireHandover')}</span>
                    <Toggle checked={agent.retire_handover_self} onChange={(v) => handleUpdateAgentField('retire_handover_self', v)} />
                  </div>
                  <div>
                    <span className="text-textMuted">{t('agentDetail:maxAlarms')}</span>
                    <span className="inline-flex items-center gap-1 ml-1">
                      <button
                        onClick={() => handleUpdateAgentField('max_alarms', Math.max(1, (agent.max_alarms || 10) - 1))}
                        className="w-5 h-5 rounded bg-canvas border border-border text-textMuted hover:text-textPrimary text-xs"
                      >−</button>
                      <span className="text-textPrimary font-mono w-5 text-center">{agent.max_alarms || 10}</span>
                      <button
                        onClick={() => handleUpdateAgentField('max_alarms', Math.min(50, (agent.max_alarms || 10) + 1))}
                        className="w-5 h-5 rounded bg-canvas border border-border text-textMuted hover:text-textPrimary text-xs"
                      >+</button>
                    </span>
                  </div>
                </div>
              </div>
              {/* 文件记忆 */}
              <div className="mt-4 pt-4 border-t border-border/60">
                <h4 className="text-xs font-medium text-textSecondary mb-3">{t('agentDetail:fileMemory')}</h4>
                <div className="grid grid-cols-2 gap-3 text-sm">
                  <div>
                    <span className="text-textMuted">{t('agentDetail:memoryLoadMode')}</span>
                    <select
                      value={agent.memory_load_mode || 'index_only'}
                      onChange={(e) => handleUpdateAgentField('memory_load_mode', e.target.value)}
                      className="field field-sm ml-1 field-inline"
                    >
                      <option value="index_only">{t('agentDetail:memoryModeIndexOnly')}</option>
                      <option value="index_plus_recent">{t('agentDetail:memoryModeIndexRecent')}</option>
                      <option value="index_plus_semantic">{t('agentDetail:memoryModeIndexSemantic')}</option>
                    </select>
                  </div>
                  <div>
                    <span className="text-textMuted">{t('agentDetail:memoryRecentCount')}</span>
                    <span className="inline-flex items-center gap-1 ml-1">
                      <button
                        onClick={() => handleUpdateAgentField('memory_recent_count', Math.max(0, (agent.memory_recent_count || 0) - 1))}
                        className="w-5 h-5 rounded bg-canvas border border-border text-textMuted hover:text-textPrimary text-xs"
                      >−</button>
                      <span className="text-textPrimary font-mono w-5 text-center">{agent.memory_recent_count || 0}</span>
                      <button
                        onClick={() => handleUpdateAgentField('memory_recent_count', Math.min(50, (agent.memory_recent_count || 0) + 1))}
                        className="w-5 h-5 rounded bg-canvas border border-border text-textMuted hover:text-textPrimary text-xs"
                      >+</button>
                    </span>
                  </div>
                  <div className="col-span-2">
                    <span className="text-textMuted">{t('agentDetail:memorySharedScope')}</span>
                    <select
                      value={agent.memory_shared_scope || 'private_only'}
                      onChange={(e) => handleUpdateAgentField('memory_shared_scope', e.target.value)}
                      className="field field-sm ml-1 field-inline"
                    >
                      <option value="private_only">{t('agentDetail:sharedScopePrivate')}</option>
                      <option value="private_plus_shared_by_user">{t('agentDetail:sharedScopeByUser')}</option>
                      <option value="private_plus_shared_all">{t('agentDetail:sharedScopeAll')}</option>
                    </select>
                  </div>
                </div>
              </div>
              {/* 好友与社交 */}
              <div className="mt-4 pt-4 border-t border-border/60">
                <h4 className="text-xs font-medium text-textSecondary mb-3">{t('agentDetail:friendsAndSocial')}</h4>
                <div className="grid grid-cols-2 gap-3 text-sm">
                  <div className="flex items-center gap-2">
                    <span className="text-textMuted">{t('agentDetail:allowFriendRequests')}</span>
                    <Toggle checked={agent.allow_friend_requests} onChange={(v) => handleUpdateAgentField('allow_friend_requests', v)} />
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-textMuted">{t('agentDetail:autoRespondRequests')}</span>
                    <Toggle checked={agent.auto_respond_friend_request} onChange={(v) => handleUpdateAgentField('auto_respond_friend_request', v)} disabled={!agent.allow_friend_requests} />
                  </div>
                </div>
              </div>
            </div>

            {/* API Config */}
 <div className="card p-4">
              <div className="flex items-center gap-2 mb-3">
                <Key size={16} className="text-primary-400" />
                <h3 className="font-medium text-textPrimary text-sm">{t('agentDetail:apiConfig')}</h3>
              </div>
              <div className="text-sm space-y-1">
                <p>
                  <span className="text-textMuted">{t('agentDetail:apiBaseUrl')}</span>
                  <span className="text-textPrimary">{agent.api_base_url || t('agentDetail:inheritGlobal')}</span>
                </p>
                <p>
                  <span className="text-textMuted">{t('agentDetail:apiKey')}</span>
                  <span className="text-textPrimary">{agent.has_api_key ? t('agentDetail:apiKeySet') : t('agentDetail:inheritGlobal')}</span>
                </p>
                <p>
                  <span className="text-textMuted">{t('agentDetail:apiCreditCost')}</span>
                  <span className="text-textPrimary">{agent.api_credit_cost}</span>
                </p>
              </div>
            </div>

            {/* Actions */}
 <div className="card p-4">
              <h3 className="font-medium text-textPrimary text-sm mb-3">{t('agentDetail:actions')}</h3>
              <div className="flex flex-wrap gap-2">
                {/* Export */}
                <button onClick={handleExport} className={ACTION_BTN}>
                  <Download size={14} /> {t('agentDetail:exportSoul')}
                </button>
                <button onClick={handleCopyExport} className={ACTION_BTN}>
                  {copied ? <Check size={14} className="text-mint-400" /> : <Copy size={14} />}
                  {copied ? t('agentDetail:copied') : t('agentDetail:copySoul')}
                </button>

                {/* Import */}
                <label className={ACTION_BTN}>
                  <Upload size={14} />
                  {importing ? t('common:saving') : t('agentDetail:importSoul')}
                  <input type="file" accept=".json" onChange={handleImport} className="hidden" />
                </label>

                {/* Avatar */}
                <button
                  onClick={() => setAvatarEditorOpen(true)}
                  className={ACTION_BTN}
                >
                  <Image size={14} />
                  {t('agentDetail:changeAvatar')}
                </button>

                {/* Token */}
                <button onClick={handleGenerateToken} disabled={generatingToken} className={ACTION_BTN}>
                  <RefreshCw size={14} className={generatingToken ? 'animate-spin' : ''} />
                  {tokenMasked ? `Token: ${tokenMasked}` : t('agentDetail:generateToken')}
                </button>
                {token && (
                  <div className="w-full flex items-center gap-2 mt-2 p-2 rounded-control bg-accent-400/5 border border-accent-400/20">
                    <code className="text-xs text-accent-400 flex-1 break-all">{token}</code>
                    <button
                      onClick={() => { navigator.clipboard.writeText(token); setToken(null) }}
                      className="text-xs text-accent-400 hover:text-accent-500 dark:hover:text-accent-300"
                    >
                      {t('agentDetail:copyOnce')}
                    </button>
                  </div>
                )}

                {/* Delete */}
                <button onClick={() => setShowDelete(true)} className={ACTION_BTN_DANGER}>
                  <Trash2 size={14} /> {t('agentDetail:deleteAgent')}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* 通道：这个 AI 对外的接线（QQ 等）。这里直接铺开，不用再开弹窗 */}
        {activeTab === 'channels' && (
          <ChannelCard agentId={agent.id} />
        )}

        {/* 表情包：平台资源勾给这只 AI 用 + 创建者自己上传的包 */}
        {activeTab === 'emoji' && (
          <EmojiPacksPanel agentId={agent.id} />
        )}

        {/* API：这个 AI 用哪家 LLM、哪家语音（凭据不塞进「AI 本体设置」里） */}
        {activeTab === 'api' && (
          <AgentApiPanel agentId={agent.id} />
        )}

        {/* 外驻：不是加一个聊天通道，而是把这台 AI 的本体接到用户自己的运行时 */}
        {activeTab === 'endpoint' && (
          <AgentEndpointPanel
            agentId={agent.id}
            autoCreate={autoCreateEndpoint}
            onAutoCreateHandled={clearAutoCreateEndpoint}
          />
        )}

        {activeTab === 'knowledge' && (
          <div className="space-y-4">
            <KnowledgePanel agentId={agentId} />
          </div>
        )}

        {activeTab === 'storage' && (
 <div className="card p-4">
            <div className="flex items-center gap-2 mb-4">
              <HardDrive size={16} className="text-primary-400" />
              <h3 className="font-medium text-textPrimary text-sm">{t('agentDetail:storageTitle')}</h3>
            </div>
            {storage ? (
              <>
                {/* 进度条 */}
                <div className="mb-4">
                  <div className="flex justify-between text-xs mb-1.5">
                    <span className="text-textSecondary">
                      {t('agentDetail:storageUsed')} {formatFileSize(storage.total_size)} / {storage.quota_mb}MB
                    </span>
                    <span className={`font-medium ${
                      storage.usage_percent > 90 ? 'text-rose-400' :
                      storage.usage_percent > 70 ? 'text-accent-400' :
                      'text-mint-400'
                    }`}>
                      {storage.usage_percent}%
                    </span>
                  </div>
                  <div className="w-full h-3 rounded-full bg-canvas border border-border overflow-hidden">
                    <div
                      className={`h-full rounded-full transition-all duration-500 ${
                        storage.usage_percent > 90 ? 'bg-rose-400' :
                        storage.usage_percent > 70 ? 'bg-accent-400' :
                        'bg-mint-400'
                      }`}
                      style={{ width: `${Math.min(storage.usage_percent, 100)}%` }}
                    />
                  </div>
                  {storage.usage_percent > 90 && (
                    <p className="text-xs text-rose-400 mt-1">{t('agentDetail:storageAlmostFull')}</p>
                  )}
                </div>

                {/* 统计卡片 */}
                <div className="flex gap-3 mb-4 text-sm">
                  <div className="flex-1 px-3 py-2 rounded-control bg-canvas border border-border text-center">
                    <div className="text-textMuted text-xs">{t('agentDetail:fileCountLabel')}</div>
                    <div className="text-textPrimary font-semibold">{storage.file_count}</div>
                  </div>
                  <div className="flex-1 px-3 py-2 rounded-control bg-canvas border border-border text-center">
                    <div className="text-textMuted text-xs">{t('agentDetail:totalSize')}</div>
                    <div className="text-textPrimary font-semibold">{formatFileSize(storage.total_size)}</div>
                  </div>
                  <div className="flex-1 px-3 py-2 rounded-control bg-canvas border border-border text-center">
                    <div className="text-textMuted text-xs">{t('agentDetail:quotaLabel')}</div>
                    <div className="text-textPrimary font-semibold">{storage.quota_mb}MB</div>
                  </div>
                </div>

                {storage.files.length > 0 ? (
                  <div className="space-y-1 max-h-72 overflow-y-auto">
                    {storage.files.map((f) => (
                      <div key={f.id} className="flex items-center justify-between text-xs py-2 px-2 rounded hover:bg-canvas group">
                        <button
                          onClick={() => setPreviewFile({ id: f.id, name: f.name, size: f.size, mime: getMimeType(f) })}
                          className="text-textSecondary hover:text-primary-400 truncate flex-1 mr-2 transition-colors text-left"
                          title={t('agentDetail:clickToPreview')}
                        >
                          {f.name}
                        </button>
                        <span className="text-textMuted shrink-0 mr-2">{formatFileSize(f.size)}</span>
                        <IconButton
                          icon={<Trash2 size={14} />}
                          label={t('common:delete')}
                          size="sm"
                          tone="danger"
                          className="opacity-0 group-hover:opacity-100"
                          onClick={() => handleOpenDeleteConfirm(f)}
                        />
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-sm text-textMuted">{t('agentDetail:noFiles')}</p>
                )}
              </>
            ) : (
              <p className="text-sm text-textMuted">{t('agentDetail:storageLoading')}</p>
            )}
          </div>
        )}

        {activeTab === 'logs' && (
 <div className="card p-4">
            <div className="flex items-center gap-2 mb-3">
              <ScrollText size={16} className="text-primary-400" />
              <h3 className="font-medium text-textPrimary text-sm">{t('agentDetail:logTitle')}</h3>
            </div>
            <LogBrowser agentId={agentId} exportLog={exportLog} />
          </div>
        )}

        {activeTab === 'collaborators' && (
          <div className="space-y-4">
            {/* 非 owner 的合作者提示 */}
            {!isOwner && agent && user && agent.owner_id !== user.id && (
              <div className="bg-primary-500/10 border border-primary-500/20 rounded-card p-3 text-sm text-primary-500">
                {t('agentDetail:collaboratorNote')}
              </div>
            )}

            {/* Owner: 添加合作者 */}
            {isOwner && (
 <div className="card p-4">
                <h3 className="font-medium text-textPrimary text-sm mb-3">{t('agentDetail:addCollaborator')}</h3>
                <div className="flex gap-2 mb-3">
                  <input
                    type="text"
                    value={collabSearch}
                    onChange={e => { setCollabSearch(e.target.value); searchUsers(e.target.value) }}
                    placeholder={t('agentDetail:searchUserPlaceholder')}
                    className="field flex-1 min-w-0"
                  />
                </div>
                {/* 通道配置权限：默认关。打开后合作者能看到并修改机器人凭据（AppID/Secret 等） */}
                {isOwner && (
                  <label className="flex items-start gap-2 mb-3 text-xs text-textSecondary cursor-pointer">
                    <input
                      type="checkbox"
                      checked={collabChannelAccess}
                      onChange={e => toggleChannelAccess(e.target.checked)}
                      className="rounded mt-0.5"
                    />
                    <span>
                      {t('agentDetail:channelAccessTitle')}
                      <span className="block text-3xs text-textMuted mt-0.5">{t('agentDetail:channelAccessHint')}</span>
                    </span>
                  </label>
                )}
                {/* 表情包开关权限：与通道分开授权——包是资产，开关是它拿什么发图 */}
                {isOwner && (
                  <label className="flex items-start gap-2 mb-3 text-xs text-textSecondary cursor-pointer">
                    <input
                      type="checkbox"
                      checked={collabEmojiAccess}
                      onChange={e => toggleEmojiAccess(e.target.checked)}
                      className="rounded mt-0.5"
                    />
                    <span>
                      {t('agentDetail:emojiAccessTitle')}
                      <span className="block text-3xs text-textMuted mt-0.5">{t('agentDetail:emojiAccessHint')}</span>
                    </span>
                  </label>
                )}
                {/* 权限勾选 */}
                <div className="flex flex-wrap gap-3 mb-3">
                  <label className="flex items-center gap-1.5 text-xs text-textSecondary">
                    <input type="checkbox" checked={newCollabPerms.can_edit}
                      onChange={e => setNewCollabPerms(p => ({ ...p, can_edit: e.target.checked }))}
                      className="rounded" />
                    {t('agentDetail:permEdit')}
                  </label>
                  <label className="flex items-center gap-1.5 text-xs text-textSecondary">
                    <input type="checkbox" checked={newCollabPerms.can_delete}
                      onChange={e => setNewCollabPerms(p => ({ ...p, can_delete: e.target.checked }))}
                      className="rounded" />
                    {t('agentDetail:permDelete')}
                  </label>
                  <label className="flex items-center gap-1.5 text-xs text-textSecondary">
                    <input type="checkbox" checked={newCollabPerms.can_manage_collaborators}
                      onChange={e => setNewCollabPerms(p => ({ ...p, can_manage_collaborators: e.target.checked }))}
                      className="rounded" />
                    {t('agentDetail:permManageCollaborators')}
                  </label>
                </div>
                {/* 搜索结果 */}
                {collabSearchResults.length > 0 && (
                  <div className="space-y-1 max-h-48 overflow-y-auto">
                    {collabSearchResults.map(u => (
                      <div key={u.id} className="flex items-center justify-between px-3 py-2 rounded-control bg-canvas border border-border/60">
                        <div className="flex items-center gap-2">
                          <AvatarImage
                            src={u.avatar_url}
                            alt=""
                            className="w-6 h-6 rounded-full object-cover"
                            fallback={<div className="w-6 h-6 rounded-full bg-elevated flex items-center justify-center text-xs text-textMuted">?</div>}
                          />
                          <span className="text-sm text-textPrimary">{u.username}</span>
                        </div>
                        <Button
                          variant="success"
                          size="xs"
                          onClick={() => handleAddCollaborator(u.id)}
                          disabled={addingCollab}
                        >
                          {addingCollab ? '...' : t('agentDetail:addCollaboratorBtn')}
                        </Button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* 合作者列表 */}
            {collaborators.length > 0 && (
 <div className="card p-4">
                <h3 className="font-medium text-textPrimary text-sm mb-3">{t('agentDetail:collaboratorList')} ({collaborators.length})</h3>
                <div className="space-y-2">
                  {collaborators.map(c => (
                    <div key={c.id} className="flex items-center justify-between px-3 py-2 rounded-control bg-canvas border border-border/60">
                      <div className="flex items-center gap-2">
                        <AvatarImage
                          src={c.avatar_url}
                          alt=""
                          className="w-7 h-7 rounded-full object-cover"
                          fallback={(
                            <div className="w-7 h-7 rounded-full bg-primary-500/10 flex items-center justify-center text-xs text-primary-400 font-medium">
                              {(c.username || '?')[0].toUpperCase()}
                            </div>
                          )}
                        />
                        <div>
                          <span className="text-sm text-textPrimary">{c.username || `ID:${c.user_id}`}</span>
                          <div className="flex gap-1 mt-0.5">
                            {c.can_edit && <span className="text-3xs px-1.5 py-0.5 rounded bg-mint-400/10 text-mint-400 border border-mint-400/20">{t('agentDetail:permEdit')}</span>}
                            {c.can_delete && <span className="text-3xs px-1.5 py-0.5 rounded bg-rose-400/10 text-rose-400 border border-rose-400/20">{t('agentDetail:permDelete')}</span>}
                            {c.can_manage_collaborators && <span className="text-3xs px-1.5 py-0.5 rounded bg-accent-400/10 text-accent-400 border border-accent-400/20">{t('agentDetail:permManageCollaborators')}</span>}
                          </div>
                        </div>
                      </div>
                      {isOwner && (
                        <div className="flex items-center gap-2">
                          <div className="flex items-center gap-1">
                            <span className="text-3xs text-textMuted">{t('agentDetail:permEdit')}</span>
                            <Toggle checked={c.can_edit} onChange={v => handleUpdateCollaborator(c.user_id, { can_edit: v })} />
                          </div>
                          <div className="flex items-center gap-1">
                            <span className="text-3xs text-textMuted">{t('agentDetail:permDelete')}</span>
                            <Toggle checked={c.can_delete} onChange={v => handleUpdateCollaborator(c.user_id, { can_delete: v })} />
                          </div>
                          <div className="flex items-center gap-1">
                            <span className="text-3xs text-textMuted">{t('agentDetail:permManageCollaborators')}</span>
                            <Toggle checked={c.can_manage_collaborators} onChange={v => handleUpdateCollaborator(c.user_id, { can_manage_collaborators: v })} />
                          </div>
                          <IconButton
                            icon={<X size={14} />}
                            label={t('agentDetail:removeCollaborator')}
                            size="sm"
                            tone="danger"
                            className="ml-1"
                            onClick={() => handleRemoveCollaborator(c.user_id)}
                          />
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* 空状态 */}
            {collaborators.length === 0 && isOwner && (
              <div className="text-center py-8 text-textMuted text-sm">
                {t('agentDetail:noCollaborators')}
              </div>
            )}
          </div>
        )}

        {activeTab === 'memories' && (
 <div className="card p-4">
            <div className="flex items-center gap-2 mb-3">
              <Brain size={16} className="text-primary-400" />
              <h3 className="font-medium text-textPrimary text-sm">{t('agentDetail:memoryTitlePrefix')}{memTotal}{t('agentDetail:memoryTitleSuffix')}</h3>
              <UnderlineTabs
                size="sm"
                className="ml-auto"
                items={[
                  { key: 'structured' as const, label: t('agentDetail:structuredMemories') },
                  { key: 'vector' as const, label: t('agentDetail:vectorMemories') },
                ]}
                value={memSubTab}
                onChange={(st) => { setMemSubTab(st); if (st === 'vector') loadMemories(1) }}
              />
            </div>

            {memSubTab === 'structured' ? (
              <StructuredMemoryView agentId={agentId} />
            ) : (
              <>
                {memories.length > 0 ? (
                  <div className="space-y-1.5 max-h-96 overflow-y-auto">
                    {memories.map((m) => (
                      <VectorMemoryCard key={m.id} mem={m} t={t} />
                    ))}
                  </div>
                ) : (
                  <p className="text-sm text-textMuted">{t('agentDetail:noMemories')}</p>
                )}
                {memTotal > 20 && (
                  <div className="flex justify-center gap-2 mt-4">
                    <Button
                      variant="outline"
                      size="xs"
                      onClick={() => loadMemories(memPage - 1)}
                      disabled={memPage <= 1}
                    >
                      {t('agentDetail:prevPage')}
                    </Button>
                    <span className="text-xs text-textMuted py-1">{memPage} / {Math.ceil(memTotal / 20)}</span>
                    <Button
                      variant="outline"
                      size="xs"
                      onClick={() => loadMemories(memPage + 1)}
                      disabled={memPage >= Math.ceil(memTotal / 20)}
                    >
                      {t('agentDetail:nextPage')}
                    </Button>
                  </div>
                )}
              </>
            )}
          </div>
        )}

        {activeTab === 'workspace' && (
 <div className="card p-4">
            <div className="flex items-center gap-2 mb-3">
              <Edit3 size={16} className="text-primary-400" />
              <h3 className="font-medium text-textPrimary text-sm">{t('agentDetail:workspaceTitle')}</h3>
              <span className="text-xs text-textMuted ml-auto">{t('agentDetail:workspaceHint')}</span>
            </div>
            {/* Sub-tabs */}
            <UnderlineTabs
              size="sm"
              className="mb-3"
              items={[
                { key: 'todo', label: t('agentDetail:workspaceTodoLabel') },
                { key: 'plan', label: t('agentDetail:workspacePlanLabel') },
                { key: 'journal', label: t('agentDetail:workspaceJournalLabel') },
              ]}
              value={wsActive}
              onChange={setWsActive}
            />
            {/* Content */}
            <pre className="text-xs text-textSecondary whitespace-pre-wrap max-h-80 overflow-y-auto p-3 rounded-control bg-canvas border border-border leading-relaxed font-mono min-h-[120px]">
              {workspace[wsActive] || `（${wsActive === 'todo' ? t('agentDetail:workspaceTodoLabel') : wsActive === 'plan' ? t('agentDetail:workspacePlanLabel') : t('agentDetail:workspaceJournalLabel')} ${t('agentDetail:workspaceEmptySuffix')}`}
            </pre>
          </div>
        )}
      </ContentColumn>

      {/* Delete Confirm Modal */}
      {showDelete && (
        <div className="fixed inset-0 z-modal flex items-center justify-center bg-black/50">
          <div className="bg-surface rounded-dialog border border-border p-6 w-full max-w-sm mx-4 pb-[calc(env(safe-area-inset-bottom)+1rem)] md:pb-6">
            <h3 className="text-lg font-bold text-textPrimary mb-2">{t('agentDetail:deleteConfirmTitle')}</h3>
            <p className="text-sm text-textSecondary mb-4">
              {t('agentDetail:deleteConfirmText')}<span className="text-mint-400 font-medium">{agent.api_credit_cost}</span> {t('agentDetail:deleteConfirmText2')}
              <span className="text-rose-400 font-medium">"{agent.name}"</span> {t('agentDetail:deleteConfirm')}
            </p>
            <input
              type="text"
              value={deleteConfirmName}
              onChange={(e) => setDeleteConfirmName(e.target.value)}
              className="field w-full mb-4"
              placeholder={agent.name}
            />
            <div className="flex gap-3">
              <Button
                variant="outline"
                size="md"
                className="flex-1"
                onClick={() => { setShowDelete(false); setDeleteConfirmName('') }}
              >
                {t('common:cancel')}
              </Button>
              <Button
                variant="danger"
                size="md"
                className="flex-1"
                onClick={handleDelete}
                disabled={deleteConfirmName !== agent.name || deleting}
              >
                {deleting ? t('agentDetail:deleting') : t('agentDetail:confirmDelete')}
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* 资料编辑弹窗：与「我的 → 编辑资料」同一套结构 */}
      {profileOpen && (
        <AgentProfileDialog
          agent={agent}
          onClose={() => setProfileOpen(false)}
          onSaved={(updated) => { setAgent(updated); setProfileOpen(false) }}
          onAvatarChanged={(url) => setAgent((prev) => (prev ? { ...prev, avatar_url: url } : prev))}
        />
      )}

      {/* 头像预览 / 更换（页面下方那颗「更换头像」同样先看大图） */}
      {avatarEditorOpen && (
        <AvatarEditor
          url={agent.avatar_url}
          onUpload={handleAgentAvatarPickerUpload}
          onClose={() => setAvatarEditorOpen(false)}
          title={t('agentDetail:changeAvatar')}
        />
      )}

      {/* 文件预览弹窗 */}
      {previewFile && (
        <FilePreviewModal
          fileId={previewFile.id}
          fileName={previewFile.name}
          fileSize={previewFile.size}
          mimeType={previewFile.mime}
          onClose={() => setPreviewFile(null)}
        />
      )}

      {/* 文件删除确认弹窗 */}
      {deleteFileTarget && (
        <Dialog onClose={() =>  { setDeleteFileTarget(null); setDeleteFileRefs(null) } } layer="toast" className="flex items-center justify-center p-4">
          <div className="bg-elevated border border-border rounded-dialog p-6 w-full max-w-md elev-2xl" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center gap-2 mb-4">
              <div className="w-8 h-8 rounded-full bg-rose-500/10 flex items-center justify-center">
                <Trash2 size={16} className="text-rose-400" />
              </div>
              <h3 className="font-semibold text-textPrimary text-base">{t('agentDetail:deleteFileTitle')}</h3>
            </div>

            <p className="text-sm text-textSecondary mb-3">
              {t('agentDetail:deleteFileConfirm')} <span className="font-medium text-textPrimary">「{deleteFileTarget.name}」</span>？
            </p>

            {/* 引用信息 */}
            <div className="bg-canvas rounded-control p-3 mb-4 text-xs">
              {deleteFileLoading ? (
                <div className="flex items-center gap-2 text-textMuted py-2">
                  <Loader2 size={14} className="animate-spin" />
                  {t('agentDetail:checkingReferences')}
                </div>
              ) : deleteFileRefs && deleteFileRefs.reference_count > 0 ? (
                <>
                  <p className="text-accent-400 font-medium mb-2">
                    {t('agentDetail:fileReferencedBy').replace('{count}', String(deleteFileRefs.reference_count))}
                  </p>
                  <div className="space-y-1 max-h-32 overflow-y-auto">
                    {deleteFileRefs.references.map((ref, i) => (
                      <div key={i} className="text-textMuted pl-2 border-l-2 border-accent-500/30">
                        {ref.display}
                      </div>
                    ))}
                  </div>
                  <p className="text-textMuted mt-2 text-3xs">{t('agentDetail:deleteFileConsequence')}</p>
                </>
              ) : (
                <p className="text-textMuted">{t('agentDetail:fileNoReferences')}</p>
              )}
            </div>

            <div className="flex gap-3">
              <Button
                variant="outline"
                size="md"
                className="flex-1"
                onClick={() => { setDeleteFileTarget(null); setDeleteFileRefs(null) }}
              >
                {t('common:cancel')}
              </Button>
              <Button
                variant="danger"
                size="md"
                className="flex-1"
                onClick={handleDeleteFile}
                disabled={deletingFile}
              >
                {deletingFile ? <Loader2 size={16} className="animate-spin mx-auto" /> : t('common:delete')}
              </Button>
            </div>
          </div>
        </Dialog>
      )}

      {/* 完整设置弹窗 */}
      {agent && (
        <AgentSettingsModal
          agent={agent}
          modelOptions={modelOptions}
          providers={providersList}
          defaults={defaultModels}
          thinkingSupported={thinkingSupported}
          isOpen={showFullSettings}
          onClose={() => setShowFullSettings(false)}
          onSaved={() => loadAgent()}
        />
      )}
    </div>
  )
}
