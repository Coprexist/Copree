import { useRef, useState, useEffect } from 'react'
import { emit } from '../utils/events'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { useT, useLang } from '../i18n/I18nContext'
import { api } from '../api/client'
import { Button, Dialog, DialogFooter, EditableText, IconButton, PageHeader, PageShell, SaveButton, SecretInput, confirmAsync } from '../components/ui'
import AvatarImage from '../components/ui/AvatarImage'
import { scrollFadeClass, useScrollEdges } from '../hooks/useScrollEdges'
import ExternalLinkSafe from '../components/ExternalLinkSafe'
import { AI_TYPE_LABEL } from '../constants'
import { fmtTokenNum, cacheHitRatePct, formatFileSize } from '../utils/format'
import { parseServerDate } from '../utils/time'
import { NOTICE_TEXT_CLASS, useNotice } from '../hooks/useNotice'
import { getStatusTextStyle, BG_SURFACE_LIGHT, BG_SURFACE_DARK } from '../utils/statusColor'
import StatusColorPicker from '../components/shared/StatusColorPicker'
import VerificationCodeInput from '../components/VerificationCodeInput'
import { useTheme } from '../context/ThemeContext'
import {
  User, Settings, LogOut, Shield,
  Gift, BarChart3, Bot, ChevronRight, Edit3,
  Loader2, X, ArrowRight, Activity,
  FileText, HardDrive, Users, MessageSquare, Github, QrCode
} from 'lucide-react'
import AvatarEditor from '../components/AvatarEditor'
import { avatarGradient } from '../utils/avatar'
import { notifyFail } from '../utils/toast'

interface AgentBrief {
  id: number
  name: string
  state: string
  chat_model: string | null
  avatar_url: string | null
  ai_type: string
}

/** 一个 AI 在通道侧挂着的号（"我的"页只读这份，配置仍然在 AI 页面里做） */
interface ChannelAccount {
  agent_id: number
  agent_name: string
  agent_avatar: string | null
  plugin_id: string
  instance: string
  label: string
  uin: string
  nick: string
  avatar: string
  logged_in: boolean
  online: boolean
}

interface UsageOverview {
  agent_id: number
  agent_name: string
  model: string | null
  total_tokens: number
  prompt_tokens: number
  completion_tokens: number
  reasoning_tokens: number
  cached_tokens: number
  total_calls: number
}

function StatCard({ icon, value, label, onClick, bg }: {
  icon: React.ReactNode; value: string | number; label: string; onClick: () => void; bg: string;
}) {
  return (
    // ui-standard-ignore: 统计卡片（整卡可点，图标+数值+标签），不是按钮形态
    <button onClick={onClick} className={`rounded-card p-3.5 text-center hover:brightness-95 transition-all cursor-pointer w-full ${bg}`}>
      <div className="mx-auto mb-1 flex justify-center">{icon}</div>
      <div className="text-lg font-bold text-textPrimary tabular-nums">{value}</div>
      <div className="text-3xs text-textMuted mt-0.5">{label}</div>
    </button>
  )
}

