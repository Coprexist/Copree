import { useEffect, useState } from 'react'
import { AlertTriangle, CheckCircle2, Info, X } from 'lucide-react'
import IconButton from './IconButton'
import { useT } from '../../i18n/I18nContext'
import { toastStore, type ToastTone } from '../../utils/toast'

/**
 * 全局轻提示宿主（在 Layout 根部挂一次）
 *
 * 固定在 z-toast 层，展示队列中的提示。自动消失、去重与上限由 utils/toast.ts 处理。
 * 成功与失败复用 mint / rose 语义色，每条提示提供手动关闭入口。
 */
const TONE_CLASS: Record<ToastTone, string> = {
  info: 'border-border text-textPrimary',
  success: 'border-mint-400/40 text-textPrimary',
  error: 'border-rose-400/40 text-textPrimary',
}

function ToneIcon({ tone }: { tone: ToastTone }) {
  if (tone === 'success') return <CheckCircle2 size={16} className="text-mint-400 shrink-0" />
  if (tone === 'error') return <AlertTriangle size={16} className="text-rose-400 shrink-0" />
  return <Info size={16} className="text-accent-400 shrink-0" />
}

export default function ToastHost() {
  const t = useT()
  const [, force] = useState(0)
  useEffect(() => {
    const unsubscribe = toastStore.subscribe(() => force((n) => n + 1))
    return () => {
      unsubscribe()
      toastStore.dispose()
    }
  }, [])

  const items = toastStore.getItems()
  if (items.length === 0) return null

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed bottom-20 md:bottom-6 left-1/2 -translate-x-1/2 z-toast flex flex-col items-center gap-2 w-[calc(100vw-2rem)] max-w-sm pointer-events-none"
    >
      {items.map((item) => (
        <div
          key={item.id}
          role={item.tone === 'error' ? 'alert' : 'status'}
          className={`flex items-start gap-2 w-full px-3 py-2.5 rounded-card border bg-surface elev-lg pointer-events-auto ${TONE_CLASS[item.tone]}`}
        >
          <span className="mt-0.5"><ToneIcon tone={item.tone} /></span>
          <span className="flex-1 min-w-0 text-sm whitespace-pre-line break-words">{item.text}</span>
          <IconButton
            icon={<X size={14} />}
            label={t('common:close')}
            size="sm"
            onClick={() => toastStore.dismiss(item.id)}
            className="-mr-1 -mt-0.5 shrink-0"
          />
        </div>
      ))}
    </div>
  )
}
