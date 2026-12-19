/**
 * 未读线、淡色残留线与未读距离提示的视觉组件。
 *
 * 未读线采用悬浮分界样式，不占布局高度：主线位于消息间隙中央，由两端渐隐的 1px 细线、
 * 固定文案与零高度绝对定位组成。主线只使用 opacity 动画；系统开启减少动态效果时取消动画。
 */
import { useT } from '../../i18n/I18nContext'

/** 主线位于目标消息顶部上方半个消息间距处，垂直居中。 */
export function UnreadLine({ gapPx, fading = false }: { gapPx: number; fading?: boolean }) {
  const t = useT()
  return (
    <div
      aria-hidden="true"
      className={`pointer-events-none absolute inset-x-0 z-10 -translate-y-1/2 select-none ${fading ? 'unread-line-leave' : 'unread-line-enter'}`}
      style={{ top: -gapPx / 2 }}
    >
      <div className="flex items-center gap-2.5">
        <span className="h-px flex-1 bg-gradient-to-r from-transparent to-rose-400/40" />
        <span className="shrink-0 text-2xs font-medium leading-none tracking-wide text-rose-400/90">
          {t('chat:unreadDivider')}
        </span>
        <span className="h-px flex-1 bg-gradient-to-l from-transparent to-rose-400/40" />
      </div>
    </div>
  )
}

/** 淡色残留线：提示上一次未读线的位置，无文字。 */
export function UnreadResidual({ gapPx }: { gapPx: number }) {
  return (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute inset-x-0 z-10 -translate-y-1/2"
      style={{ top: -gapPx / 2 }}
    >
      <span className="unread-residual-enter mx-auto block h-px w-12 rounded-full bg-rose-400/25" />
    </div>
  )
}
