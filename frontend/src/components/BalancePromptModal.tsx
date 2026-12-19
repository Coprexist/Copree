import { useState, useEffect } from 'react'
import { emit, on } from '../utils/events'
import { useNavigate } from 'react-router-dom'
import { X, AlertTriangle, Key } from 'lucide-react'
import { api } from '../api/client'
import { useT } from '../i18n/I18nContext'
import { Dialog } from './ui'
import { notifyFail } from '../utils/toast'

interface BalancePromptData {
  agent_id: number
  agent_name: string
  session_id: string
}

export function dispatchBalancePrompt(data: BalancePromptData) {
  emit('balance:prompt', data)
}

export default function BalancePromptModal() {
  const t = useT()
  const navigate = useNavigate()
  const [prompt, setPrompt] = useState<BalancePromptData | null>(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => on('balance:prompt', (data) => setPrompt(data)), [])

  const handleConfirm = async () => {
    if (!prompt) return
    setLoading(true)
    try {
      await api.post('/dm/continue-with-own-key', { session_id: prompt.session_id })
      navigate(`/chat/dm/${prompt.session_id}`)
    } catch (err: any) {
      notifyFail(err.message || '操作失败')
    } finally {
      setLoading(false)
      setPrompt(null)
    }
  }

  const handleCancel = () => {
    setPrompt(null)
  }

  if (!prompt) return null

  return (
    <Dialog onClose={handleCancel} layer="max" className="flex items-center justify-center">
      <div
        className="bg-elevated border border-border rounded-dialog p-6 w-full max-w-sm mx-4 elev-2xl  animate-fade-in"
        onClick={e => e.stopPropagation()}
      >
        <div className="flex items-start gap-3 mb-4">
          <div className="w-10 h-10 rounded-full bg-accent-500/10 flex items-center justify-center shrink-0">
            <AlertTriangle size={20} className="text-accent-400" />
          </div>
          <div className="flex-1 min-w-0">
            <h3 className="text-sm font-semibold text-textPrimary">{t('balance:title')}</h3>
            <p className="text-xs text-textSecondary mt-1">
              {t('balance:useOwnKeyPrompt').replace('{name}', prompt.agent_name)}
            </p>
          </div>
          <button onClick={handleCancel} className="icon-btn-sm text-textMuted shrink-0">
            <X size={16} />
          </button>
        </div>
        <div className="flex gap-2">
          <button
            onClick={handleCancel}
            className="btn btn-md btn-outline flex-1"
          >
            {t('balance:cancel')}
          </button>
          <button
            onClick={handleConfirm}
            disabled={loading}
            className="btn btn-md btn-primary flex-1 gap-2"
          >
            <Key size={14} />
            {loading ? '...' : t('balance:useOwnKey')}
          </button>
        </div>
      </div>
    </Dialog>
  )
}
