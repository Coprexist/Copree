import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'path'

// 代理目标：默认是 compose 里的服务名 backend。脱离 Docker 起（原生 uvicorn）时用
// VITE_PROXY_TARGET=http://127.0.0.1:8000 覆盖——否则 /api 一律 getaddrinfo ENOTFOUND backend，
// 看起来像"后端没启动"，实际只是名字解析不到。
const backendOrigin = process.env.VITE_PROXY_TARGET || 'http://backend:8000'
const backendWsOrigin = backendOrigin.replace(/^http/, 'ws')

// 只认自己的域名。`allowedHosts: true` 等于"任何 Host 头都放行"：2026-12-01 攻击者经
// frp 把 Host 指到 dev server，用 /@id/__vite-browser-external 在本机 execSync 落了 webshell。
const allowedHosts = ['aischat.datongai.top', 'localhost', '127.0.0.1', 'frontend', 'backend']

// 代理表：dev 与 preview 共用一份，别两个入口各写一套（漏一条就是"线上 404、本地正常"）
const proxy = {
  '/api': {
    target: backendOrigin,
    changeOrigin: true,
    rewrite: (path: string) => path.replace(/^\/api/, ''),
    configure: (proxy: any) => {
      // FastAPI 对尾斜杠不匹配的路径会 307，而 changeOrigin 把 Host 改成了上游主机名 ——
      // 重定向于是指向上游地址，浏览器解析不了这个内网名，请求直接 "Failed to fetch"。
      // 不动请求路径（有的路由确实只注册了带尾斜杠的形式），只把 Location 换回浏览器可用的地址。
      proxy.on('proxyRes', (proxyRes: any) => {
        const loc = proxyRes.headers?.location
        if (typeof loc !== 'string' || !/^https?:\/\//.test(loc)) return
        try {
          const u = new URL(loc)
          proxyRes.headers.location = `/api${u.pathname}${u.search}`
        } catch {
          /* 解析不了就原样透传 */
        }
      })
    },
  },
  '/world/': {
    target: backendOrigin,
    changeOrigin: true,
    ws: true,
  },
  '/ws': {
    target: backendWsOrigin,
    ws: true,
  },
  '/federation': {
    target: backendOrigin,
    changeOrigin: true,
    ws: true,
  },
}

export default defineConfig({
  base: process.env.BASE_URL || '/',
  build: { sourcemap: process.env.BASE_URL ? true : false },
  plugins: [react()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
    // rehype-katex 自带嵌套 katex（它声明 ^0.16.0，顶层是 0.17.0 → npm 重复安装），
    // 导致 mhchem 注册的实例 ≠ rehype-katex 使用的实例（\ce 永远未定义）。
    // dedupe 强制所有 'katex' 解析到顶层单实例（KaTeX 官方推荐，对 npm install 复现同样生效）
    dedupe: ['katex'],
  },
  optimizeDeps: {
    // katex 与 mhchem 一起预构建：mhchem 的 \ce 宏必须注册到 rehype-katex 使用的
    // 同一个 katex 实例（否则双包实例，\ce 未定义；且直接 import 会崩 React 树）
    include: ['katex', 'katex/dist/contrib/mhchem.mjs'],
  },
  // 只在开发机上跑（yarn dev）。生产是 nginx + 构建产物，见 frontend/nginx.conf：
  // dev server 的 /@id/、__vite-browser-external 能执行任意命令，绝不能对公网提供页面。
  server: {
    port: 3000,
    host: true,
    allowedHosts,
    watch: {
      usePolling: true,
    },
    proxy,
  },
})
