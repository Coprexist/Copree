import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowLeft, BookOpen, ChevronLeft, ChevronRight, LifeBuoy } from 'lucide-react'
import { MANUAL_URL, ADMIN_MANUAL_URL } from '../../constants'
import { useT } from '../../i18n/I18nContext'
import { useResizableSidebar } from '../../hooks/useResizableSidebar'
import { useRailCollapsed } from '../../hooks/useRailCollapsed'
import { ContentColumn, UnderlineTabs } from '../../components/ui'
import { FeedbackHost, openFeedback } from '../../components/FeedbackDialog'
import ReleaseNotesDialog from '../../components/ReleaseNotesDialog'
import { useReleaseNotes } from '../../hooks/useReleaseNotes'
import { useAuth } from '../../context/AuthContext'
import { CONSOLE_WORKSPACES, findConsoleItem, workspaceOf } from './workspaces'
import { rememberTab } from './recentTabs'

/**
 * 控制台外壳 — 两级导航（上面工作区，左边该工作区的页面）。
 *
 * 为什么两级：管理工作项只会越来越多，一条 20 项的导航栏谁都扫不完。工作区是"大方向"，
 * 每个工作区的左边栏只有 2~6 项，一眼能看完；新增功能时只往对应工作区里加一行。
 *
 * 手机端不参与：仍然是"分组列表 → 详情"两步，交互和以前完全一样。
 *
 * 进 /admin 时应用侧边栏会收起（Layout 按路径判断），所以导航栏底部必须留一个「返回应用」出口。
 */
const RAIL_KEY = 'admin_rail_collapsed'

const railItemClass = (collapsed: boolean, active: boolean) =>
  'w-full flex items-center gap-2 py-1.5 text-sm transition-colors text-left ' +
  (collapsed ? 'justify-center px-0 ' : 'px-3 ') +
  (active
    ? 'bg-primary-500/10 text-primary-600 dark:text-primary-300 border-r-2 border-primary-400'
    : 'text-textSecondary hover:bg-elevated hover:text-textPrimary border-r-2 border-transparent')

