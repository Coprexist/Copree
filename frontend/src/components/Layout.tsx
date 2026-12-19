import { useState, useEffect, Suspense, useMemo } from 'react'
import { emit, on } from '../utils/events'
import { Outlet, useLocation } from 'react-router-dom'
import Sidebar from './Sidebar'
import MobileNav from './MobileNav'
import MobileScrollbar from './MobileScrollbar'
import BalancePromptModal from './BalancePromptModal'
import { useDesktopNotification } from '../hooks/useDesktopNotification'
import { useNotificationSocket } from '../hooks/useNotificationSocket'
import NotificationToasts from './NotificationToasts'
import NavigationFeedback from './NavigationFeedback'
import { Wrench, X } from 'lucide-react'
import { showsBottomNav, scrollsInMain } from '../utils/pageRegistry'
import { isEmbedded } from '../embed/bridge'
import { useAuth } from '../context/AuthContext'
import { useAppearance } from '../context/AppearanceContext'
import { useTheme } from '../context/ThemeContext'
import { effectiveStylePlugin } from '../utils/appearance/types'
import { computePageVars } from '../utils/appearance/apply'
import { pageIdFromPath } from '../utils/appearance/pages'
import UpdateBanner from './UpdateBanner'
import AdminReleaseNotesPrompt from './AdminReleaseNotesPrompt'
import { Dialog, PromptHost, ToastHost } from './ui'

/** 嵌入模式（?embed=1）：隐藏本应用侧边栏/移动导航，只渲染对话内容，由宿主提供导航与外壳 */
const EMBED = isEmbedded()