export default function MePage() {
  const { user, logout, refreshUser } = useAuth()
  const t = useT()
  const lang = useLang()
  const { theme } = useTheme()
  const navigate = useNavigate()

  const [agents, setAgents] = useState<AgentBrief[]>([])
  const [usage, setUsage] = useState<UsageOverview[]>([])
  const [usageLoading, setUsageLoading] = useState(true)
  const [redeemCode, setRedeemCode] = useState('')
  const { notice: redeemNotice, ok: redeemOk, fail: redeemFail, clear: clearRedeemNotice } = useNotice()
  const [redeeming, setRedeeming] = useState(false)

  // 存储概览
  const [storage, setStorage] = useState<{ total_used: number; total_files: number; quota_mb: number; usage_percent: number } | null>(null)
  const [storageLoading, setStorageLoading] = useState(true)
  const [stats, setStats] = useState<{ ai_count: number; friend_count: number; group_count: number; storage_used: number } | null>(null)

  // 我的账号（哪个 AI 挂着哪个 QQ）
  const [accounts, setAccounts] = useState<ChannelAccount[]>([])
  const [accountBusy, setAccountBusy] = useState(false)
  const [accountError, setAccountError] = useState('')
  const [qrAccount, setQrAccount] = useState<ChannelAccount | null>(null)
  const [qrPng, setQrPng] = useState('')

  // 编辑资料弹窗
  const [showEditProfile, setShowEditProfile] = useState(false)
  // 编辑资料弹窗的内容区滚动渐隐（与「AI 本体设置」同一套）
  const editBodyRef = useRef<HTMLDivElement>(null)
  const editBodyEdges = useScrollEdges(editBodyRef)
  const [editUsername, setEditUsername] = useState('')
  const [editPassword, setEditPassword] = useState('')
  const [editBio, setEditBio] = useState('')
  const [editStatusText, setEditStatusText] = useState('')
  const [editStatusColor, setEditStatusColor] = useState('')
  const [editAvatarUrl, setEditAvatarUrl] = useState('')
  const [editSaving, setEditSaving] = useState(false)
  const [avatarEditorOpen, setAvatarEditorOpen] = useState(false)

  // 文件列表 + 转发


  // v0.2.0 邮箱绑定
  const [showBindEmail, setShowBindEmail] = useState(false)
  const [bindEmail, setBindEmail] = useState('')
  const [bindCode, setBindCode] = useState('')
  const [bindCodeSent, setBindCodeSent] = useState(false)
  const [bindSendCooldown, setBindSendCooldown] = useState(0)
  const [bindError, setBindError] = useState('')
  const [bindLoading, setBindLoading] = useState(false)
  const { rebindEmail, removeEmail } = useAuth()

  // GitHub 绑定（商城同步以用户身份推送）
  const [ghBind, setGhBind] = useState<{ bound: boolean; username: string | null }>({ bound: false, username: null })
  const [showBindGithub, setShowBindGithub] = useState(false)
  const [ghToken, setGhToken] = useState('')
  const [ghBinding, setGhBinding] = useState(false)
  const [ghError, setGhError] = useState('')

  const doBindGithub = async () => {
    if (!ghToken.trim()) return
    setGhBinding(true); setGhError('')
    try {
      const r = await api.post<{ bound: boolean; username: string }>('/market/github/bind', { token: ghToken.trim() })
      setGhBind(r); setShowBindGithub(false); setGhToken('')
      emit('market:github-bind-changed')  // 通知商城页同步
    } catch (e: any) {
      setGhError(e?.message || String(e))
    } finally {
      setGhBinding(false)
    }
  }

  const doUnbindGithub = async () => {
    const ok = await confirmAsync({ message: '解绑 GitHub 账户？（商城同步将回退为管理员 token）', danger: true })
    if (!ok) return
    try {
      await api.delete('/market/github/bind')
      setGhBind({ bound: false, username: null })
      emit('market:github-bind-changed')  // 通知商城页同步
    } catch { /* ignore */ }
  }

  const loadAccounts = () => api.get<{ accounts: ChannelAccount[] }>('/me/channel-accounts')
    .then(r => setAccounts(Array.isArray(r?.accounts) ? r.accounts : []))
    .catch(() => {})          // 没配过通道就是空列表，不是错误

  /** 重新登录：先让协议端用本地登录态把号拉回来，拉不回来再摆一张码出来 */
  const relogin = async (a: ChannelAccount) => {
    setAccountBusy(true); setAccountError('')
    try {
      const r = await api.post<any>(`/me/agents/${a.agent_id}/channels/${a.plugin_id}/relogin`, {})
      if (r?.logged_in) {
        setQrAccount(null); setQrPng('')
        await loadAccounts()
        return
      }
      setQrAccount(a); setQrPng(r?.qr_png || '')
    } catch (e: any) {
      setAccountError(e?.message || String(e))
    } finally {
      setAccountBusy(false)
    }
  }

  // 支持 /me?bind=github 从商城页跳转过来直接打开绑定弹窗
  useEffect(() => {
    if (new URLSearchParams(window.location.search).get('bind') === 'github') {
      setShowBindGithub(true)
      // 清理 URL 参数，避免刷新后重复弹
      window.history.replaceState({}, '', '/me')
    }
  }, [])



  useEffect(() => {
    // 加载上传限制（头像选择时检查大小，每次进 MePage 刷新）
    api.get('/user/config/upload-limits').then((limits: any) => {
      sessionStorage.setItem('upload_limits', JSON.stringify({ ...limits, ts: Date.now() }))
    }).catch(() => {})

    // GitHub 绑定状态
    api.get<{ bound: boolean; username: string | null }>('/market/github/bind').then((r) => {
      setGhBind(r || { bound: false, username: null })
    }).catch(() => {})

    loadAccounts()

    // 加载我的 AI 列表
    api.get<AgentBrief[]>('/agents').then(r => {
      setAgents((Array.isArray(r) ? r : []).slice(0, 3))
    }).catch(() => {})

    // 加载用量概览
    setUsageLoading(true)
    api.get<UsageOverview[]>('/conversation-log/usage/overview?days=30').then(r => {
      setUsage(Array.isArray(r) ? r : [])
    }).catch(() => {}).finally(() => setUsageLoading(false))

    // 加载存储概览
    setStorageLoading(true)
    api.get<{ total_used: number; total_files: number; quota_mb: number; usage_percent: number }>('/user/storage').then(r => {
      setStorage(r)
    }).catch(() => {}).finally(() => setStorageLoading(false))

    // 加载个人统计（单次高效 COUNT 查询）
    api.get<{ ai_count: number; friend_count: number; group_count: number; storage_used: number }>('/user/stats').then(r => {
      setStats(r)
    }).catch(() => {})
  }, [])

  // 汇总
  const totalTokens = usage.reduce((s, u) => s + (u.total_tokens || 0), 0)
  const totalCalls = usage.reduce((s, u) => s + (u.total_calls || 0), 0)
  const totalReasoning = usage.reduce((s, u) => s + (u.reasoning_tokens || 0), 0)
  const totalCached = usage.reduce((s, u) => s + (u.cached_tokens || 0), 0)
  const totalPrompt = usage.reduce((s, u) => s + (u.prompt_tokens || 0), 0)
  const cacheRate = cacheHitRatePct(totalPrompt, totalCached)

  // 上线天数
  const daysSince = user?.created_at
    ? Math.max(1, Math.floor((Date.now() - parseServerDate(user.created_at).getTime()) / 86400000))
    : 1

  // ── 兑换码 ──
  const handleRedeem = async () => {
    if (!redeemCode.trim()) return
    setRedeeming(true)
    clearRedeemNotice()
    try {
      const res = await api.post<{ message: string }>('/user/redeem', { code: redeemCode.trim().toUpperCase() })
      redeemOk(res.message || t('common:redeemSuccess'))
      setRedeemCode('')
      refreshUser?.()
    } catch (err: any) {
      redeemFail(err.message || t('common:redeemFailed'))
    } finally { setRedeeming(false) }
  }


  useEffect(() => {
    if (bindSendCooldown <= 0) return
    const timer = setInterval(() => setBindSendCooldown(c => c - 1), 1000)
    return () => clearInterval(timer)
  }, [bindSendCooldown])

  const handleSendBindCode = async () => {
    if (!bindEmail || bindSendCooldown > 0) return
    setBindError('')
    try {
      await api.post('/auth/send-verification-code', { email: bindEmail, purpose: 'rebind' })
      setBindCodeSent(true)
      setBindSendCooldown(60)
    } catch (err: any) {
      setBindError(err.message || t('common:error'))
    }
  }

  const handleConfirmBind = async () => {
    if (!bindEmail || !bindCode) return
    setBindLoading(true)
    setBindError('')
    try {
      await rebindEmail(bindEmail, bindCode)
      setShowBindEmail(false)
      setBindEmail('')
      setBindCode('')
      setBindCodeSent(false)
    } catch (err: any) {
      setBindError(err.message || t('common:error'))
    } finally { setBindLoading(false) }
  }

  const handleRemoveEmail = async () => {
    const ok = await confirmAsync({ message: t('auth:removeEmail') + '?', danger: true })
    if (!ok) return
    try {
      await removeEmail()
    } catch (err: any) {
      notifyFail(err.message || t('common:error'))
    }
  }

  // ── 编辑资料 ──
  const openEditProfile = () => {
    setEditUsername(user?.username || '')
    setEditPassword('')
    setEditBio(user?.bio || '')
    setEditStatusText(user?.status_text || '')
    setEditStatusColor(user?.status_color || '')
    setEditAvatarUrl(user?.avatar_url || '')
    setShowEditProfile(true)
  }
  /** 打开头像预览：资料卡上那颗传当前头像，编辑弹窗里那颗沿用已初始化的 editAvatarUrl */
  const openAvatarEditor = (url?: string) => {
    if (url !== undefined) setEditAvatarUrl(url)
    setAvatarEditorOpen(true)
  }
  const handleAvatarPickerUpload = async (blob: Blob) => {
    const ext = blob.type === 'image/gif' ? 'gif' : blob.type === 'image/png' ? 'png' : 'jpg'
    const res = await api.upload('/user/avatar', new File([blob], `avatar.${ext}`, { type: blob.type || 'image/jpeg' }))
    setEditAvatarUrl(res.avatar_url)
    refreshUser?.()
    // 头像预览组件要拿新地址立刻换掉大图
    return res.avatar_url as string
  }
  const handleSaveProfile = async () => {
    setEditSaving(true)
    try {
      const body: any = {}
      if (editUsername && editUsername !== user?.username) body.username = editUsername
      if (editPassword) body.password = editPassword
      if (editBio !== (user?.bio || '')) body.bio = editBio
      if (editStatusText !== (user?.status_text || '')) body.status_text = editStatusText
      if (editStatusColor !== (user?.status_color || '')) body.status_color = editStatusColor || null
      if (editAvatarUrl !== (user?.avatar_url || '')) body.avatar_url = editAvatarUrl
      if (Object.keys(body).length > 0) {
        await api.put('/user/settings', body)
      }
      await refreshUser?.()
      setShowEditProfile(false)
    } catch (err: any) {
      notifyFail(err.message || t('error:saveFailed'))
    } finally { setEditSaving(false) }
  }

  if (!user) return null

  return (
    <PageShell title={t('me:title')} width="content" contentClassName="space-y-5">

      {/* ====== 个人资料卡 ====== */}
      <div className="bg-surface rounded-dialog border border-border p-5">
        <div className="flex items-center gap-4">
          {/* 头像：点它直接看大图 / 换头像，与编辑资料弹窗里那个入口是同一个 */}
          <div className="shrink-0">
            <button
              type="button"
              onClick={() => openAvatarEditor(user.avatar_url || '')}
              aria-label={t('me:changeAvatar')}
              className="block rounded-full transition-opacity hover:opacity-80"
            >
              {user.avatar_url ? (
                <div className="relative w-16 h-16 rounded-full overflow-hidden elev-sm">
                  <div className="absolute inset-px rounded-full bg-gradient-to-br from-primary-500 to-primary-700/30" />
                  <AvatarImage
                    src={user.avatar_url}
                    alt=""
                    className="relative w-full h-full rounded-full object-cover"
                    fallback={<span className="relative w-full h-full flex items-center justify-center"><User size={28} className="text-white" /></span>}
                  />
                </div>
              ) : (
                <div className="w-16 h-16 rounded-full bg-gradient-to-br from-primary-500 to-primary-700 flex items-center justify-center elev-sm">
                  <User size={28} className="text-white" />
                </div>
              )}
            </button>
          </div>

          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2">
              <h2 className="text-lg font-semibold text-textPrimary truncate">{user.username}</h2>
              {user.role === 'admin' && (
                <span className="chip chip-accent shrink-0">{t('me:adminBadge')}</span>
              )}
            </div>
            <div className="flex items-center gap-3 mt-1 text-xs text-textMuted">
              <span className="flex items-center gap-1"><Bot size={12} /> AI {agents.length}</span>
              <span>{t('me:daysOnline')} {daysSince} {t('me:daysSuffix')}</span>
              {user.status_text && (
                <span className="font-medium" style={user.status_color
                  ? getStatusTextStyle(user.status_color, theme === 'dark' ? BG_SURFACE_DARK : BG_SURFACE_LIGHT)
                  : undefined}>
                  {user.status_text}
                </span>
              )}
            </div>
            <button
              onClick={openEditProfile}
              className="mt-2 text-xs text-primary-400 hover:text-primary-500 dark:hover:text-primary-300 flex items-center gap-1 transition-colors"
            >
              <Edit3 size={12} /> {t('me:editProfile')}
            </button>
            {/* 邮箱 */}
            <div className="mt-3 pt-3 border-t border-border/60">
              <span className="text-3xs text-textMuted uppercase tracking-wider">{t('auth:email')}</span>
              <div className="flex items-center gap-2 mt-1">
                {user?.email ? (
                  <>
                    <span className="text-sm text-textPrimary truncate">{user.email}</span>
                    {user.email_verified ? (
                      <span className="chip chip-mint shrink-0">{t('auth:emailVerified')}</span>
                    ) : (
                      <span className="chip chip-accent shrink-0">{t('auth:emailNotVerified')}</span>
                    )}
                  </>
                ) : (
                  <span className="text-sm text-textMuted">{t('auth:noEmailBound')}</span>
                )}
                <button
                  onClick={() => setShowBindEmail(true)}
                  className="text-3xs text-primary-400 hover:text-primary-500 transition-colors"
                >
                  {user?.email ? t('auth:changeEmail') : t('auth:bindEmailTitle')}
                </button>
                {user?.email && (
                  <button
                    onClick={handleRemoveEmail}
                    className="text-3xs text-rose-400 hover:text-rose-500 dark:hover:text-rose-300 transition-colors"
                  >
                    {t('auth:removeEmail')}
                  </button>
                )}
              </div>
            </div>
            {/* GitHub（商城同步身份） */}
            <div className="mt-3 pt-3 border-t border-border/60">
              <span className="text-3xs text-textMuted uppercase tracking-wider">GitHub</span>
              <div className="flex items-center gap-2 mt-1">
                <Github size={13} className="text-textMuted shrink-0" />
                {ghBind.bound ? (
                  <>
                    <span className="text-sm text-textPrimary truncate">@{ghBind.username}</span>
                    <span className="chip chip-mint shrink-0">已绑定</span>
                  </>
                ) : (
                  <span className="text-sm text-textMuted">未绑定</span>
                )}
                <button
                  onClick={() => setShowBindGithub(true)}
                  className="text-3xs text-primary-400 hover:text-primary-500 transition-colors"
                >
                  {ghBind.bound ? '更换' : '绑定'}
                </button>
                {ghBind.bound && (
                  <button
                    onClick={doUnbindGithub}
                    className="text-3xs text-rose-400 hover:text-rose-500 dark:hover:text-rose-300 transition-colors"
                  >
                    解绑
                  </button>
                )}
              </div>
              <div className="text-3xs text-textMuted mt-1">用于世界商城同步，以你的身份推送</div>
            </div>
          </div>
        </div>

        {/* 个人统计概览 */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mt-4 pt-4 border-t border-border/60">
          <StatCard
            icon={<Bot size={18} className="text-primary-400" />}
            value={stats?.ai_count ?? '...'}
            label={t('me:aiCountCard')}
            bg="bg-primary-500/5"
            onClick={() => navigate('/agents')}
          />
          <StatCard
            icon={<Users size={18} className="text-mint-400" />}
            value={stats?.friend_count ?? '...'}
            label={t('me:friendCountCard')}
            bg="bg-mint-500/5"
            onClick={() => navigate('/list')}
          />
          <StatCard
            icon={<MessageSquare size={18} className="text-accent-400" />}
            value={stats?.group_count ?? '...'}
            label={t('me:groupCountCard')}
            bg="bg-accent-500/5"
            onClick={() => navigate('/chat')}
          />
          <StatCard
            icon={<HardDrive size={18} className="text-accent-400" />}
            value={stats ? formatFileSize(stats.storage_used) : '...'}
            label={t('me:storageUsedCard')}
            bg="bg-accent-500/5"
            onClick={() => navigate('/me/storage')}
          />
        </div>
      </div>

      {/* ====== 我的账号（哪个 AI 挂着哪个 QQ） ====== */}
      {accounts.length > 0 && (
        <div className="bg-surface rounded-dialog border border-border p-5">
          <h3 className="text-sm font-semibold text-textPrimary flex items-center gap-2 mb-3">
            <QrCode size={16} className="text-primary-400" /> {t('me:channelAccounts')}
          </h3>
          <div className="space-y-2">
            {accounts.map(a => (
              <div key={a.instance} className="flex items-center gap-3 bg-canvas rounded-card border border-border px-3 py-2.5">
                <AvatarImage
                  src={a.avatar}
                  alt=""
                  className="w-9 h-9 rounded-full object-cover shrink-0"
                  fallback={(
                    <div className="w-9 h-9 rounded-full bg-gradient-to-br from-primary-500 to-primary-700 flex items-center justify-center shrink-0">
                      <QrCode size={15} className="text-white" />
                    </div>
                  )}
                />
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="text-sm text-textPrimary truncate">
                      {a.nick || (a.uin ? `QQ ${a.uin}` : a.agent_name)}
                    </span>
                    <span className={a.logged_in && a.online ? 'chip chip-mint shrink-0' : 'chip chip-muted shrink-0'}>
                      {a.logged_in && a.online ? t('me:channelAccountOnline') : t('me:channelAccountOffline')}
                    </span>
                  </div>
                  <div className="text-3xs text-textMuted truncate mt-0.5">
                    {a.uin ? `QQ ${a.uin} · ` : ''}{a.label} · {a.agent_name}
                  </div>
                </div>
                <button
                  onClick={() => relogin(a)}
                  disabled={accountBusy}
                  className="text-xs text-primary-400 hover:text-primary-500 dark:hover:text-primary-300 shrink-0 disabled:opacity-50"
                >
                  {t('me:channelAccountRelogin')}
                </button>
              </div>
            ))}
          </div>
          {accountError && <p className="text-3xs text-rose-400 mt-2">{accountError}</p>}
        </div>
      )}

      {/* ====== 我的 AI ====== */}
      <div className="bg-surface rounded-dialog border border-border p-5">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-semibold text-textPrimary flex items-center gap-2">
            <Bot size={16} className="text-primary-400" /> {t('me:myAiSection')}
          </h3>
          <Link to="/agents" className="text-xs text-primary-400 hover:text-primary-500 dark:hover:text-primary-300 flex items-center gap-1 transition-colors">
            {t('me:viewAll')} <ArrowRight size={12} />
          </Link>
        </div>
        {agents.length === 0 ? (
          <p className="text-sm text-textMuted py-3 text-center">{t('me:noAiLink')}<Link to="/agents" className="text-primary-400">{t('me:goCreate')}</Link></p>
        ) : (
          <div className="flex gap-3 overflow-x-auto pb-1">
            {agents.map(a => (
              <Link
                key={a.id}
                to={`/agents/${a.id}`}
                className="card card-interactive shrink-0 w-28 p-3 text-center"
              >
                {a.avatar_url ? (
                  <div className={`relative w-10 h-10 rounded-full mx-auto mb-1.5 elev-sm overflow-hidden`}>
                    <div className={`absolute inset-px rounded-full ${avatarGradient('ai', false, true)}`} />
                    <AvatarImage
                      src={a.avatar_url}
                      alt=""
                      className="relative w-full h-full rounded-full object-cover"
                      fallback={<span className="relative w-full h-full flex items-center justify-center"><Bot size={18} className="text-white" /></span>}
                    />
                  </div>
                ) : (
                  <div className={`w-10 h-10 rounded-full flex items-center justify-center mx-auto mb-1.5 elev-sm ${avatarGradient('ai', false, false)}`}>
                    <Bot size={18} className="text-white" />
                  </div>
                )}
                <div className="text-xs font-medium text-textPrimary truncate">{a.name}</div>
                <div className="text-3xs text-textMuted mt-0.5">{a.state === 'active' ? t('me:stateActive') : a.state === 'dnd' ? t('me:stateDnd') : t('me:stateOffline')}</div>
                {(AI_TYPE_LABEL[a.ai_type]) && (
                  <span className={'chip mt-1 ' + AI_TYPE_LABEL[a.ai_type].cls}>
                    {t(AI_TYPE_LABEL[a.ai_type].key)}
                  </span>
                )}
              </Link>
            ))}
          </div>
        )}
      </div>

      {/* ====== API 用量 ====== */}
      <div className="bg-surface rounded-dialog border border-border p-5">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-semibold text-textPrimary flex items-center gap-2">
            <BarChart3 size={16} className="text-primary-400" /> {t('me:apiUsage30d')}
          </h3>
          <Link to="/me/usage" className="text-xs text-primary-400 hover:text-primary-500 dark:hover:text-primary-300 flex items-center gap-1 transition-colors">
            {t('me:viewDetails')} <ArrowRight size={12} />
          </Link>
        </div>
        {usageLoading ? (
          <div className="flex justify-center py-6"><Loader2 size={18} className="animate-spin text-textMuted" /></div>
        ) : (
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {[
              { key: 'me:totalTokens', value: fmtTokenNum(totalTokens, lang), icon: Activity, color: 'text-primary-400' },
              { key: 'me:calls', value: totalCalls, icon: BarChart3, color: 'text-mint-400' },
              { key: 'me:cacheHitRate', value: `${cacheRate}%`, icon: FileText, color: 'text-accent-400' },
              { key: 'me:thinkingTokens', value: fmtTokenNum(totalReasoning, lang), icon: Activity, color: 'text-accent-400' },
            ].map(item => (
              <div key={item.key} className="bg-canvas rounded-card p-3 text-center">
                <item.icon size={16} className={`${item.color} mx-auto mb-1`} />
                <div className="text-sm font-semibold text-textPrimary">{item.value}</div>
                <div className="text-3xs text-textMuted">{t(item.key)}</div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* ====== 存储概览 ====== */}
      <a href="/me/storage" className="block bg-surface rounded-dialog border border-border p-5 hover:bg-elevated transition-colors">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-semibold text-textPrimary flex items-center gap-2">
            <HardDrive size={16} className="text-primary-400" /> {t('me:storageSection')}
          </h3>
          <span className="text-xs text-primary-400">查看存储 →</span>
        </div>
        {storageLoading ? (
          <div className="flex justify-center py-6"><Loader2 size={18} className="animate-spin text-textMuted" /></div>
        ) : storage ? (
          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs text-textMuted">
              <span>{t('me:used')} {storage.total_used >= 1048576 ? `${(storage.total_used / 1048576).toFixed(1)}MB` : `${(storage.total_used / 1024).toFixed(0)}KB`}</span>
              <span className={storage.usage_percent > 90 ? 'text-rose-400 font-medium' : storage.usage_percent > 70 ? 'text-accent-400 font-medium' : ''}>
                {storage.usage_percent}%
              </span>
            </div>
            <div className="w-full h-2 bg-canvas rounded-full overflow-hidden">
              <div
                className={`h-full rounded-full transition-all duration-500 ${
                  storage.usage_percent > 90 ? 'bg-rose-400' : storage.usage_percent > 70 ? 'bg-accent-400' : 'bg-primary-400'
                }`}
                style={{ width: `${Math.min(storage.usage_percent, 100)}%` }}
              />
            </div>
            <div className="flex items-center justify-between text-3xs text-textMuted">
              <span>{storage.total_files} {t('me:fileCountSuffix')}</span>
              <span>{t('me:quota')} {storage.quota_mb}MB</span>
            </div>
            {storage.usage_percent > 90 && (
              <p className="text-xs text-rose-400">{t('me:storageWarning')}</p>
            )}
          </div>
        ) : (
          <p className="text-sm text-textMuted py-3 text-center">{t('me:noStorageData')}</p>
        )}
      </a>

      {/* ====== 兑换码 ====== */}
      <div id="redeem-section" className="bg-surface rounded-dialog border border-border p-5">
        <h3 className="text-sm font-semibold text-textPrimary mb-3 flex items-center gap-2">
          <Gift size={16} className="text-primary-400" /> {t('me:redeemSection')}
        </h3>
        {/* 输入框与按钮同高（都是 2rem），否则按钮会矮一截、看着没对齐 */}
        <div className="flex items-center gap-2">
          <input
            type="text"
            value={redeemCode}
            onChange={e => setRedeemCode(e.target.value)}
            placeholder={t('me:redeemPlaceholder')}
            className="field flex-1 min-w-0 font-mono"
          />
          <button
            onClick={handleRedeem}
            disabled={redeeming || !redeemCode.trim()}
            className="btn btn-sm btn-primary"
          >
            {redeeming ? <Loader2 size={14} className="animate-spin" /> : t('me:redeemButton')}
          </button>
        </div>
        {redeemNotice && (
          <p className={`text-xs mt-2 ${NOTICE_TEXT_CLASS[redeemNotice.tone]}`}>
            {redeemNotice.text}
          </p>
        )}
      </div>

      {/* ====== 管理员入口 ====== */}
      {user.role === 'admin' && (
        <Link
          to="/admin"
          className="bg-surface rounded-dialog border border-border flex items-center gap-3 px-5 py-3 hover:bg-elevated transition-colors"
        >
          <Shield size={16} className="text-accent-400 shrink-0" />
          <div className="flex-1 min-w-0">
            <div className="text-sm text-textPrimary">{t('me:managementSection')}</div>
            <div className="text-xs text-textMuted">{t('me:managementDesc')}</div>
          </div>
          <ChevronRight size={14} className="text-textMuted shrink-0" />
        </Link>
      )}

      {/* ====== 设置入口 ====== */}
      <Link
        to="/settings"
        className="bg-surface rounded-dialog border border-border p-5 flex items-center gap-3 hover:bg-elevated transition-colors"
      >
        <Settings size={18} className="text-textMuted shrink-0" />
        <div className="flex-1 min-w-0">
          <div className="text-sm text-textPrimary">{t('me:settings')}</div>
        </div>
        <ChevronRight size={14} className="text-textMuted shrink-0" />
      </Link>

      {/* ====== 退出登录 ====== */}
      <Button
        variant="outline-danger"
        size="md"
        className="w-full"
        icon={<LogOut size={14} />}
        onClick={logout}
      >
        {t('me:logout')}
      </Button>

      {/* ====== 扫码登录弹窗（重新登录拉不回来时才有） ====== */}
      {qrAccount && (
        <Dialog onClose={() => { setQrAccount(null); setQrPng('') }} className="flex items-center justify-center p-4">
          <div className="bg-surface border border-border rounded-dialog p-6 w-full max-w-xs elev-2xl text-center" onClick={e => e.stopPropagation()}>
            <h3 className="text-sm font-semibold text-textPrimary mb-1 flex items-center justify-center gap-2">
              <QrCode size={15} className="text-primary-400" /> {t('me:channelAccountQrTitle')}
            </h3>
            <p className="text-3xs text-textMuted mb-3 truncate">{qrAccount.nick || qrAccount.uin} · {qrAccount.agent_name}</p>
            {qrPng ? (
              <img src={`data:image/png;base64,${qrPng}`} className="w-48 h-48 mx-auto rounded-card bg-white p-1" />
            ) : (
              <div className="w-48 h-48 mx-auto flex items-center justify-center">
                <Loader2 size={20} className="animate-spin text-textMuted" />
              </div>
            )}
            <p className="text-3xs text-textMuted mt-3">{t('me:channelAccountQrHint')}</p>
            {accountError && <p className="text-3xs text-rose-400 mt-1">{accountError}</p>}
            <button
              onClick={() => relogin(qrAccount)}
              disabled={accountBusy}
              className="mt-3 text-xs text-primary-400 hover:text-primary-500 dark:hover:text-primary-300 disabled:opacity-50"
            >
              {accountBusy ? t('me:channelAccountPulling') : t('me:channelAccountQrNew')}
            </button>
          </div>
        </Dialog>
      )}

      {/* ====== 编辑资料弹窗 ====== */}
      {showEditProfile && (
        <Dialog onClose={() =>  setShowEditProfile(false)} className="flex items-center justify-center">
          <div
            className="bg-surface rounded-dialog border border-border w-full max-w-sm mx-4 elev-2xl overflow-hidden"
            onClick={e => e.stopPropagation()}
          >
            {/* 头/尾与「AI 本体设置」同一套：头部 top-bar 阴影、内容区两端渐隐、底部 modal-footer */}
            <PageHeader title={t('me:editProfileModalTitle')}>
              <IconButton icon={<X size={16} />} label={t('common:close')} size="sm" onClick={() => setShowEditProfile(false)} />
            </PageHeader>
            <div ref={editBodyRef} className={`${scrollFadeClass(editBodyEdges)} p-5 space-y-4 max-h-[70vh] overflow-y-auto`}>
              {/* 头像 */}
              <div className="flex flex-col items-center gap-2">
                <button
                  type="button"
                  onClick={() => openAvatarEditor()}
                  aria-label={t('me:changeAvatar')}
                  className="w-20 h-20 rounded-full bg-primary-500/10 grid place-items-center overflow-hidden border-2 border-border transition-opacity hover:opacity-80"
                >
                  <AvatarImage
                    src={editAvatarUrl}
                    alt=""
                    className="w-full h-full object-cover"
                    fallback={<User size={32} className="text-primary-400" />}
                  />
                </button>
              </div>
              <div>
                <label className="block text-xs font-medium text-textSecondary mb-1">{t('me:usernameField')}</label>
                {/* 受控模式：只负责「显示 / 点开改」，保存仍走底部的整页保存 */}
                <EditableText
                  value={editUsername}
                  onChange={setEditUsername}
                  emptyText={user?.username || ''}
                  placeholder={t('me:usernameField')}
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-textSecondary mb-1">{t('me:bioField')}</label>
                <EditableText
                  multiline
                  rows={3}
                  value={editBio}
                  onChange={setEditBio}
                  clampLines={4}
                  emptyText={t('me:bioPlaceholder')}
                  placeholder={t('me:bioPlaceholder')}
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-textSecondary mb-1">{t('me:statusTextField')}</label>
                <EditableText
                  value={editStatusText}
                  onChange={setEditStatusText}
                  emptyText={t('me:statusTextPlaceholder')}
                  placeholder={t('me:statusTextPlaceholder')}
                  hint={t('me:statusTextChars', { n: String(editStatusText.length) })}
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-textSecondary mb-1">{t('me:statusColorLabel')}</label>
                <StatusColorPicker value={editStatusColor} onChange={setEditStatusColor} />
              </div>
              <div>
                <label className="block text-xs font-medium text-textSecondary mb-1">{t('me:passwordField')}</label>
                <SecretInput
                  value={editPassword}
                  onChange={e => setEditPassword(e.target.value)}
                  placeholder={t('me:passwordMinHint')}
                  wrapperClassName="w-full"
                />
              </div>
            </div>
            <DialogFooter block>
              <SaveButton saving={editSaving} onClick={handleSaveProfile} label={t('me:saveButton')} />
            </DialogFooter>
          </div>
        </Dialog>
      )}

      {/* 头像裁剪弹窗 */}
      {avatarEditorOpen && (
        <AvatarEditor
          url={editAvatarUrl || null}
          onUpload={handleAvatarPickerUpload}
          onClose={() => setAvatarEditorOpen(false)}
          title={t('me:changeAvatar')}
        />
      )}

      {/* 文件转发弹窗 */}


      {/* v0.2.0 邮箱绑定弹窗 */}
      {showBindEmail && (
        <Dialog onClose={() =>  setShowBindEmail(false)} className="flex items-center justify-center p-4">
          <div className="bg-surface border border-border rounded-dialog p-6 w-full max-w-sm elev-2xl" onClick={e => e.stopPropagation()}>
            <h3 className="text-lg font-semibold text-textPrimary mb-4">{t('auth:bindEmailTitle')}</h3>
            <div className="space-y-3">
              <div>
                <label className="block text-xs text-textSecondary mb-1">{t('auth:email')}</label>
                <input
                  type="email"
                  value={bindEmail}
                  onChange={e => { setBindEmail(e.target.value); setBindCodeSent(false) }}
                  className="field w-full"
                  placeholder={t('auth:emailPlaceholder')}
                />
              </div>
              <Button
                variant="outline"
                size="md"
                className="w-full"
                onClick={handleSendBindCode}
                disabled={!bindEmail || bindSendCooldown > 0}
              >
                {bindSendCooldown > 0
                  ? t('auth:codeResendIn').replace('{seconds}', String(bindSendCooldown))
                  : bindCodeSent ? t('auth:codeSent') : t('auth:sendCode')
                }
              </Button>
              {bindCodeSent && (
                <div>
                  <label className="block text-xs text-textSecondary mb-2 text-center">{t('auth:codePlaceholder')}</label>
                  <VerificationCodeInput
                    value={bindCode}
                    onChange={setBindCode}
                    disabled={bindLoading}
                  />
                </div>
              )}
              {bindError && (
                <div className="text-sm text-rose-400 bg-rose-500/10 border border-rose-500/20 rounded-card px-3 py-2">{bindError}</div>
              )}
              <div className="flex gap-2 pt-2">
                <Button variant="outline" size="md" className="flex-1" onClick={() => setShowBindEmail(false)}>{t('common:cancel')}</Button>
                <button
                  onClick={handleConfirmBind}
                  disabled={!bindEmail || !bindCode || bindLoading}
                  className="btn btn-sm btn-primary flex-1"
                >
                  {bindLoading ? t('auth:verifying') : t('common:confirm')}
                </button>
              </div>
            </div>
          </div>
        </Dialog>
      )}

      {/* GitHub 绑定弹窗 */}
      {showBindGithub && (
        <Dialog onClose={() =>  setShowBindGithub(false)} className="flex items-center justify-center p-4">
          <div className="bg-surface border border-border rounded-dialog p-6 w-full max-w-sm elev-2xl" onClick={e => e.stopPropagation()}>
            <h3 className="text-lg font-semibold text-textPrimary mb-1">绑定 GitHub 账户</h3>
            <p className="text-xs text-textMuted mb-4">用于世界商城同步——以你的身份推送到 Copree-Community。Token 加密存储，仅本实例可见。</p>
            <div className="space-y-3">
              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="block text-xs text-textSecondary">GitHub Token（classic 或 fine-grained，需仓库写权限）</label>
                  <ExternalLinkSafe href="https://github.com/settings/tokens/new" className="text-3xs text-primary-400 hover:text-primary-500 dark:hover:text-primary-300 transition-colors shrink-0">去 GitHub 生成 token →</ExternalLinkSafe>
                </div>
                <SecretInput
                  value={ghToken}
                  onChange={e => setGhToken(e.target.value)}
                  onKeyDown={e => { if (e.key === 'Enter') doBindGithub() }}
                  placeholder="ghp_… / github_pat_…"
                  wrapperClassName="w-full"
                />
              </div>
              {ghError && (
                <div className="text-sm text-rose-400 bg-rose-500/10 border border-rose-500/20 rounded-card px-3 py-2">{ghError}</div>
              )}
              <div className="flex gap-2 pt-2">
                <Button
                  variant="outline"
                  size="md"
                  className="flex-1"
                  onClick={() => setShowBindGithub(false)}
                >
                  取消
                </Button>
                <button
                  onClick={doBindGithub}
                  disabled={!ghToken.trim() || ghBinding}
                  className="btn btn-sm btn-primary flex-1"
                >
                  {ghBinding ? '绑定中…' : '绑定'}
                </button>
              </div>
            </div>
          </div>
        </Dialog>
      )}
    </PageShell>
  )
}
