/**
 * 页面切换反馈：路由模块加载与数据加载期间显示顶部进度条，并在超过 140 毫秒后显示加载提示。
 *
 * 使用 React Router 的 useNavigation。页面采用路由级 lazy 加载，模块解析计入导航
 * 加载阶段，因此 useNavigation 可以感知分包尚未返回的状态。旧页面在导航完成前保持
 * 可见，进度条与提示让等待过程有明确反馈。
 */
import { useEffect, useState } from 'react'
import { useNavigation } from 'react-router-dom'
import { Loader2 } from 'lucide-react'
import { useT } from '../i18n/I18nContext'

/** 加载提示的延迟：短于该时间的切换不显示浮层，避免闪烁。 */
const OVERLAY_DELAY_MS = 140

export default function NavigationFeedback() {
  const navigation = useNavigation()
  const t = useT()
  const pending = navigation.state !== 'idle'
  const [showOverlay, setShowOverlay] = useState(false)

  useEffect(() => {
    if (!pending) {
      setShowOverlay(false)
      return
    }
    const timer = window.setTimeout(() => setShowOverlay(true), OVERLAY_DELAY_MS)
    return () => window.clearTimeout(timer)
  }, [pending])

  if (!pending) return null
  return (
    <>
      <div
        className="nav-progress fixed top-0 left-0 right-0 z-toast h-0.5 overflow-hidden pointer-events-none"
        aria-hidden="true"
      >
        <div className="nav-progress-bar" />
      </div>
      {showOverlay && (
        <div
          role="status"
          aria-live="polite"
          className="fixed left-1/2 top-4 -translate-x-1/2 z-toast pointer-events-none"
        >
          <div className="flex items-center gap-2 rounded-full border border-border bg-surface/95 px-3 py-1.5 elev-lg text-xs text-textSecondary">
            <Loader2 size={13} className="animate-spin text-primary-500" />
            <span>{t('common:loading')}</span>
          </div>
        </div>
      )}
    </>
  )
}
