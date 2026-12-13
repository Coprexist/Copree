import { useEffect, useRef } from 'react'
import { Mic, MicOff, PhoneOff } from 'lucide-react'
import Modal from './ui/Modal'
import Button from './ui/Button'
import { useT } from '../i18n/I18nContext'
import { useRealtimeVoice } from '../hooks/useRealtimeVoice'
import { currentVoiceSupport } from '../utils/realtimeVoice'

/**
 * 语音通话面板：一条 WS + 麦克风 + 下行播放。
 *
 * 打开即接通、关闭即挂断——没有「先进来再点开始」这一步：通话是一个动作，
 * 不是一块可以停在那儿的界面。状态、关闭码与收尾都在 useRealtimeVoice 里，
 * 这里只负责把状态画出来。
 */
interface VoiceCallModalProps {
  open: boolean
  agentId: number | null
  agentName: string
  onClose: () => void
}

function formatSeconds(total: number): string {
  const safe = Math.max(0, Math.floor(total))
  const minutes = Math.floor(safe / 60)
  const seconds = safe % 60
  return minutes + ':' + String(seconds).padStart(2, '0')
}

export default function VoiceCallModal({ open, agentId, agentName, onClose }: VoiceCallModalProps) {
  const t = useT()
  const { status, errorKey, detail, seconds, assistantText, userText, start, stop } =
    useRealtimeVoice(agentId)
  const supported = currentVoiceSupport()

  // 依赖只留 open / agentId：start 与 stop 的标识会随渲染变化，
  // 放进依赖表会让「重渲染一次就挂断一次」，这里用 ref 取当前那份。
  const startRef = useRef(start)
  const stopRef = useRef(stop)
  startRef.current = start
  stopRef.current = stop

  useEffect(() => {
    if (!open) return
    if (supported && agentId !== null) startRef.current()
    return () => { stopRef.current() }
  }, [open, supported, agentId])

  const live = status === 'connecting' || status === 'ready'
  const failure = status === 'error'
  const ended = status === 'ended'

  const statusText = !supported
    ? t('voiceCall:unsupported')
    : status === 'ready'
      ? t('voiceCall:listening')
      : ended
        ? t('voiceCall:ended', { seconds: Math.floor(seconds) })
        : failure
          ? (errorKey ? t('voiceCall:' + errorKey) : t('voiceCall:closeUnknown'))
          : t('voiceCall:connecting')

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={t('voiceCall:title') + ' · ' + agentName}
      size="sm"
      closeOnOverlay={false}
      footer={
        live ? (
          <Button variant="danger" icon={<PhoneOff size={16} />} onClick={stop}>
            {t('voiceCall:hangUp')}
          </Button>
        ) : (
          <Button variant="secondary" onClick={onClose}>
            {t('common:close')}
          </Button>
        )
      }
    >
      <div className="flex flex-col items-center gap-4 py-2">
        <div
          className={
            'w-16 h-16 rounded-full flex items-center justify-center '
            + (status === 'ready' ? 'bg-primary-500/15 text-primary-500 animate-pulse' : 'bg-elevated text-textMuted')
          }
          aria-hidden="true"
        >
          {supported ? <Mic size={26} /> : <MicOff size={26} />}
        </div>

        <div className="text-center">
          <div className="text-sm font-medium">{statusText}</div>
          {live && <div className="text-xs text-textMuted mt-1">{formatSeconds(seconds)}</div>}
          {failure && detail && <div className="text-xs text-textMuted mt-1">{detail}</div>}
          {!supported && <div className="text-xs text-textMuted mt-1">{t('voiceCall:hint')}</div>}
        </div>

        {(userText || assistantText) && (
          <div className="w-full flex flex-col gap-2 text-sm">
            {userText && (
              <div className="rounded-xl bg-elevated px-3 py-2">
                <div className="text-[11px] text-textMuted mb-0.5">{t('voiceCall:you')}</div>
                <div>{userText}</div>
              </div>
            )}
            {assistantText && (
              <div className="rounded-xl border border-border px-3 py-2">
                <div className="text-[11px] text-textMuted mb-0.5">{t('voiceCall:assistant')}</div>
                <div>{assistantText}</div>
              </div>
            )}
          </div>
        )}

        {live && <div className="text-xs text-textMuted text-center">{t('voiceCall:hint')}</div>}
      </div>
    </Modal>
  )
}
