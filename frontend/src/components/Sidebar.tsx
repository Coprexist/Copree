import { useRef, useState, type CSSProperties } from 'react'
import { NavLink, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { Shield, LogOut, Menu, X, ChevronLeft, BookOpen, Settings, Library } from 'lucide-react'
import { MANUAL_URL } from '../constants'
import SearchOverlay from './SearchOverlay'
import { useT } from '../i18n/I18nContext'
import { mainNavItems, navLinkClass, navIconClass } from '../utils/navRegistry.tsx'
import { preloadPath } from '../utils/pageRegistry'
import { formatCredit } from '../utils/credit'
import { usePendingRequests } from '../hooks/usePendingRequests'
import { useAppVersion } from '../hooks/useAppVersion'
import { scrollFadeClass, useScrollEdges } from '../hooks/useScrollEdges'

export default function Sidebar({ mobile, onClose, translucent }: { mobile?: boolean; onClose?: () => void; translucent?: boolean }) {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [collapsed, setCollapsed] = useState(false)
  const [toolsOpen, setToolsOpen] = useState(false)
  // 导航区两端渐隐：滚到哪一端，哪一端就不淡出（见 hooks/useScrollEdges）。
  // 折叠/展开换的是另一个 nav 节点，所以把 collapsed 传进去重绑监听
  const navRef = useRef<HTMLElement | null>(null)
  const navEdges = useScrollEdges(navRef, [collapsed])
  const t = useT()
  const pendingRequests = usePendingRequests()
  const appVersion = useAppVersion()

  const handleLogout = () => {
    logout()
    navigate('/login')
  }

  return (
    <aside
      className={`${
        collapsed ? 'w-16 h-full' : mobile ? 'w-full h-full' : 'w-60 h-full'
      } ${translucent ? 'sidebar-surface-translucent' : 'sidebar-surface'} border-r border-border flex flex-col transition-all duration-200 shrink-0`}
    >
      {/* 头部 */}
      <div className="top-bar h-14 px-4 flex items-center justify-between shrink-0">
        {!collapsed && (
          <div className="flex min-w-0 items-center gap-2">
            <div className="w-6 h-6 shrink-0 rounded-control flex items-center justify-center elev-sm overflow-hidden">
              <img src="/brand/coprexist-icon.svg" alt="Copree" className="w-full h-full object-contain" />
            </div>
            {/* 品牌名与版本号纵向对齐：并排时版本号一长就被挤到下一行，换行位置还随版本号变，
                两行看起来就没对齐。这里固定成两行、左边缘对齐，超长截断。 */}
            <div className="flex min-w-0 flex-col">
              <span className="text-base font-bold leading-tight text-textPrimary tracking-tight">Copree</span>
              {appVersion && (
                <span className="truncate text-[10px] font-medium leading-tight tabular-nums text-textMuted">
                  v{appVersion}
                </span>
              )}
            </div>
          </div>
        )}
        {mobile ? (
          <button
            onClick={onClose}
            className="icon-btn-sm text-textMuted ml-auto"
          >
            <X size={20} />
          </button>
        ) : (
          <button
            onClick={() => setCollapsed(!collapsed)}
            className="icon-btn icon-btn-sm"
            aria-label={collapsed ? t('sidebar:expand') : t('sidebar:collapse')}
            title={collapsed ? t('sidebar:expand') : t('sidebar:collapse')}
          >
            {collapsed ? <Menu size={16} /> : <ChevronLeft size={16} />}
          </button>
        )}
      </div>

      {/* 搜索框 */}
      {!collapsed && (
        <div className="px-3 py-2 border-b border-border">
          <SearchOverlay />
        </div>
      )}

      {/* 用户信息 */}
      {!collapsed && user && (
        <div className="px-4 py-2.5 border-b border-border flex items-center justify-between">
          <div className="min-w-0">
            <p className="text-sm font-medium text-textPrimary truncate">{user.username}</p>
            <p className="text-xs text-textMuted">
              {user.role === 'admin' ? (
                <span className="text-accent-400">{t('sidebar:adminPanel')}</span>
              ) : (
                <span>{t('sidebar:quota') + ' ' + (user.ai_quota ?? 0) + ' · ' + t('sidebar:balance') + ' ' + formatCredit((user as any).total_effective ?? (user as any).api_credit ?? 0)}</span>
              )}
            </p>
          </div>
        </div>
      )}

      {/* 主导航 — 展开模式
          导航区自己滚：高度不够时（小屏 / 菜单项多 / 管理面板那几项）不能让下面的
          「小工具」「退出」被挤到屏幕外——主内容滚、页脚固定，是侧边栏的常规做法 */}
      {!collapsed && (
        <nav
          ref={navRef}
          // 渐隐给到 40px：22px 只够吃掉半行，赶上菜单项之间那道留白就完全看不出来。
          // 两端同时需要时用 scroll-fade-both——mask 是单条属性，两个类叠加只会后者覆盖前者
          style={{ '--scroll-fade': '40px' } as CSSProperties}
          className={`flex-1 py-3 space-y-0.5 overflow-y-auto ${scrollFadeClass(navEdges)}`}
        >
          {mainNavItems.filter(item => !item.hidden).map((item) => (
            <NavLink
              key={item.path}
              to={item.path}
              end={!item.matchSubPaths}
              onClick={() => { onClose?.() }}
              onMouseEnter={() => preloadPath(item.path)}
              onFocus={() => preloadPath(item.path)}
              className={navLinkClass}
            >
              <item.icon size={18} />
              <span>{t(item.i18nKey)}</span>
              {item.path === '/list' && pendingRequests > 0 && (
                <span className="ml-auto w-2 h-2 rounded-full bg-rose-500" />
              )}
            </NavLink>
          ))}

          <NavLink
            to="/settings"
            onClick={() => { onClose?.() }}
            onMouseEnter={() => preloadPath('/settings')}
            onFocus={() => preloadPath('/settings')}
            className={navLinkClass}
          >
            <Settings size={18} />
            <span>{t('nav:settings')}</span>
          </NavLink>

          {user?.role === 'admin' && (
            <NavLink
              to="/admin"
              onClick={() => { onClose?.() }}
              onMouseEnter={() => preloadPath('/admin')}
              onFocus={() => preloadPath('/admin')}
              className={navLinkClass}
            >
              <Shield size={18} />
              <span>{t('nav:admin')}</span>
            </NavLink>
          )}

          <NavLink
            to={MANUAL_URL}
            onClick={() => { onClose?.() }}
            className={navLinkClass}
          >
            <BookOpen size={18} />
            <span>{t('nav:manual')}</span>
          </NavLink>
        </nav>
      )}

      {/* 主导航 — 折叠模式 */}
      {collapsed && (
        <nav className="flex-1 py-3 space-y-0.5 flex flex-col items-center">
          {mainNavItems.filter(item => !item.hidden).map((item) => (
            <NavLink
              key={item.path}
              to={item.path}
              end={!item.matchSubPaths}
              onClick={() => { onClose?.() }}
              className={navIconClass}
              title={t(item.i18nKey)}
            >
              <span className="relative">
                <item.icon size={18} />
                {item.path === '/list' && pendingRequests > 0 && (
                  <span className="absolute -top-1 -right-1.5 w-2 h-2 rounded-full bg-rose-500" />
                )}
              </span>
            </NavLink>
          ))}
          {/* 设置：展开态有这一条，折叠态早先漏了——两项必须一起改 */}
          <NavLink
            to="/settings"
            onClick={() => { onClose?.() }}
            className={navIconClass}
            title={t('nav:settings')}
          >
            <Settings size={18} />
          </NavLink>

          {user?.role === 'admin' && (
            <NavLink
              to="/admin"
              onClick={() => { onClose?.() }}
              className={navIconClass}
              title={t('sidebar:adminPanel')}
            >
              <Shield size={18} />
            </NavLink>
          )}
          <NavLink
            to={MANUAL_URL}
            onClick={() => { onClose?.() }}
            className={navIconClass}
            title={t('sidebar:usageManual')}
          >
            <BookOpen size={18} />
          </NavLink>
        </nav>
      )}

      {/* 小工具（三根杠菜单） */}
      <div className="p-2 shrink-0 relative">
        {/* ui-standard-ignore: 与上方 NavLink 导航行同一套外观（整行可点），不是按钮形态 */}
        <button
          onClick={() => setToolsOpen(!toolsOpen)}
          className={`flex items-center rounded-card text-textSecondary hover:text-textPrimary hover:bg-listHover transition-all duration-200 text-sm ${
            collapsed ? 'justify-center w-10 h-10' : 'gap-3 w-full px-3 py-2.5'
          }`}
          title={t('sidebar:tools')}
        >
          <Menu size={18} />
          {!collapsed && <span>{t('sidebar:tools')}</span>}
        </button>
        {toolsOpen && (
          <>
            <div className="fixed inset-0 z-drawer" onClick={() => setToolsOpen(false)} />
            <div
              className={`absolute bottom-full mb-2 z-modal w-44 rounded-card border border-border bg-surface elev-2xl py-1.5 ${collapsed ? 'left-0' : 'left-2'}`}
            >
              {/* ui-standard-ignore: 浮层菜单行（整行可点），不是按钮形态 */}
              <button
                onClick={() => { setToolsOpen(false); navigate('/study') }}
                className="w-full flex items-center gap-3 px-3 py-2 text-sm text-textSecondary hover:text-textPrimary hover:bg-listHover transition-colors"
              >
                <Library size={16} strokeWidth={2} />
                <span>{t('sidebar:studyRoom')}</span>
              </button>
            </div>
          </>
        )}
      </div>

      {/* 退出 */}
      <div className="p-2 border-t border-border shrink-0">
        {/* ui-standard-ignore: 与上方 NavLink 导航行同一套外观（整行可点），不是按钮形态 */}
        <button
          onClick={handleLogout}
          className={`flex items-center rounded-card text-textSecondary hover:text-rose-400 hover:bg-rose-500/10 transition-all duration-200 text-sm ${
            collapsed ? 'justify-center w-10 h-10' : 'gap-3 w-full px-3 py-2.5'
          }`}
          title={collapsed ? t('sidebar:logout') : undefined}
        >
          <LogOut size={18} />
          {!collapsed && <span>{t('sidebar:logout')}</span>}
        </button>
      </div>
    </aside>
  )
}
