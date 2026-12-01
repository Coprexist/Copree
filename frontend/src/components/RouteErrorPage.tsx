import { useRouteError } from 'react-router-dom'
import { useT } from '../i18n/I18nContext'
import Button from './ui/Button'

/**
 * 路由级兜底错误页。
 *
 * 为什么需要它：React Router 默认的 errorElement 是一整页英文的
 * 「Unexpected Application Error!」——发版后旧页面请求已被替换的 chunk 时最常见，
 * 用户对着它只能猜。这里把「页面已更新，刷新一下」讲清楚，并给唯一正确的出路。
 */
export default function RouteErrorPage() {
  const t = useT()
  const error = useRouteError()
  const raw = typeof error === 'object' && error !== null && 'message' in error
    ? String((error as { message?: unknown }).message ?? '')
    : String(error ?? '')
  // 浏览器对「模块文件不存在」的措辞各版本不同，三种都要认
  const staleChunk = /dynamically imported module|Importing a module script failed|Loading chunk/i.test(raw)

  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-3 bg-canvas px-6 text-center">
      <p className="text-sm font-medium text-textPrimary">
        {staleChunk ? t('error:staleChunkTitle') : t('error:pageErrorTitle')}
      </p>
      <p className="max-w-md text-xs leading-relaxed text-textMuted">
        {staleChunk ? t('error:staleChunkHint') : t('error:pageErrorHint')}
      </p>
      <Button size="sm" onClick={() => window.location.reload()}>
        {t('error:reloadPage')}
      </Button>
    </div>
  )
}
