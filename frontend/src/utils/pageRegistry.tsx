/**
 * 页面路由注册表 — 统一管理所有前端路由
 *
 * 新增页面只需在此文件添加一行，无需修改 App.tsx。
 *
 * 用法：
 *   1. 在 pages/ 下创建组件
 *   2. 在此文件 import 并添加到 getProtectedRoutes() 数组
 *   3. App.tsx 自动扫描注册
 *
 * 代码分割：非首屏页面使用路由级 lazy 加载。导航期间 React Router 进入
 * loading 状态，Layout 的 NavigationFeedback 据此显示顶部进度条与加载提示。
 */
import type { RouteObject } from 'react-router-dom'
import { Navigate } from 'react-router-dom'
import { type ComponentType, type ReactNode } from 'react'
import { isEmbedded } from '../embed/bridge'
import { useAuth } from '../context/AuthContext'
import LoginPage from '../pages/LoginPage'
// ChatPage 首屏常用，保持急加载
import ChatPage from '../pages/ChatPage'

type PageModule = { default: ComponentType<any> }

/**
 * 路由级懒加载：返回 React Router 的 lazy 处理函数。
 * 模块解析计入导航加载阶段，useNavigation 因此可以感知并显示切换反馈。
 */
export function routeLazy(loader: () => Promise<PageModule>) {
  return async () => ({ Component: (await loader()).default })
}

// 页面加载器只定义一次：路由注册与悬停预取共用同一份导入函数，浏览器模块缓存复用结果。
const loaders = {
  dm: () => import('../pages/DMPage'),
  agents: () => import('../pages/AgentsPage'),
  agentCreate: () => import('../pages/AgentCreatePage'),
  agentDetail: () => import('../pages/AgentDetailPage'),
  settings: () => import('../pages/SettingsPage'),
  me: () => import('../pages/MePage'),
  storage: () => import('../pages/StoragePage'),
  usage: () => import('../pages/UsagePage'),
  console: () => import('../pages/console/ConsolePage'),
  list: () => import('../pages/ListPage'),
  setup: () => import('../pages/SetupPage'),
  manual: () => import('../pages/ManualPage'),
  instanceSetup: () => import('../pages/InstanceSetupPage'),
  localModel: () => import('../pages/LocalModelPage'),
  worlds: () => import('../pages/WorldsPage'),
  market: () => import('../pages/MarketPage'),
  marketPublish: () => import('../pages/MarketPublishPage'),
  worldDesign: () => import('../pages/WorldDesignPage'),
  worldView: () => import('../pages/WorldViewPage'),
  study: () => import('../pages/StudyRoomPage'),
  dsh: () => import('../pages/DshChatPage'),
} satisfies Record<string, () => Promise<PageModule>>

// ── 内置路由守卫 ──

/**
 * 角色守卫：只判角色，认证与加载态交给 ProtectedLayout。
 *
 * 它挂在 Layout 的子路由里，而 Layout 已经先处理了加载中（spinner）与未登录（跳 /login），
 * 所以在守卫里再判一次用户状态是死代码。策略留在一处，将来加别的角色照抄这一行即可。
 */
export function RequireRole({ role, fallback = '/chat', children }: {
  role: string
  fallback?: string
  children: ReactNode
}) {
  const { user } = useAuth()
  if (!user || user.role !== role) return <Navigate to={fallback} replace />
  return <>{children}</>
}

// ── 注册所有路由 ──

/**
 * 公开路由（无需登录）
 */
export function getPublicRoutes(): RouteObject[] {
  return [
    { path: '/login', element: <LoginPage /> },
  ]
}

/**
 * 是否停在某个具体会话的聊天详情页（群聊 / 私信）。
 *
 * 底部导航栏与 main 的滚动策略都看这个判定。路由表就在本文件，
 * 判定也放这里：两处必须同步，分开放必然漂移——群聊路由从 /chat/:id
 * 改成 /chat/gm/:id 时，Layout 里那条 /^\/chat\/(dm\/[^/]+|\d+)/ 就再也没命中过，
 * 结果是进入群聊后底部导航栏一直压着输入框。
 */
export function isChatDetailPath(pathname: string): boolean {
  return /^\/chat\/(?:gm|dm)\/[^/]+/.test(pathname)
}

/**
 * 是否渲染悬浮底部导航（false 的页面不渲染，也不留它的余量）。
 *
 * 判据只有两条：底部要输入文字的地方（胶囊会挡住输入框），以及整屏沉浸的画面。
 * 其余页面——设置、列表、群视界、我的——留不留都行，一律保留：底部导航是站内
 * 唯一的全局入口，能留就留着。
 * 判定和路由一样放本文件，新增这类页面时改这里一处，Layout 只负责调用。
 */
export function showsBottomNav(pathname: string): boolean {
  if (isEmbedded()) return false                     // ?embed=1：宿主页面自己管导航
  if (isChatDetailPath(pathname)) return false       // 群聊/私信：底部是输入框
  if (/^\/dm\/[^/]+/.test(pathname)) return false       // 旧地址，DMPage 会转成 /chat/dm/...
  if (/^\/dsh(\/|$)/.test(pathname)) return false        // DSH 插件对话页：底部同样是输入框
  if (/^\/world-view(\/|$)/.test(pathname)) return false // 世界沉浸：整页是画面，主要目的是沉浸
  if (/^\/agents\/create(\/|$)/.test(pathname)) return false // 创建向导：底部是输入框 + 「直接创建」主按钮
  return true
}

