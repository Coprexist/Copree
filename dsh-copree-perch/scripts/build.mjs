// SPDX-License-Identifier: MIT
/**
 * 构建宿主插件：esbuild 打一个 ESM bundle 到 lib/index.js。
 *
 * 只保留两个 external（与 dsh-copree 的构建约定一致）：
 *   - @deepseek-ai/cordis        —— 只是 `import type`，运行时不会出现；
 *   - @deepseek-ai/schemastery   —— Config 的运行时依赖，由加载器从 DSH 安装目录解析。
 * 其余全部内联，包因此自包含（不依赖 profile 的 node_modules 里有别的包）。
 */
import { dirname, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { mkdirSync } from 'node:fs'
import { cssModulesPlugin } from './css-modules.mjs'
import { checkStyles } from './check-styles.mjs'
import { syncTokens } from './tokens.mjs'
import { checkPlatformSpec } from './platform-spec.mjs'

const __dirname = dirname(fileURLToPath(import.meta.url))
const root = join(__dirname, '..')

/**
 * esbuild 的定位：优先用本包的（`pnpm install` 之后），否则借用同仓库
 * dsh-copree 已装的 esbuild —— 离线环境里这能让构建不依赖联网。
 */
async function loadEsbuild() {
  try {
    return await import('esbuild')
  } catch {
    const fallback = pathToFileURL(join(root, '..', 'dsh-copree', 'node_modules', 'esbuild', 'lib', 'main.js')).href
    return await import(fallback)
  }
}
const { build } = await loadEsbuild()

const EXTERNALS = ['@deepseek-ai/cordis', '@deepseek-ai/schemastery']

mkdirSync(join(root, 'lib'), { recursive: true })

const result = await build({
  entryPoints: [join(root, 'src/index.ts')],
  bundle: true,
  format: 'esm',
  platform: 'node',
  target: 'es2024',
  outfile: join(root, 'lib/index.js'),
  sourcemap: true,
  external: EXTERNALS,
  metafile: true,
})

// 测试入口：只含纯逻辑，不依赖 schemastery / Cordis，可脱离宿主直接跑。
await build({
  entryPoints: [join(root, 'src/internal.ts')],
  bundle: true,
  format: 'esm',
  platform: 'node',
  target: 'es2024',
  outfile: join(root, 'lib/internal.js'),
  sourcemap: true,
})

const bytes = Object.values(result.metafile.outputs)[0]?.bytes ?? 0
console.log(`built lib/index.js and lib/internal.js (${bytes} bytes, externals: ${EXTERNALS.join(', ')})`)

// ── 浏览器半侧 ──
// 色板：从平台 frontend/src/index.css 生成 --pp-*。生成物进 git，平台改色时 diff 里看得见。
const tokens = syncTokens(root)
if (tokens.changed) {
  console.warn('  色板已按平台更新：src/tokens.generated.css（记得把它一起提交）')
}
// 规格快照：卡片与控件抄自平台的那些值，平台漂了就让构建失败，不静默跟着走
checkPlatformSpec(root)
// 再对一遍 CSS modules 的类名引用：写错的名字在打包阶段不会报错，只会在页面上静默丢样式
checkStyles(root)
// 客户端插件的产物不是普通 ESM：宿主用 window.__ModuleLoader__.load 收「模块工厂」，
// 运行时再通过 require 取 React 与其它插件。所以先按 CJS 打一个「模块体」，再包一层
// 注册壳——壳里提供 module/exports，require 由宿主注入。
const clientBody = join(root, 'lib/client.body.js')
await build({
  entryPoints: [join(root, 'src/client.tsx')],
  bundle: true,
  format: 'cjs',
  platform: 'browser',
  target: 'es2022',
  outfile: clientBody,
  jsx: 'automatic',
  // CSS modules（本地插件）：类名加内容 hash、注入走平台约定 <style data-plugin data-plugin-css>。
  // 不用 esbuild 自带的 local-css loader —— 它只产出「映射 + 独立 CSS 文件」，
  // 而这里的产物没有单独的 CSS 资源通道（见 scripts/css-modules.mjs 顶部注释）。
  plugins: [cssModulesPlugin(join(root, 'src/css-inject.ts'))],
  external: ['react', 'react/jsx-runtime', 'react-dom', '@deepseek-ai/*'],
  metafile: true,
})

const { readFileSync, rmSync, writeFileSync } = await import('node:fs')
const body = readFileSync(clientBody, 'utf8')
const wrapped = [
  '// SPDX-License-Identifier: MIT',
  '// 由 scripts/build.mjs 生成：client.tsx 的模块体 + __ModuleLoader__ 注册壳。',
  'window.__ModuleLoader__.load({ id: "dsh-copree-perch", factory: (require) => {',
  'var module = { exports: {} };',
  body,
  'return module.exports;',
  '} });',
  '',
].join('\n')
writeFileSync(join(root, 'lib/client.js'), wrapped, 'utf8')
rmSync(clientBody, { force: true })
console.log('built lib/client.js (' + wrapped.length + ' bytes, external: react / @deepseek-ai/*)')
