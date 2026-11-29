import { useLocation, useOutletContext } from 'react-router-dom'
import { Menu } from 'lucide-react'
import IconButton from './IconButton'
import { useT } from '../../i18n/I18nContext'

/**
 * 手机端的全局菜单入口（☰）：打开侧栏抽屉。
 *
 * 全站只有这一个实现：页面头（PageShell 自动注入）、AI 页、列表页都挂它，
 * 不再各写一个 <button> + <Menu/>——尺寸、层级、显隐条件才会一致。
 *
 * - 桌面端侧栏常驻，所以按钮 md:hidden
 * - 控制台（/admin）有一套自己的可折叠导航，不再叠一个全局菜单
 * - 拿不到 openDrawer（比如不在 Layout 的 Outlet 里）时干脆不渲染
 */
export default function MobileMenuButton() {
  const ctx = useOutletContext<{ openDrawer?: () => void } | null>()
  const { pathname } = useLocation()
  const t = useT()
  if (!ctx?.openDrawer || pathname.startsWith('/admin')) return null
  return (
    <IconButton
      size="sm"
      icon={<Menu size={18} />}
      label={t('common:menu')}
      onClick={ctx.openDrawer}
      className="md:hidden -ml-1"
    />
  )
}
