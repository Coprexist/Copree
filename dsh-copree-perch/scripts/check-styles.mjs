// SPDX-License-Identifier: MIT
/**
 * 构建期护栏：CSS modules 的类名是「字符串 key」，写错不会报错、只会在页面上静默丢样式。
 * 这里在打包时把两边的名字对一遍：
 *   - src/panel.module.css 里定义的类  vs  client.tsx 里 styles.xxx 的引用
 *   - 引用了没定义的 → 直接失败（会渲染成 class="undefined"）
 *   - 定义了没引用的 → 只警告（留着下一版用，但也该被看见）
 * 注释里出现的 .card 这类说明文字不算定义（与 css-modules.mjs 同一套挖空办法）。
 */
import { readFileSync, readdirSync } from 'node:fs'
import { join } from "node:path"

const CLASS_RE = /\.([a-zA-Z][\w-]*)/g

function definedClasses(css) {
  // @import 的路径里有 .css / .generated 这种字样，别当成类名（内联在构建期做，
  // 见 css-modules.mjs；这里只是扫类名，不需要真去读文件）
  const stripped = css
    .replace(/@import\s+['"][^'"]+['"]\s*;/g, ' ')
    .replace(/\/\*[\s\S]*?\*\//g, ' ')
  const names = new Set()
  for (const match of stripped.matchAll(CLASS_RE)) names.add(match[1])
  return names
}

function tsxSources(dir) {
  const out = []
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name)
    if (entry.isDirectory()) out.push(...tsxSources(full))
    else if (entry.name.endsWith('.tsx')) out.push(readFileSync(full, 'utf8'))
  }
  return out
}

export function checkStyles(root) {
  const css = readFileSync(join(root, 'src/panel.module.css'), 'utf8')
  const defined = definedClasses(css)
  const refs = new Set()
  for (const tsx of tsxSources(join(root, 'src'))) {
    for (const match of tsx.matchAll(/styles\.([a-zA-Z][\w]*)/g)) refs.add(match[1])
  }
  const missing = [...refs].filter((name) => !defined.has(name))
  if (missing.length > 0) {
    throw new Error('样式类名缺失（会渲染成 class="undefined"）：' + missing.join(', '))
  }
  const unused = [...defined].filter((name) => !refs.has(name))
  if (unused.length > 0) console.warn('  未被引用的样式类：' + unused.join(', '))
  console.log('  样式检查通过：' + defined.size + ' 个类 / ' + refs.size + ' 处引用')
}