export default function Layout() {
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [maintenance, setMaintenance] = useState(false)
  const [hardText, setHardText] = useState({ title: '正在更新', body: '服务器正在更新，稍等一下就好~', color: '#f59e0b', textColor: '#ffffff', image: '', style: 'popup' })
  const [softMaintenance, setSoftMaintenance] = useState(false)
  const [softText, setSoftText] = useState('服务器正在调整，功能可能偶尔不稳定')
  const [softColor, setSoftColor] = useState('#f59e0b')
  const [softTextColor, setSoftTextColor] = useState('#ffffff')
  const [softStyle, setSoftStyle] = useState('banner')
  const [softOnce, setSoftOnce] = useState(false)
  const [imgError, setImgError] = useState(false)
  const location = useLocation()
  const { user } = useAuth()
  const { plugins: appearancePlugins } = useAppearance()
  const { theme: uiTheme } = useTheme()
  // 页面级主题：页面标识写入 [data-page]，页面覆盖变量写到同一节点；theme.css 据此限定页面。
  const pageId = pageIdFromPath(location.pathname)
  const activeStyle = effectiveStylePlugin(appearancePlugins)?.style ?? null
  const pageVars = useMemo(() => computePageVars(pageId, uiTheme, activeStyle), [pageId, uiTheme, activeStyle])

  // 告诉过场「主界面画好了」：紫幕上的「正在载入……」据此收尾（见 EnterTransition）。
  // 等两帧：第一帧 React 提交完 DOM，第二帧浏览器真的画出来了。
  // 过场那边不会一收到就切——它还要等自己那句文案读完，这里只负责报事实。
  useEffect(() => {
    let a = 0
    let b = 0
    a = requestAnimationFrame(() => {
      b = requestAnimationFrame(() => {
        emit('app:ready')
        // 不是聊天页就没有「首屏数据」可等（新用户会被送去 /setup、控制台也有自己的壳），
        // 立刻放行——否则紫幕要白等到 4 秒的兜底
        if (!/^\/chat(\/|$)/.test(location.pathname)) {
          emit('app:data-ready')
        }
      })
    })
    return () => {
      cancelAnimationFrame(a)
      cancelAnimationFrame(b)
    }
  }, [])

  // 魔视界：首屏渲染完成后恢复 CSS 滤镜
  useEffect(() => {
    const fetchMsg = async () => {
      try {
        const res = await fetch('/api/maintenance-msg')
        const d = await res.json()
        // 契约见 backend/app/schemas/maintenance.py：hard / soft 两个布尔 + msg 展示文案。
        // 以前这里按 d.hard_title 直接读，而接口只返回 {msg, hard}——自定义文案与软维护
        // 在刷新后全部失效。形状以契约为准，不凭记忆读。
        const msg = d?.msg || {}
        if (d?.hard) {
          localStorage.setItem('_maint_detected', '1')
          localStorage.setItem('_maint_hard_visible', '1')
          applyHardData(msg)
          // 用户本会话已手动关闭过硬维护弹窗 → 不再自动弹出（轮询不再强制显示）
          if (!sessionStorage.getItem('maint_hard_dismissed')) setMaintenance(true)
          setImgError(false)
        } else if (d?.soft) {
          setSoftMaintenance(true)
          localStorage.setItem('_maint_detected', '1')
          applySoftData(msg)
        } else {
          // 维护已结束
          localStorage.removeItem('_maint_hard_visible')
          localStorage.removeItem('_maint_detected')
          setMaintenance(false); setSoftMaintenance(false)
        }
      } catch {
        // 后端不可达时这里拿不到权威状态，由 ServiceStatusBanner 的检测条接管提示；
        // 维护弹窗保持上一次已知状态，不在网络抖动时误关。
      }
    }
    const applyHardData = (m: any) => {
      const txt = { title: m.hard_title||'服务维护中', body: m.hard_body||'服务器正在更新维护。页面会在服务恢复后自动刷新。', color: m.hard_color||'#f59e0b', textColor: m.hard_text_color||'#ffffff', image: m.hard_image||'', style: m.hard_style||'popup' }
      setHardText(txt)
      localStorage.setItem('maintenance_msg', JSON.stringify(txt))
      if (m.soft_text) { setSoftText(m.soft_text); localStorage.setItem('maintenance_soft', m.soft_text) }
      if (m.soft_color) { setSoftColor(m.soft_color); localStorage.setItem('maintenance_soft_color', m.soft_color) }
      if (m.soft_text_color) { setSoftTextColor(m.soft_text_color); localStorage.setItem('maintenance_soft_text_color', m.soft_text_color) }
      if (m.soft_style) { setSoftStyle(m.soft_style) }
      setSoftOnce(!!m.soft_once)
    }
    const applySoftData = (d: any) => {
      if (d.soft_text) { setSoftText(d.soft_text); localStorage.setItem('maintenance_soft', d.soft_text) }
      if (d.soft_color) { setSoftColor(d.soft_color); localStorage.setItem('maintenance_soft_color', d.soft_color) }
      if (d.soft_text_color) { setSoftTextColor(d.soft_text_color); localStorage.setItem('maintenance_soft_text_color', d.soft_text_color) }
      if (d.soft_style) { setSoftStyle(d.soft_style) }
      setSoftOnce(!!d.soft_once)
      if (d.hard_title) setHardText({ title: d.hard_title, body: d.hard_body||'', color: d.hard_color||'#f59e0b', textColor: d.hard_text_color||'#ffffff', image: d.hard_image||'', style: d.hard_style||'popup' })
    }
    const h1 = async (detail?: { msg?: any; detail?: string }) => {
      localStorage.setItem('_maint_hard_visible', '1')
      setImgError(false)
      // 优先用事件带的数据（含全量 msg），其次读 API
      const m = detail?.msg
      if (m?.hard_title) {
        applyHardData(m)
      } else if (detail?.detail) {
        setHardText({ title: '服务器维护中', body: detail.detail, color: '#f59e0b', textColor: '#ffffff', image: '', style: 'popup' })
      } else await fetchMsg()
      // 用户本会话已手动关闭 → 不强制弹出（503 持续触发时不再打扰）
      if (!sessionStorage.getItem('maint_hard_dismissed')) setMaintenance(true)
    }
    const h2 = async () => {
      // 软维护头出现 → 显示提示（文案由挂载 fetch / 30s 轮询 / WS 广播更新）
      setSoftMaintenance(true)
    }
    const hClear = () => {
      localStorage.removeItem('_maint_hard_visible')
      localStorage.removeItem('_maint_detected')
      setMaintenance(false); setSoftMaintenance(false)
    }
    const hWs = (payload: { mode: string; msg?: any }) => {
      const { mode, msg } = payload
      if (mode === 'hard') {
        // 管理员重新开启硬维护 → 强制重新显示（即使本会话曾手动关闭）
        sessionStorage.removeItem('maint_hard_dismissed')
        void h1({ msg })
      }
      else if (mode === 'soft') {
        // 管理员重新开启软维护 → 清除"本会话已忽略"标记，让提示重新出现
        sessionStorage.removeItem('maint_soft_dismissed')
        if (msg) applySoftData(msg)
        setSoftMaintenance(true)
      }
      else if (mode === 'none') hClear()
    }
    const hSaved = () => {
      // 管理员保存维护文案后：立即刷新权威状态，改完马上能看到（不等 30s 轮询）
      fetchMsg()
    }
    const offs = [
      on('maintenance:hard', (payload) => { void h1(payload) }),
      on('maintenance:soft', h2),
      on('maintenance:cleared', hClear),
      on('maintenance:ws', hWs),
      on('maintenance:saved', hSaved),
    ]
    // 权威状态轮询：修复刷新不恢复 / 非聊天页收不到 WS 广播的问题
    fetchMsg()
    const poll = setInterval(fetchMsg, 30_000)
    return () => {
      clearInterval(poll)
      offs.forEach((off) => off())
    }
  }, [])

  // 桌面通知：标签页标题未读计数 + 任务栏闪烁（所有页面生效）
  useDesktopNotification()

  // 站内弹窗：常驻通知连接收群/私聊消息、审批结果与系统通知（与系统通知分工：后台归系统通知）
  const notifications = useNotificationSocket()

  // 悬浮底部导航是否出现：判定在 pageRegistry（聊天详情、世界视界、DSH 插件对话页、
  // 控制台、创建向导这些页面底部自带输入框/操作条/导航，胶囊压上去挡的就是它们）
  const hideNav = !showsBottomNav(location.pathname)

  // 沉浸界面（世界视界）：隐藏侧边栏，全屏沉浸
  const isWorldView = /^\/world-view\//.test(location.pathname)
  // 页面级专注模式（?focus=1，如群视界设计页的「对话布满网页」）：页面请求收起应用侧边栏，
  // 把整页宽度让给内容。用查询参数而不是全局状态：刷新/后退都能还原
  const pageFocus = new URLSearchParams(location.search).get('focus') === '1'
  // 控制台（/admin）：收起应用侧边栏，整页宽度让给管理界面——控制台自己带导航栏
  const isConsole = /^\/admin(\/|$)/.test(location.pathname)
  const hideSidebar = isWorldView || pageFocus || isConsole

  // 沉浸界面：悬浮图标切换侧边栏（覆盖式，不挤压世界画面）
  const [sidebarOverlay, setSidebarOverlay] = useState(false)
  const [floatingIconHidden, setFloatingIconHidden] = useState(false)
  useEffect(() => { setSidebarOverlay(false); setFloatingIconHidden(false); setDrawerOpen(false) }, [location.pathname])

  // 世界代码 → 宿主 UI 桥（window.WorldUI，postMessage）：控制侧边栏/悬浮图标
  useEffect(() => {
    const onMsg = (e: MessageEvent) => {
      const d = e.data
      if (!d || d.type !== 'world_ui' || !d.action) return
      switch (d.action) {
        case 'toggle_sidebar': setSidebarOverlay((v) => !v); break
        case 'show_sidebar': setSidebarOverlay(true); break
        case 'hide_sidebar': setSidebarOverlay(false); break
        case 'hide_floating_icon': setFloatingIconHidden(true); break
        case 'show_floating_icon': setFloatingIconHidden(false); break
      }
    }
    window.addEventListener('message', onMsg)
    return () => window.removeEventListener('message', onMsg)
  }, [])

  return (
    <div className="app-shell flex h-dvh overflow-hidden bg-canvas" data-page={pageId ?? undefined} style={pageVars}>
      {/* 主题场景层：主题 CSS 将 .theme-scene 设为 display: block 后绘制背景与装饰。
          默认不显示，经典主题下不产生背景绘制。 */}
      <div className="theme-scene" aria-hidden="true">
        <div className="theme-scene-layer" />
        <div className="theme-scene-layer" />
        <div className="theme-scene-layer" />
      </div>
      <NavigationFeedback />
      {/* ── 桌面端侧栏（沉浸界面默认收起；嵌入模式不渲染） ── */}
      {!EMBED && !hideSidebar && (
        <div className="hidden md:block shrink-0">
          <Sidebar />
        </div>
      )}

      {/* ── 沉浸界面：侧边栏悬浮开关（世界代码可经 WorldUI 隐藏；嵌入模式不渲染） ── */}
      {!EMBED && isWorldView && !floatingIconHidden && (
        sidebarOverlay ? (
          <>
            {/* 点击外部关闭 */}
            <div className="fixed inset-0 z-overlay" onClick={() => setSidebarOverlay(false)} />
            {/* 覆盖式侧边栏：flex 容器宽度跟随侧边栏（含其内部折叠），收起标签固定在右缘 */}
            <div className="fixed inset-y-0 left-0 z-drawer flex">
              <div className="h-full elev-2xl border-r border-border">
                <Sidebar translucent onClose={() => setSidebarOverlay(false)} />
              </div>
              <button
                onClick={() => setSidebarOverlay(false)}
                className="h-full w-5 flex items-center justify-center bg-surface/70 border-r border-border text-textMuted hover:text-textPrimary transition-colors"
                title="收起侧边栏"
              >
                «
              </button>
            </div>
          </>
        ) : (
          // ui-standard-ignore: 贴边竖条把手（侧边栏展开），不是按钮形态
          <button
            onClick={() => setSidebarOverlay(true)}
            className="fixed left-0 top-1/2 -translate-y-1/2 z-modal flex items-center px-1 py-6 rounded-r-xl bg-surface border border-l-0 border-border text-textMuted hover:text-textPrimary hover:bg-elevated elev-lg transition-colors"
            title="显示侧边栏"
          >
            »
          </button>
        )
      )}

      {/* ── 移动端抽屉遮罩（嵌入模式不渲染） ── */}
      {!EMBED && drawerOpen && (
        <div
          className="md:hidden fixed inset-0 z-drawer bg-black/60 transition-opacity"
          onClick={() => setDrawerOpen(false)}
        />
      )}

      {/* ── 移动端抽屉（嵌入模式不渲染） ── */}
      {/* 关闭时卸载内部 Sidebar 并隐藏容器：搜索框的非空查询与清除按钮不留在 DOM 中 */}
      {!EMBED && (
      <div
        aria-hidden={!drawerOpen}
        className={`md:hidden fixed inset-y-0 left-0 z-modal w-72 transform transition-transform duration-250 ${
          drawerOpen ? 'translate-x-0' : '-translate-x-full invisible'
        }`}
      >
        {drawerOpen && <Sidebar mobile onClose={() => setDrawerOpen(false)} />}
      </div>
      )}

      {/* ── 主内容区 ── */}
      {/* 聊天详情页（hideNav）内部自己管理滚动（消息列表 flex-1 overflow-y-auto），main 不滚动，
          避免任何 scrollIntoView 连带滚动 main 把标题栏滚出视口；其他页面保持 overflow-y-auto */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* 桌面安装版有新版本时贴在内容区顶部（网页版用户看不到——升级是管理员的事，
            网页版管理员去「管理面板 → 通用」看完整卡片） */}
        {!EMBED && <UpdateBanner enabled={user?.role === 'admin'} />}
        {/* 管理员更新说明：登录后自动弹一次，不要求先点进管理台 */}
        {!EMBED && <AdminReleaseNotesPrompt enabled={user?.role === 'admin'} />}
        {/* pb-nav = 悬浮胶囊占的高度（见 index.css）：内容照常从胶囊下面穿过，滚到底时
            最后一条停在胶囊上沿。只有内容真在 main 里滚的页面才挂（见 scrollsInMain）；
            页面自带滚动容器的，余量归它自己，main 再挂一段就只会把内容盒压矮。 */}
        <main className={`app-main flex-1 min-h-0 min-w-0 bg-canvas ${hideNav ? 'overflow-hidden' : `overflow-y-auto ${scrollsInMain(location.pathname) ? 'pb-nav' : ''}`}`}>
          <Suspense fallback={
            <div className="flex items-center justify-center h-64">
              <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-500" />
            </div>
          }>
            <Outlet context={{ openDrawer: () => setDrawerOpen(true), closeDrawer: () => setDrawerOpen(false) }} />
          </Suspense>
        </main>
      </div>

      {/* ── 移动端底部导航（聊天详情页隐藏；嵌入模式不渲染） ── */}
      {!EMBED && !hideNav && <MobileNav closeDrawer={() => setDrawerOpen(false)} />}
      {/* 手机端滚动指示：轨道止于导航上沿，内容照旧从导航下穿过 */}
      {!EMBED && !hideNav && <MobileScrollbar />}

      {/* ── 全局弹窗 ── */}
      <BalancePromptModal />

      {/* 全局轻提示与输入弹窗 */}
      <ToastHost />
      <PromptHost />

      {/* 站内新消息弹窗（右下角浮层） */}
      <NotificationToasts items={notifications.items} onDismiss={notifications.dismiss} />

      {/* 软维护——顶栏 */}
      {softMaintenance && !(softOnce && sessionStorage.getItem('maint_soft_done')) && softStyle === 'banner' && (
        <div className="fixed top-0 left-0 right-0 z-toast text-xs text-center py-2 px-4 font-medium flex items-center justify-center gap-2" style={{ backgroundColor: softColor, color: softTextColor }}>
          <span>{softText}</span>
          {/* ui-standard-ignore: 维护横幅的关闭钮（底色跟随横幅内联配色），不是独立按钮形态 */}
          <button onClick={() => { setSoftMaintenance(false); if (softOnce) sessionStorage.setItem('maint_soft_done', '1') }}
            className="shrink-0 px-2 py-0.5 rounded text-3xs opacity-80 hover:opacity-100 transition-opacity" style={{ backgroundColor: 'rgba(0,0,0,0.15)' }}><X size={12} /></button>
        </div>
      )}
      {/* 软维护——弹窗（关闭后本会话不再弹，除非管理员重新开启） */}
      {softMaintenance && !(softOnce && sessionStorage.getItem('maint_soft_done')) && !sessionStorage.getItem('maint_soft_dismissed') && softStyle === 'popup' && (
        <Dialog onClose={() =>  { setSoftMaintenance(false); sessionStorage.setItem('maint_soft_dismissed', '1') } } layer="toast" className="flex items-center justify-center p-4">
          <div className="bg-surface rounded-card p-5 max-w-xs w-full text-center elev-xl border border-border/50" onClick={e => e.stopPropagation()}>
            <div className="text-sm mb-3">{softText}</div>
            <button onClick={() => { setSoftMaintenance(false); sessionStorage.setItem('maint_soft_dismissed', '1') }}
              className="btn btn-sm font-medium" style={{ backgroundColor: softColor, color: softTextColor }}>知道了</button>
          </div>
        </Dialog>
      )}

      {/* 硬维护——顶栏 */}
      {maintenance && hardText.style === 'banner' && (
        <div className="fixed top-0 left-0 right-0 z-toast text-xs text-center py-2 px-4 font-medium flex items-center justify-center gap-2" style={{ backgroundColor: hardText.color, color: hardText.textColor }}>
          <span>{hardText.title} · {hardText.body}</span>
          {/* ui-standard-ignore: 维护横幅的关闭钮（底色跟随横幅内联配色），不是独立按钮形态 */}
          <button onClick={() => { setMaintenance(false); sessionStorage.setItem('maint_hard_dismissed', '1') }}
            className="shrink-0 px-2 py-0.5 rounded text-3xs opacity-80 hover:opacity-100 transition-opacity" style={{ backgroundColor: 'rgba(0,0,0,0.15)' }}><X size={12} /></button>
        </div>
      )}
      {/* 硬维护——弹窗 */}
      {maintenance && hardText.style !== 'banner' && (
        <div className="fixed inset-0 z-toast flex items-center justify-center bg-black/60 p-4">
          <div className="bg-surface rounded-card p-6 max-w-sm w-full text-center elev-xl border border-border/50">
            <Wrench size={36} className="mx-auto mb-3" style={{ color: hardText.color }} />
            <h2 className="text-base font-semibold mb-2" style={{ color: hardText.color }}>{hardText.title}</h2>
            <p className="text-sm text-textSecondary mb-4">{hardText.body}</p>
            {hardText.image && !imgError && (
              <img src={hardText.image} alt="" className="w-24 h-24 object-contain mx-auto mb-4 rounded-control" onError={() => setImgError(true)} />
            )}
            <button onClick={() => { setMaintenance(false); sessionStorage.setItem('maint_hard_dismissed', '1') }}
              className="btn btn-md font-medium" style={{ backgroundColor: hardText.color, color: hardText.textColor }}>知道了</button>
          </div>
        </div>
      )}
    </div>
  )
}
