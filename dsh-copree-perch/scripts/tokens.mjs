// SPDX-License-Identifier: MIT
/**
 * 色板同步：把平台 `frontend/src/index.css` 日间 `:root` 段里的 token，生成插件用的 `--pp-*`。
 *
 * 为什么是生成而不是手抄：插件跑在 DSH 的页面里，那里没有平台的 `--tw-*` 语义色，
 * 「跟平台一模一样」只能把值搬过来。手抄的问题是漂移没人发现 —— 平台改了一个色，
 * 插件要等几周后有人盯着截图才看出来。这里让值只有一个来源：平台 CSS；插件侧是生成物，
 * 构建时自动更新，`git diff` 里看得见。
 *
 * 只搬插件真的用到的项（见 TOKEN_MAP），不是全量：平台 70 个 token 里大半是别的页面的
 * 色系，搬过来只会让生成物失真、改一次要 review 一堆无关差异。
 */
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

/** 插件声明了哪些色板项，以及它们对应的平台 token。顺序就是生成文件里的顺序。 */
export const TOKEN_MAP = [
  ['--pp-surface', '--tw-surface'],
  ['--pp-elevated', '--tw-elevated'],
  ['--pp-canvas', '--tw-canvas'],
  ['--pp-border', '--tw-border'],
  ['--pp-text', '--tw-text-primary'],
  ['--pp-text-secondary', '--tw-text-secondary'],
  ['--pp-text-muted', '--tw-text-muted'],
  ['--pp-primary-50', '--tw-primary-50'],
  ['--pp-primary-400', '--tw-primary-400'],
  ['--pp-primary-500', '--tw-primary-500'],
  ['--pp-primary-600', '--tw-primary-600'],
  ['--pp-accent-400', '--tw-accent-400'],
  ['--pp-accent-500', '--tw-accent-500'],
  ['--pp-mint-400', '--tw-mint-400'],
  ['--pp-mint-500', '--tw-mint-500'],
  ['--pp-mint-600', '--tw-mint-600'],
  ['--pp-rose-400', '--tw-rose-400'],
  ['--pp-rose-500', '--tw-rose-500'],
  ['--pp-r-card', '--r-card'],
]

/** 读平台 CSS 的日间 :root 段（带 --tw-surface 的那一块；另有一块是 .dark）。 */
export function readPlatformRoot(cssText) {
  const blocks = [...cssText.matchAll(/:root\s*\{([\s\S]*?)\}/g)]
  for (const [, body] of blocks) {
    if (!body.includes('--tw-surface')) continue
    const vars = new Map()
    for (const match of body.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) {
      vars.set(match[1], match[2].trim())
    }
    return vars
  }
  throw new Error('平台 index.css 里找不到日间 :root 段（含 --tw-surface）')
}

/** var(--x) 展开成字面值：平台里 --r-card: var(--r-lg)、--r-lg: 1rem 这种两层引用要跟着走。 */
export function resolveVars(vars, value, depth = 8) {
  let out = String(value).trim()
  for (let i = 0; i < depth && out.includes("var("); i++) {
    out = out.replace(/var\(\s*(--[\w-]+)\s*(?:,\s*([^()]*))?\)/g, (whole, name, fallback) => {
      const found = vars.get(name)
      if (found !== undefined) return found
      return fallback === undefined ? whole : fallback.trim()
    })
  }
  return out
}

/** 按 TOKEN_MAP 从平台 token 表算出 --pp-* 的值；缺项直接失败（色板改名了，得改映射）。 */
export function buildTokens(platformRoot) {
  const out = new Map()
  for (const [pp, tw] of TOKEN_MAP) {
    const raw = platformRoot.get(tw)
    if (raw === undefined) {
      throw new Error('平台 token 缺失：' + tw + '（色板改名了？改 scripts/tokens.mjs 的 TOKEN_MAP）')
    }
    out.set(pp, resolveVars(platformRoot, raw))
  }
  return out
}

/** 生成 tokens.generated.css 的正文。 */
export function renderTokens(values) {
  return [
    '/* SPDX-License-Identifier: MIT */',
    '/* 由 scripts/tokens.mjs 生成 —— 不要手改。 */',
    '/* 来源：frontend/src/index.css 的日间 :root 段；改平台配色后重跑构建即同步。 */',
    ':root {',
    ...[...values].map(([name, value]) => '  ' + name + ': ' + value + ';'),
    '}',
    '',
  ].join('\n')
}

/**
 * 写 `src/tokens.generated.css`。返回 { changed, values, path }：
 * changed=true 说明平台改过色板，构建要提示「把生成物一起提交」。
 */
export function syncTokens(root) {
  const platformPath = join(root, '..', 'frontend', 'src', 'index.css')
  const target = join(root, 'src', 'tokens.generated.css')
  const values = buildTokens(readPlatformRoot(readFileSync(platformPath, 'utf8')))
  const css = renderTokens(values)
  let previous = ""
  try { previous = readFileSync(target, 'utf8') } catch { /* 首次生成 */ }
  const changed = previous !== css
  if (changed) writeFileSync(target, css, "utf8")
  return { changed, values, path: target }
}
