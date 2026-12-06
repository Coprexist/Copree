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
