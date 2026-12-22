import { useState, useEffect, type CSSProperties } from 'react'
import { emit, on } from '../utils/events'
import { api } from '../api/client'
import ChatView from './ChatView'
import ChatHeader from './shared/ChatHeader'
import RemarkName from './RemarkName'
import { avatarInitial } from '../utils/remark'
import { useRemark } from '../hooks/useRemarks'
import { CHAT_HEADER_INSET } from './shared/chatHeaderInset'
import DMSettingsPanel from './DMSettingsPanel'
import ProfileCard from './ProfileCard'
import { Bell, BellOff, Settings, Globe, ShieldAlert, Phone, Search } from 'lucide-react'
import VoiceCallModal from './VoiceCallModal'
import { LoadFailure } from './ui'
import { updateSession } from '../hooks/useChatLists'
import AvatarImage from './ui/AvatarImage'
import { getStateDotColor } from '../constants'
import { avatarGradient } from '../utils/avatar'
import { formatMessageTime } from '../utils/time'
import { useLang } from '../i18n/I18nContext'
import { useT } from '../i18n/I18nContext'

interface DMChatViewProps {
  sessionId: string
  onMobileBack?: () => void
}

export default function DMChatView({ sessionId, onMobileBack }: DMChatViewProps) {
  const t = useT()
  const lang = useLang()
  const [partner, setPartner] = useState<{ id: number; name: string; type: string; state: string | null; last_active_at?: string | null; is_federated?: boolean; avatar_url?: string | null } | null>(null)
  const [myDndUntil, setMyDndUntil] = useState<string | null>(null)
  const [showSettings, setShowSettings] = useState(false)
  const [showProfile, setShowProfile] = useState(false)
  const [tokenUsage, setTokenUsage] = useState<{ total_tokens: number; api_calls: number } | null>(null)
  /** 对面的 AI 能不能通话：不能通就不给入口（点下去只会拿到一个关闭码） */
  const [voiceAgent, setVoiceAgent] = useState<{ id: number; voice_call_ready: boolean } | null>(null)
  const [showCall, setShowCall] = useState(false)
  /** 会话元数据加载状态：失败时给出重试入口，不把标题栏留在「加载中…」 */
  const [metaStatus, setMetaStatus] = useState<'loading' | 'ok' | 'error'>('loading')
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    if (!sessionId) return
    let alive = true
    setPartner(null)
    setMyDndUntil(null)
    setTokenUsage(null)
    setMetaStatus('loading')
    // 先加载会话元数据（标题栏）；消息加载由 ChatView 负责
    api.get(`/dm/${sessionId}?summary=true`).then((data) => {
      if (!alive) return
      if (!data?.partner) throw new Error('missing partner')
      setPartner(data.partner)
      const until = data.my_dnd_until || null
      setMyDndUntil(until)
      updateSession(sessionId, { my_dnd_until: until })
      setMetaStatus('ok')
    }).catch((err) => {
      if (!alive) return
      console.error('加载私信会话失败:', err)
      setMetaStatus('error')
    })
    // 并行加载 token 用量；失败不影响会话主体
    api.get(`/dm/${sessionId}/my-token-usage`).then((data) => {
      if (alive) setTokenUsage(data)
    }).catch(() => {})
    return () => { alive = false }
  }, [sessionId, reloadKey])

  // 对方是 AI 时才查通话可用性：私信的 partner.id 是 users.id，通话要 agents.id，由后端换算
  useEffect(() => {
    setVoiceAgent(null)
    setShowCall(false)
    const partnerId = partner?.id
    if (!partnerId || partner?.type !== 'ai') return
    let alive = true
    api.get('/agents/by-user/' + partnerId).then((data) => {
      if (alive) setVoiceAgent({ id: Number(data.id), voice_call_ready: Boolean(data.voice_call_ready) })
    }).catch(() => { /* 不是 AI 或接口不可用：不给入口即可 */ })
    return () => { alive = false }
  }, [partner?.id, partner?.type])

  // 监听 DM 对方状态变化（后端 state_change 广播）→ 实时更新头部状态点
  useEffect(() => on('dm-partner-state:changed', (d) => {
    if (!d || typeof d.user_id !== 'number') return
    setPartner((prev) => {
      if (!prev || prev.id !== d.user_id) return prev
      return { ...prev, state: d.state, last_active_at: d.last_active_at ?? prev.last_active_at }
    })
  }), [])

  // 本地状态管头部图标，共享会话列表管侧栏与通知缓存；两处一起改，免得免打扰只生效一半
  const applyDndChange = (dndUntil: string | null) => {
    setMyDndUntil(dndUntil)
    updateSession(sessionId, { my_dnd_until: dndUntil })
  }

  const handleToggleDnd = async () => {
    try {
      if (myDndUntil) {
        await api.post(`/dm/${sessionId}/dnd/cancel`)
        applyDndChange(null)
      } else {
        await api.post(`/dm/${sessionId}/dnd`, { duration_minutes: null })
        applyDndChange('permanent')
      }
    } catch { /* ignore */ }
  }

  // 备注从 store 读（会话列表已经灌过一次）：头部不依赖后端为这个多返一个字段
  const { value: partnerRemark } = useRemark('user', partner?.id ?? 0)
  const stateColor = getStateDotColor(partner?.state)
  const isActive = partner?.state === 'active'

  return (
    <div
      className="flex-1 flex flex-col min-h-0 overflow-hidden relative"
      style={{ '--header-inset': CHAT_HEADER_INSET } as CSSProperties}
    >
      {/* 头部与群聊共用一份（shared/ChatHeader），消息从条底下滚过去 */}
      <ChatHeader
        onBack={onMobileBack}
        backTitle={t('dm:sessionList')}
        avatar={
          <button onClick={() => partner && setShowProfile(true)} className="shrink-0" title={t('profileCard:viewProfile')}>
            {partner?.avatar_url ? (
              <div className="relative w-8 h-8 rounded-full overflow-hidden">
                <div className={'absolute inset-px rounded-full ' + avatarGradient(partner.type, false, true)} />
                <AvatarImage
                  src={partner.avatar_url}
                  alt={partner.name || ''}
                  className="relative w-full h-full rounded-full object-cover"
                  fallback={(
                    <span className="relative w-full h-full flex items-center justify-center text-xs font-bold text-white">
                      {partner?.type === 'system' ? <ShieldAlert size={14} className="text-white" /> : avatarInitial(partnerRemark, partner?.name)}
                    </span>
                  )}
                />
              </div>
            ) : (
              <div className={'w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold text-white overflow-hidden ' + avatarGradient(partner?.type, false, false)}>
                {partner?.type === 'system'
                  ? <ShieldAlert size={14} className="text-white" />
                  : avatarInitial(partnerRemark, partner?.name)}
              </div>
            )}
          </button>
        }
        title={partner
          ? <RemarkName remark={partnerRemark} name={partner.name} />
          : metaStatus === 'error' ? t('common:loadFailed') : t('dm:loading')}
        chips={partner?.is_federated ? (
          <span className="chip chip-primary shrink-0" title={t('chat:federatedGroup')}>
            <Globe size={11} />
            {t('chat:federated')}
          </span>
        ) : null}
        status={partner ? (
          // 类型 + 状态 + 用量收成一行：头顶只有一条副标题，排两行在 56px 里会挤
          <span className={'inline-flex items-center gap-1 ' + (isActive ? 'text-mint-400' : partner.state === 'dnd' ? 'text-rose-400' : 'text-textMuted')}>
            <span className={'w-1.5 h-1.5 rounded-full ' + stateColor} />
            {partner.type === 'system' ? '系统通知' : partner.type === 'ai' ? t('dm:ai') : t('dm:user')}
            {' · '}
            {isActive ? t('dm:online') : partner.state === 'dnd' ? t('dm:shortDnd')
              : partner.last_active_at ? t('dm:lastActive') + ' ' + formatMessageTime(partner.last_active_at, lang) : t('dm:offline')}
            {tokenUsage && tokenUsage.total_tokens > 0
              && ' · ' + (tokenUsage.total_tokens >= 1000 ? (tokenUsage.total_tokens / 1000).toFixed(1) + 'k' : tokenUsage.total_tokens) + ' tokens'}
          </span>
        ) : null}
        actions={<>
          <button onClick={() => emit('chat:search:open')} className="icon-btn" title={t('chat:searchMessages')} aria-label={t('chat:searchMessages')}>
            <Search size={18} />
          </button>
          {voiceAgent?.voice_call_ready && (
            <button onClick={() => setShowCall(true)} className="icon-btn" title={t('voiceCall:entry')}>
              <Phone size={18} />
            </button>
          )}
          <button
            onClick={handleToggleDnd}
            className={'icon-btn' + (myDndUntil ? ' is-alert' : '')}
            title={myDndUntil ? t('dm:unmute') : t('dm:mute')}
          >
            {myDndUntil ? <BellOff size={18} /> : <Bell size={18} />}
          </button>
          <button onClick={() => setShowSettings(true)} className="icon-btn" title={t('dm:dmSettings')}>
            <Settings size={18} />
          </button>
        </>}
      />
      {metaStatus === 'error' ? (
        <div className="flex-1 flex items-center justify-center">
          <LoadFailure
            onRetry={() => {
              setMetaStatus('loading')
              setReloadKey((k) => k + 1)
            }}
          />
        </div>
      ) : (
        <ChatView key={`${sessionId}-${reloadKey}`} conversationType="dm" conversationId={sessionId} />
      )}

      {/* 私信设置面板 */}
      {showSettings && (
        <DMSettingsPanel
          sessionId={sessionId}
          partner={partner}
          myDndUntil={myDndUntil}
          onClose={() => setShowSettings(false)}
          onDndChange={applyDndChange}
        />
      )}

      {/* 语音通话 */}
      <VoiceCallModal
        open={showCall}
        agentId={voiceAgent?.id ?? null}
        agentName={partner?.name || ''}
        onClose={() => setShowCall(false)}
      />

      {/* 资料卡 */}
      {showProfile && partner && (
        <ProfileCard
          entityType={partner.type as 'human' | 'ai'}
          entityId={partner.id}
          entityName={partner.name}
          state={partner.state || undefined}
          onClose={() => setShowProfile(false)}
        />
      )}
    </div>
  )
}
