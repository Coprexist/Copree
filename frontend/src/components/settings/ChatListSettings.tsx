/**
 * 会话列表设置：会话列表的显示方式与展开方式。
 *
 * 与聊天页共用同一份 localStorage，修改后立即生效。
 */
import { useT } from '../../i18n/I18nContext'
import { useChatSidebarPrefs } from '../../hooks/useChatSidebarLayout'

const VISIBILITY_OPTIONS = [
  { value: 'auto', labelKey: 'settings:sidebarAuto', descKey: 'settings:sidebarAutoDesc' },
  { value: 'always', labelKey: 'settings:sidebarAlways', descKey: 'settings:sidebarAlwaysDesc' },
  { value: 'never', labelKey: 'settings:sidebarNever', descKey: 'settings:sidebarNeverDesc' },
] as const

const EXPAND_OPTIONS = [
  { value: 'auto', labelKey: 'settings:sidebarExpandAuto', descKey: 'settings:sidebarExpandAutoDesc' },
  { value: 'overlay', labelKey: 'settings:sidebarExpandOverlay', descKey: 'settings:sidebarExpandOverlayDesc' },
  { value: 'push', labelKey: 'settings:sidebarExpandPush', descKey: 'settings:sidebarExpandPushDesc' },
] as const

export default function ChatListSettings() {
  const t = useT()
  const { visibility, expand, setVisibility, setExpand } = useChatSidebarPrefs()

  return (
    <section className="pt-5 border-t border-border">
      <h3 className="text-sm font-semibold text-textPrimary">{t('settings:chatListTitle')}</h3>
      <p className="text-2xs text-textMuted mt-0.5 mb-3">{t('settings:chatListDesc')}</p>

      <p className="text-2xs text-textMuted mb-1.5">{t('settings:chatListShow')}</p>
      <div className="flex flex-col gap-3 sm:flex-row">
        {VISIBILITY_OPTIONS.map((o) => (
          // ui-standard-ignore: 会话列表显示方式为整卡可选的单选卡片，不是按钮形态
          <button
            key={o.value}
            type="button"
            aria-pressed={visibility === o.value}
            onClick={() => setVisibility(o.value)}
            className={`flex-1 px-4 py-3 rounded-card border text-sm font-medium transition-all text-left ${
              visibility === o.value
                ? 'border-primary-500 bg-primary-500/10 text-primary-400'
                : 'border-border bg-canvas text-textSecondary hover:border-primary-500/30'
            }`}
          >
            <div className="font-medium">{t(o.labelKey)}</div>
            <div className="text-3xs mt-0.5 opacity-70">{t(o.descKey)}</div>
          </button>
        ))}
      </div>

      <p className="text-2xs text-textMuted mt-4 mb-1.5">{t('settings:chatListExpand')}</p>
      <div className="flex flex-col gap-3 sm:flex-row">
        {EXPAND_OPTIONS.map((o) => (
          // ui-standard-ignore: 会话列表展开方式为整卡可选的单选卡片，不是按钮形态
          <button
            key={o.value}
            type="button"
            aria-pressed={expand === o.value}
            onClick={() => setExpand(o.value)}
            className={`flex-1 px-4 py-3 rounded-card border text-sm font-medium transition-all text-left ${
              expand === o.value
                ? 'border-primary-500 bg-primary-500/10 text-primary-400'
                : 'border-border bg-canvas text-textSecondary hover:border-primary-500/30'
            }`}
          >
            <div className="font-medium">{t(o.labelKey)}</div>
            <div className="text-3xs mt-0.5 opacity-70">{t(o.descKey)}</div>
          </button>
        ))}
      </div>
    </section>
  )
}
