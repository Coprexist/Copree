import { createBrowserRouter, Navigate, useLocation } from 'react-router-dom'
import { lazy } from 'react'
import { useAuth } from './context/AuthContext'
import Layout from './components/Layout'
import RouteErrorPage from './components/RouteErrorPage'
import { getPublicRoutes, getProtectedRoutes } from './utils/pageRegistry'
import { readInstanceUrl, resolveLayoutRedirect } from './utils/routeGuard'
import { initEmbedBridge, setEmbedNavigator, isEmbedded } from './embed/bridge'

const NotFoundPage = lazy(() => import('./pages/NotFoundPage'))

function ProtectedLayout() {
  const { user, loading } = useAuth()
  const location = useLocation()

  if (loading) {
    return (
      <div className="flex items-center justify-center h-screen">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-500" />
      </div>
    )
  }
  // 未登录、没走完向导、桌面端没配实例——判定与理由都在 utils/routeGuard.ts，
  // 这里只拿结果渲染；加载态由上面的 spinner 挡住，所以下面拿到的 user 一定已就位
  const isTauri = '__TAURI_INTERNALS__' in window
  const redirect = resolveLayoutRedirect({
    pathname: location.pathname,
    user,
    isTauri,
    // 只有桌面外壳里才读：浏览器里没有这项设置，也不必去碰存储
    instanceUrl: isTauri ? readInstanceUrl() : null,
  })
  if (redirect) return <Navigate to={redirect} replace />

  return <Layout />
}

const _routes = [
  {
    // 兜底错误页挂在根上：错误会冒泡到最近一个有 errorElement 的路由，
    // 挂这里能覆盖公开页与受保护页，包括懒加载的页面组件
    errorElement: <RouteErrorPage />,
    children: [
      ...getPublicRoutes(),
      {
        path: '/',
        element: <ProtectedLayout />,
        children: getProtectedRoutes(),
      },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]

export const routes = _routes

// 嵌入模式：以宿主挂载前缀为 basename（DSH 托管于 /copree-ui），否则路由
// 期望 /worlds 而实际 URL 是 /copree-ui/worlds → 全部 404
const ROUTER_BASENAME = isEmbedded() ? '/copree-ui' : undefined
export const router = createBrowserRouter(_routes, ROUTER_BASENAME !== undefined ? { basename: ROUTER_BASENAME } : undefined)

// 嵌入模式：注册导航器并初始化嵌入桥（接收宿主导航指令、上报联系人列表）
if (isEmbedded()) {
  // 宿主给的是站内路径。当前每条路由都没有 loader，navigate 不会 reject；留一个出口，
  // 是为了将来有人加 loader 时，失败以一行警告出现，而不是「点了没反应 + 未处理的 rejection」
  setEmbedNavigator((path) => {
    router.navigate(path).catch((error) => console.warn('[embed] 宿主导航失败：' + path, error))
  })
  initEmbedBridge()
}

/** 给 demo 模式用：创建带 basename 的 BrowserRouter */
export function createDemoRouter(basename: string) {
  return createBrowserRouter(_routes, { basename })
}
