/**
 * 首屏或资源加载失败的统一占位。
 *
 * 页面加载失败须显示失败态与重试入口，不得用空态或持续加载态代替。
 * 重试动作由调用方提供，标题与按钮文案统一走这里。
 */
import { AlertTriangle } from 'lucide-react'
import EmptyState from './EmptyState'
import { useT } from '../../i18n/I18nContext'

export default function LoadFailure({ onRetry }: { onRetry: () => void }) {
  const t = useT()
  return (
    <EmptyState
      icon={AlertTriangle}
      title={t('common:loadFailed')}
      action={{ label: t('common:retry'), onClick: onRetry }}
    />
  )
}