/**
 * 内容直接铺在 Layout 的 main 里滚动的页面。
 *
 * 默认反过来定：页面根是 h-full、内部自带 overflow-y-auto，滚动与底部余量都归页面
 * 自己那个容器（挂 .pb-nav）。只有把内容整个交给 main 的页面才写进这个名单。
 *
 * 为什么不能反过来（main 统一加内边距、页面自己再挂 .pb-nav）：那样 main 的内容盒
 * 被压矮一截，页面内部那个滚动容器的下沿正好停在悬浮胶囊上沿，内容永远滚不到胶囊
 * 后面去——胶囊只剩一条空底色，玻璃效果全无，而且白白少掉一屏可滚高度。
 * 名单和路由放一起，新增「铺在 main 里滚动」的页面时只改这里。
 */
const MAIN_SCROLL_PATHS = ['/manual']

/** 页面内容是否直接由 Layout 的 main 滚动（决定 main 要不要留底部导航的余量） */
export function scrollsInMain(pathname: string): boolean {
  return MAIN_SCROLL_PATHS.some((p) => pathname === p || pathname.startsWith(p + '/'))
}

/** 管理员路由：先解析页面分包，再把页面放进角色守卫。 */
function adminRoute(loader: () => Promise<PageModule>) {
  return async () => {
    const Component = (await loader()).default
    return {
      Component: () => (
        <RequireRole role="admin">
          <Component />
        </RequireRole>
      ),
    }
  }
}

/** 常用入口与目标页面的预取表：悬停或聚焦导航项时提前加载对应分包。 */
const PRELOAD_PATHS: Array<[RegExp, () => Promise<PageModule>]> = [
  [/^\/worlds(?:\/|$)/, loaders.worlds],
  [/^\/list(?:\/|$)/, loaders.list],
  [/^\/agents(?:\/|$)/, loaders.agents],
  [/^\/me(?:\/|$)/, loaders.me],
  [/^\/settings(?:\/|$)/, loaders.settings],
  [/^\/admin(?:\/|$)/, loaders.console],
  [/^\/market(?:\/|$)/, loaders.market],
  [/^\/study(?:\/|$)/, loaders.study],
  [/^\/manual(?:\/|$)/, loaders.manual],
]

/** 预取一个站内路径对应的页面分包；没有对应分包时不做任何事。 */
export function preloadPath(pathname: string): void {
  const hit = PRELOAD_PATHS.find(([pattern]) => pattern.test(pathname))
  if (!hit) return
  void hit[1]().catch(() => { /* 预取失败由正式导航时的加载与错误页处理 */ })
}

/**
 * 受保护路由（需要登录，放在 ProtectedLayout 下）
 * 返回 RouteObject[] 供 createBrowserRouter 使用
 */
export function getProtectedRoutes(): RouteObject[] {
  return [
    { index: true, element: <Navigate to="/chat" replace /> },
    { path: 'chat', element: <ChatPage /> },
    { path: 'chat/gm/:groupId', element: <ChatPage /> },
    { path: 'dm', element: <Navigate to="/chat" replace /> },
    { path: 'dm/:sessionId', lazy: routeLazy(loaders.dm) },
    { path: 'chat/dm/:sessionId', element: <ChatPage /> },
    { path: 'list', lazy: routeLazy(loaders.list) },
    // 旧地址兜底：改名前的 /friends 还留在书签、历史记录与外部链接里
    { path: 'friends', element: <Navigate to="/list" replace /> },
    { path: 'agents', lazy: routeLazy(loaders.agents) },
    { path: 'agents/create', lazy: routeLazy(loaders.agentCreate) },
    { path: 'agents/:id', lazy: routeLazy(loaders.agentDetail) },
    { path: 'me', lazy: routeLazy(loaders.me) },
    { path: 'me/usage', lazy: routeLazy(loaders.usage) },
    { path: 'me/storage', lazy: routeLazy(loaders.storage) },
    { path: 'settings', lazy: routeLazy(loaders.settings) },
    { path: 'setup', lazy: routeLazy(loaders.setup) },
    { path: 'instance-setup', lazy: routeLazy(loaders.instanceSetup) },
    { path: 'local-models', lazy: routeLazy(loaders.localModel) },
    // 群视界
    { path: 'worlds', lazy: routeLazy(loaders.worlds) },
    { path: 'market', lazy: routeLazy(loaders.market) },
    { path: 'market/publish', lazy: routeLazy(loaders.marketPublish) },
    { path: 'worlds/:worldId/design', lazy: routeLazy(loaders.worldDesign) },
    { path: 'world-view/:worldId', lazy: routeLazy(loaders.worldView) },
    { path: 'study', lazy: routeLazy(loaders.study) },
    { path: 'manual', lazy: routeLazy(loaders.manual) },
    { path: 'manual/admin', lazy: routeLazy(loaders.manual) },
    { path: 'admin', lazy: adminRoute(loaders.console) },
    { path: 'dsh', lazy: adminRoute(loaders.dsh) },
  ]
}