export default function ConsolePage() {
  const t = useT()
  const { user } = useAuth()
  // 「更新说明」：进入管理台拉一次。接口只对管理员开放，普通用户不调用
  const { data: releaseNotes } = useReleaseNotes(user?.role === 'admin')
  const [releaseNotesOpen, setReleaseNotesOpen] = useState(false)
  const releaseNotesPrompted = useRef(false)
  const [searchParams, setSearchParams] = useSearchParams()
  const current = findConsoleItem(searchParams.get('tab'))
  const [activeKey, setActiveKey] = useState(current.key)
  const workspace = workspaceOf(activeKey)
  // 移动端的「列表 / 详情」不另存一份 state：它完全由 URL 里有没有 tab 决定。
  // 以前是 state + URL 两个来源，返回按钮只改 state、URL 还带着 tab，物理返回键与刷新就各走一套。
  const mobileView: 'list' | 'detail' = searchParams.get('tab') ? 'detail' : 'list'
  const [collapsed, toggleRail] = useRailCollapsed(RAIL_KEY)

  // 每个工作区记住上次看的那一页：切回来还是原来那页，不用重新找
  const lastVisited = useRef<Record<string, string>>({ [workspace.key]: current.key })
  const navigate = useNavigate()
  const sidebarRef = useRef<HTMLDivElement>(null)
  const desktopContentRef = useRef<HTMLDivElement>(null)
  const mobileDetailRef = useRef<HTMLDivElement>(null)
  const { sidebarWidth, handleResizeStart } = useResizableSidebar('admin_sidebar_width', sidebarRef)

  // URL 是页签的唯一入口：从别的页签点数字跳过来、浏览器前进/后退，都要跟着切
  useEffect(() => {
    const key = searchParams.get('tab')
    if (key && key !== activeKey) setActiveKey(findConsoleItem(key).key)
  }, [searchParams, activeKey])

  // 首页的「最近访问」靠这条记录：页签真正生效时记一次（左栏点、URL 进、首页跳都算）
  useEffect(() => { rememberTab(activeKey) }, [activeKey])

  // 更新说明的自动弹窗只在本次进入管理台时判断一次：关掉之后 data 还会变（markSeen 会清 pending），
  // 每变一次就重新判断的话，弹窗会自己弹回来
  useEffect(() => {
    if (releaseNotesPrompted.current || !releaseNotes) return
    releaseNotesPrompted.current = true
    // pending 由后端按版本比较算好；前端只补一个防御——这一版确实有说明才弹，空窗比不弹更糟
    if (releaseNotes.pending && releaseNotes.entries.some((entry) => entry.version === releaseNotes.current)) {
      setReleaseNotesOpen(true)
    }
  }, [releaseNotes])

  // 切页从顶部开始：滚动容器是复用的 DOM，不归零就会带着上一页的滚动位置（指示条看着像"串了"）
  useEffect(() => {
    desktopContentRef.current?.scrollTo({ top: 0 })
    mobileDetailRef.current?.scrollTo({ top: 0 })
  }, [activeKey])

  const activeItem = findConsoleItem(activeKey)
  const ActiveTab = activeItem.Component
  // 内容宽度档位由页签自己声明（workspaces.tsx）：表格铺满，表单居中收窄。
  // 档位表与拖条都只有 components/ui 那一份，这里不另写宽度值。
  const contentWidth = activeItem.width ?? 'wide'

  const openItem = (key: string) => {
    setActiveKey(key)
    lastVisited.current[workspaceOf(key).key] = key
    setSearchParams({ tab: key })
  }

  const openWorkspace = (key: string) => {
    const target = CONSOLE_WORKSPACES.find(w => w.key === key)
    if (!target) return
    openItem(lastVisited.current[key] || target.items[0].key)
  }

  return (
    <div className="h-full flex flex-col bg-canvas">
      {/* 头部：控制台标题 + 工作区页签（桌面端）+ 手册入口 */}
      <div className="top-bar px-4 md:px-6 h-14 shrink-0 flex items-center gap-2">
        {mobileView === 'detail' ? (
          <button onClick={() => setSearchParams({}, { replace: true })} className="icon-btn-sm md:hidden -ml-1 text-textSecondary" title={t('admin:backToList')}>
            <ArrowLeft size={20} />
          </button>
        ) : (
          <button onClick={() => navigate('/me')} className="icon-btn-sm md:hidden -ml-1 text-textSecondary" title={t('admin:backToMe')}>
            <ArrowLeft size={20} />
          </button>
        )}
        <h1 className="text-sm font-semibold text-textPrimary shrink-0">{t('admin:title')}</h1>

        <nav className="hidden md:block ml-3 min-w-0">
          <UnderlineTabs
            size="md"
            items={CONSOLE_WORKSPACES.map(w => ({
              key: w.key,
              label: t(w.labelKey),
              icon: <w.icon size={15} />,
            }))}
            value={workspace.key}
            onChange={openWorkspace}
          />
        </nav>

        <div className="ml-auto flex items-center gap-2 shrink-0">
          <Link to={MANUAL_URL} className="hidden sm:inline-flex items-center gap-1 text-xs text-textMuted hover:text-textPrimary transition-colors">
            <BookOpen size={13} /> {t('nav:manual')}
          </Link>
          <Link to={ADMIN_MANUAL_URL} className="hidden sm:inline-flex items-center gap-1 text-xs text-textMuted hover:text-textPrimary transition-colors">
            <BookOpen size={13} /> {t('nav:adminManual')}
          </Link>
          <span className="hidden sm:block w-px h-3 bg-border" aria-hidden />
          <button
            type="button"
            onClick={openFeedback}
            className="inline-flex items-center gap-1 text-xs text-textMuted hover:text-textPrimary transition-colors"
            title={t('admin:feedbackTitle')}
          >
            <LifeBuoy size={13} />
            <span className="hidden sm:inline">{t('admin:feedbackTitle')}</span>
          </button>
        </div>
      </div>

      {/* 桌面端：左边当前工作区的页面列表 + 右边内容 */}
      <div className="hidden md:flex flex-1 overflow-hidden">
        <div
          ref={sidebarRef}
          className="shrink-0 relative border-r border-border bg-surface flex flex-col min-h-0 overflow-hidden"
          style={{ width: collapsed ? 52 : sidebarWidth }}
        >
          {/* 滚动只发生在内层：外层 overflow-hidden 才不会让拖拽手柄的溢出变成横向滚动条
              （overflow-y-auto 会把 overflow-x 一起算成 auto，手柄原来挂在 -right-1.5 上） */}
          <div className="flex-1 min-h-0 overflow-y-auto overflow-x-hidden flex flex-col scroll-floor">
            {/* 顶部一行：回应用的出口 + 折叠开关。两者都是"外壳"级动作，各占一行太空，
                排在一起后列表能多显示一行，视觉上也正好一头一尾（左边离开、右边收放） */}
            <div className={'flex items-center border-b border-border shrink-0 mt-1 ' + (collapsed ? '' : 'pr-1.5')}>
              {/* ui-standard-ignore: 侧栏整行可点（返回应用），不是按钮形态 */}
              <button
                onClick={() => navigate('/chat')}
                title={t('admin:backToApp')}
                className={'flex-1 min-w-0 flex items-center gap-2 py-2 text-sm text-textSecondary hover:bg-elevated hover:text-textPrimary transition-colors ' +
                  (collapsed ? 'justify-center px-0' : 'px-3')}
              >
                <ArrowLeft size={16} className="shrink-0" />
                {!collapsed && <span className="truncate">{t('admin:backToApp')}</span>}
              </button>
              <button
                onClick={toggleRail}
                className="icon-btn-sm text-textMuted hover:text-textPrimary"
                title={collapsed ? t('admin:expandRail') : t('admin:collapseRail')}
              >
                {collapsed ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}
              </button>
            </div>

            {!collapsed && (
              <div className="px-3 h-7 font-medium text-2xs text-textMuted uppercase tracking-wider flex items-center shrink-0 mt-1">
                {t(workspace.labelKey)}
              </div>
            )}

            <div className="py-0.5">
              {workspace.items.map(item => (
                <button
                  key={item.key}
                  onClick={() => openItem(item.key)}
                  title={collapsed ? t(item.labelKey) : undefined}
                  className={railItemClass(collapsed, activeKey === item.key)}
                >
                  <item.icon size={16} className="shrink-0" />
                  {!collapsed && <span className="truncate">{t(item.labelKey)}</span>}
                </button>
              ))}
            </div>
          </div>

          {/* 拖拽手柄贴着侧栏右缘（在内部，不会被 overflow-hidden 裁掉，也不制造溢出） */}
          {!collapsed && (
            <div
              className="absolute top-0 right-0 w-1.5 h-full cursor-col-resize hover:bg-primary-400/30 active:bg-primary-400/50 transition-colors z-overlay content-width-handles"
              onMouseDown={handleResizeStart}
            />
          )}
        </div>

        {/* isolate：概览页那层"灯带余光"是 fixed + 负 z 的装饰层，要压在滚动容器背景之上、
            卡片之下；不隔离的话它会掉到外层 bg-canvas 底下，直接看不见 */}
        <div ref={desktopContentRef} className="isolate flex-1 overflow-y-auto overflow-x-hidden p-4 xl:p-6 min-w-0">
          <ContentColumn width={contentWidth}>
            <ActiveTab />
          </ContentColumn>
        </div>
      </div>

      {/* 移动端：分组列表（全部工作区平铺，和以前一模一样） */}
      <div className={'md:hidden isolate flex-1 overflow-y-auto p-4 pb-nav bg-canvas space-y-4 ' + (mobileView === 'list' ? '' : 'hidden')}>
          {CONSOLE_WORKSPACES.map(w => (
            <div key={w.key}>
              <div className="text-xs font-semibold text-textMuted uppercase tracking-wider px-1 mb-1.5">{t(w.labelKey)}</div>
              <div className="space-y-1">
                {w.items.map((item) => (
                  // ui-standard-ignore: 移动端整行可点列表项，不是按钮形态
                  <button
                    key={item.key}
                    onClick={() => openItem(item.key)}
                    className="w-full flex items-center gap-3 px-4 py-3 rounded-card hover:bg-elevated active:bg-border/50 transition-colors text-left"
                  >
                    <div className="w-9 h-9 rounded-control bg-primary-500/10 flex items-center justify-center shrink-0">
                      <item.icon size={18} className="text-primary-400" />
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="text-sm font-medium text-textPrimary">{t(item.labelKey)}</div>
                      <div className="text-xs text-textMuted mt-0.5">{t(item.descKey)}</div>
                    </div>
                    <ChevronRight size={16} className="text-textMuted shrink-0" />
                  </button>
                ))}
              </div>
            </div>
        ))}
      </div>

      {/* 移动端：详情内容区 */}
      <div ref={mobileDetailRef} className={'md:hidden flex-1 overflow-y-auto p-4 pb-nav bg-canvas ' + (mobileView === 'list' ? 'hidden' : '')}>
        <ContentColumn width={contentWidth}>
          <ActiveTab />
        </ContentColumn>
      </div>

      <FeedbackHost />

      {/* 更新说明：进入管理台时拉一次，pending 非空才弹。
          普通用户到不了这个页面（App.tsx 的 AdminGuard），但 enabled 仍按角色显式判断，
          保证这个管理员接口不会被无关页面顺手调走。 */}
      <ReleaseNotesDialog
        open={releaseNotesOpen}
        data={releaseNotes}
        onClose={() => setReleaseNotesOpen(false)}
        initialMode="current"
      />
    </div>
  )
}
