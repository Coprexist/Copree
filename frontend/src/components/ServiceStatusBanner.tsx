/**
 * 服务可用性状态条 —— 后端不可达或降级时的非模态提示。
 *
 * 状态来自 utils/serviceStatus：API 客户端上报失败与成功，连续失败不重置显示等待或
 * 探测退避，任一成功响应立即收起；未恢复时按退避探测 /health。样式使用主题语义色，
 * 顶部居中显示且不遮挡页面操作。
 *
 * 触发来源：
 *   - api/client.ts 请求抛错，或收到 503 + code=SERVICE_UNAVAILABLE（边缘代理兜底）；
 *   - 503 + code=DEGRADED：后端可达、依赖未就绪。
 */
import { AlertTriangle, WifiOff } from 'lucide-react'
import { useT } from '../i18n/I18nContext'
import { useServiceStatus } from '../hooks/useServiceStatus'

export default function ServiceStatusBanner() {
  const t = useT()
  const { issue, visible } = useServiceStatus()
  if (!visible || !issue) return null
  const degraded = issue === 'degraded'
  const Icon = degraded ? AlertTriangle : WifiOff
  return (
    <div
      role="status"
      aria-live="polite"
      className="pointer-events-none fixed inset-x-0 top-3 z-toast flex justify-center px-3"
    >
      <div className="flex max-w-[calc(100vw-1.5rem)] items-center gap-2 rounded-full border border-border bg-surface/95 px-3.5 py-1.5 text-xs font-medium text-textPrimary elev-lg  backdrop-blur">
        <Icon size={14} className="shrink-0 text-accent-400" aria-hidden="true" />
        <span className="truncate">
          {t(degraded ? 'common:serviceDegraded' : 'common:serviceUnavailable')}
        </span>
      </div>
    </div>
  )
}
