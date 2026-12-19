import React from 'react'
import ReactDOM from 'react-dom/client'
import { RouterProvider } from 'react-router-dom'
import { router, createDemoRouter } from './App'
import { AuthProvider } from './context/AuthContext'
import { ThemeProvider } from './context/ThemeContext'
import { AppearanceProvider } from './context/AppearanceContext'
import { I18nProvider } from './i18n/I18nContext'
import ErrorBoundary from './components/ErrorBoundary'
import ServiceStatusBanner from './components/ServiceStatusBanner'
import { ConfirmDialogHost } from './components/ui'
import EnterTransition from './components/EnterTransition'
import { setupDemo } from './demo/demoSetup'
import { bootstrapAppearance } from './utils/appearance/storage'
import './index.css'
import 'katex/dist/katex.min.css'
// mhchem 化学式扩展（\ce / \pu）——side-effect 注册到 katex 实例，须在渲染前加载；
// 与 katex 一起走 vite 预构建（optimizeDeps.include）保证单实例
import 'katex/dist/contrib/mhchem.mjs'

// 发版后旧页面引用的 chunk 已被替换：Vite 在动态导入失败时派发这个事件。
// 整页刷新一次即可拿到新的 index.html 与资源映射；10 秒内只自愈一次，
// 避免「静态资源真的只上了一半」时无限刷新把用户锁死在刷新循环里。
const CHUNK_RELOAD_AT = 'copree:chunk-reload-at'
window.addEventListener('vite:preloadError', (event) => {
  event.preventDefault()
  const last = Number(sessionStorage.getItem(CHUNK_RELOAD_AT) || 0)
  if (Date.now() - last < 10_000) return
  sessionStorage.setItem(CHUNK_RELOAD_AT, String(Date.now()))
  window.location.reload()
})

bootstrapAppearance()

const isDemo = window.location.pathname.includes('/Copree/') || window.location.hostname === 'coprexist.github.io'

if (isDemo) {
  setupDemo()
  // 演示模式：BrowserRouter 带 basename，匹配 /Copree/ 路径
  const base = window.location.pathname.startsWith('/Copree') ? '/Copree' : '/'
  const demoRouter = createDemoRouter(base)
  ReactDOM.createRoot(document.getElementById('root')!).render(
    <React.StrictMode>
      <ErrorBoundary>
        <ThemeProvider>
          <AuthProvider>
            <I18nProvider>
              <AppearanceProvider>
                <RouterProvider router={demoRouter} />
                <ServiceStatusBanner />
                <ConfirmDialogHost />
                <EnterTransition />
              </AppearanceProvider>
            </I18nProvider>
          </AuthProvider>
        </ThemeProvider>
      </ErrorBoundary>
    </React.StrictMode>,
  )
} else {
  ReactDOM.createRoot(document.getElementById('root')!).render(
    <React.StrictMode>
      <ErrorBoundary>
        <ThemeProvider>
          <AuthProvider>
            <I18nProvider>
              <AppearanceProvider>
                <RouterProvider router={router} />
                <ServiceStatusBanner />
                <ConfirmDialogHost />
                <EnterTransition />
              </AppearanceProvider>
            </I18nProvider>
          </AuthProvider>
        </ThemeProvider>
      </ErrorBoundary>
    </React.StrictMode>,
  )
}
