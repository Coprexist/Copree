// SPDX-License-Identifier: MIT
/**
 * 规格断言：面板里「照平台抄」的那些值，抄错了、或者平台后来改了，都在构建时失败。
 *
 * 两类来源：
 *   1. index.css 的语义类（.card / .card-tinted 的线与洗 / .btn / .field）——直接解析声明比对；
 *   2. 平台页面里的 Tailwind 工具类（卡片三个区的内距、设置页的分段卡）——Tailwind 没有
 *      可解析的 CSS 规则，所以先钉住「源码里那串工具类还在」，再钉住它换算出来的值。
 *
 * 每条 expect 是**规格快照**：平台与插件都必须等于它。平台漂了 → 报错让人先确认观感，
 * 再改 expect 与插件；让插件自动跟着平台走，等于把「改得像不像」交给没人看的 diff。
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { buildTokens, readPlatformRoot } from './tokens.mjs'

const GRADIENT = 'linear-gradient(to right, rgb(139 92 246 / 0.5), rgb(251 191 36 / 0.3), rgb(139 92 246 / 0.1))'

/** 逐条：插件类 ← 平台规则（可多条，后者覆盖前者），比对其中几个属性。 */
const RULE_SPECS = [
  {
    local: '.card',
    platform: ['.card'],
    props: {
      'background-color': 'rgb(255 255 255)',
      border: '1px solid rgb(203 213 225)',
      'border-radius': '16px',
      color: 'rgb(17 24 39)',
      'box-shadow': '0 10px 30px -16px rgb(0 0 0 / 0.3)',
    },
  },
  {
    local: '.tintLine',
    platform: ['.card-tinted > .card-tint-line'],
    platformVarsFrom: ['.card-tinted', '.card-tinted.tint-deep'],
    localVarsFrom: ['.card'],
    props: {
      height: '4px',
      'background-image': GRADIENT,
    },
  },
  {
    local: '.tintWash',
    platform: ['.card-tinted > .card-tint-wash'],
    platformVarsFrom: ['.card-tinted', '.card-tinted.tint-deep'],
    localVarsFrom: ['.card'],
    props: {
      position: 'absolute',
      inset: '4px 0 0 0',
      'pointer-events': 'none',
      'background-image': GRADIENT,
    },
  },
  {
    local: '.btn',
    platform: ['.btn', '.btn-sm'],
    props: {
      height: '32px',
      padding: '0 14px',
      'border-radius': '16px',
      'font-size': '12px',
      'font-weight': '500',
    },
  },
  {
    local: '.btnPrimary',
    platform: ['.btn-primary'],
    props: {
      background: 'rgb(139 92 246)',
      color: 'rgb(255 255 255)',
    },
  },
  {
    local: '.field',
    platform: ['.field'],
    props: {
      height: '32px',
      padding: '0 12px',
      'border-radius': '16px',
      border: '1px solid rgb(203 213 225)',
      background: 'rgb(248 250 252)',
      color: 'rgb(17 24 39)',
      'font-size': '14px',
    },
  },
]

/** Tailwind 侧：先确认源码里那串工具类还在，再比对插件换算后的值。 */
const TAILWIND_SPECS = [
  {
    local: '.identity',
    file: 'frontend/src/pages/AgentDetailPage.tsx',
    snippet: 'px-5 pt-6 pb-5',
    expect: { padding: '24px 20px 20px' },
  },
  {
    local: '.main',
    file: 'frontend/src/pages/AgentDetailPage.tsx',
    snippet: 'px-5 pb-5 pt-4',
    expect: { padding: '16px 20px 20px' },
  },
  {
    local: '.prompt',
    file: 'frontend/src/pages/AgentDetailPage.tsx',
    snippet: 'px-5 py-4 text-left',
    expect: { padding: '16px 20px' },
  },
  {
    local: '.row .identity',
    file: 'frontend/src/pages/AgentDetailPage.tsx',
    snippet: 'w-[172px] border-r border-primary-500/20 px-4 py-6',
    expect: { width: '172px', padding: '24px 16px' },
  },
  {
    local: '.opt',
    file: 'frontend/src/pages/SettingsPage.tsx',
    snippet: 'flex-1 px-4 py-3 rounded-card border text-sm font-medium transition-all text-left',
    expect: {
      padding: '12px 16px',
      'border-radius': '16px',
    },
  },
  {
    local: '.optTitle',
    file: 'frontend/src/pages/SettingsPage.tsx',
    snippet: 'text-sm font-medium',
    expect: {
      'font-size': '14px',
      'font-weight': '500',
    },
  },
  {
    local: '.optDesc',
    file: 'frontend/src/pages/SettingsPage.tsx',
    snippet: 'text-3xs mt-0.5 opacity-70',
    expect: {
      'font-size': '10px',
      'line-height': '14px',
      'margin-top': '2px',
      opacity: '0.7',
    },
  },
]

/** 把 CSS 拆成 选择器 → 声明表（跳过 @media 一类 at-rule 整块）。 */
function parseRules(cssText) {
  const css = cssText.replace(/\/\*[\s\S]*?\*\//g, ' ')
  const rules = new Map()
  let index = 0
  while (index < css.length) {
    const open = css.indexOf('{', index)
    if (open === -1) break
    const header = css.slice(index, open).trim()
    let depth = 1
    let cursor = open + 1
    while (cursor < css.length && depth > 0) {
      if (css[cursor] === '{') depth += 1
      else if (css[cursor] === '}') depth -= 1
      cursor += 1
    }
    const body = css.slice(open + 1, cursor - 1)
    index = cursor
    if (header.startsWith('@') || header === '') continue
    for (const selector of header.split(',')) {
      const name = selector.trim().replace(/\s+/g, ' ')
      if (name === '') continue
      const decls = rules.get(name) ?? new Map()
      for (const part of body.split(';')) {
        const colon = part.indexOf(':')
        if (colon === -1) continue
        const prop = part.slice(0, colon).trim().toLowerCase()
        const value = part.slice(colon + 1).trim()
        if (prop === '' || value === '') continue
        decls.set(prop, value)
      }
      rules.set(name, decls)
    }
  }
  return rules
}

function ruleOf(rules, selector, origin) {
  const found = rules.get(selector)
  if (found === undefined) {
    throw new Error(origin + ' 里找不到规则 ' + selector + ' —— 选择器改名了？改 scripts/platform-spec.mjs')
  }
  return found
}

function mergedDecls(rules, selectors, origin) {
  const merged = new Map()
  for (const selector of selectors) {
    for (const [prop, value] of ruleOf(rules, selector, origin)) merged.set(prop, value)
  }
  return merged
}

function customsOf(decls, target) {
  for (const [prop, value] of decls) {
    if (prop.startsWith('--')) target.set(prop, value)
  }
  return target
}

function round(value) {
  return String(Math.round(value * 1000) / 1000)
}

function hexToRgb(hex) {
  const full = hex.length === 3 ? hex.split('').map((char) => char + char).join('') : hex
  const r = parseInt(full.slice(0, 2), 16)
  const g = parseInt(full.slice(2, 4), 16)
  const b = parseInt(full.slice(4, 6), 16)
  if (full.length === 8) {
    const a = parseInt(full.slice(6, 8), 16) / 255
    return 'rgb(' + r + ' ' + g + ' ' + b + ' / ' + round(a) + ')'
  }
  return 'rgb(' + r + ' ' + g + ' ' + b + ')'
}

/** 归一成可以逐字比较的形态：展开变量、rem→px、算 calc、颜色统一、数字补 0。 */
function normalizeValue(raw, vars) {
  let value = String(raw).trim()
  for (let i = 0; i < 8 && value.includes('var('); i++) {
    value = value.replace(/var\(\s*(--[\w-]+)\s*(?:,\s*([^()]*))?\)/g, (whole, name, fallback) => {
      const found = vars.get(name)
      if (found !== undefined) return found
      return fallback === undefined ? whole : fallback.trim()
    })
  }
  value = value.replace(/(\d*\.?\d+)rem\b/g, (whole, number) => round(Number(number) * 16) + 'px')
  for (let i = 0; i < 4; i++) {
    value = value.replace(/calc\(\s*([\d.]+)px\s*\/\s*([\d.]+)\s*\)/g, (whole, a, b) => round(Number(a) / Number(b)) + 'px')
  }
  value = value.replace(/#([0-9a-fA-F]{3,8})\b/g, (whole, hex) => hexToRgb(hex))
  value = value.replace(/(^|[^\w.])\.(\d+)/g, (whole, prefix, digits) => prefix + '0.' + digits)
  value = value.replace(/\s+/g, ' ')
  value = value.replace(/\s*\/\s*/g, ' / ')
  value = value.replace(/\s*,\s*/g, ', ')
  return value.trim()
}

function getDecl(decls, prop) {
  if (decls.has(prop)) return decls.get(prop)
  const alias = prop === 'background' ? 'background-color' : prop === 'background-color' ? 'background' : undefined
  if (alias !== undefined && decls.has(alias)) return decls.get(alias)
  throw new Error('缺声明 ' + prop)
}

export function checkPlatformSpec(root) {
  const platformCss = readFileSync(join(root, '..', 'frontend', 'src', 'index.css'), 'utf8')
  const pluginCss = readFileSync(join(root, 'src', 'panel.module.css'), 'utf8')
  const platformRoot = readPlatformRoot(platformCss)
  const tokens = buildTokens(platformRoot)
  const platformRules = parseRules(platformCss)
  const pluginRules = parseRules(pluginCss)
  const errors = []

  for (const spec of RULE_SPECS) {
    const platformDecls = mergedDecls(platformRules, spec.platform, '平台 index.css')
    const pluginDecls = mergedDecls(pluginRules, [spec.local], '插件 panel.module.css')
    const platformVars = customsOf(platformDecls, new Map(platformRoot))
    for (const selector of spec.platformVarsFrom ?? []) {
      customsOf(ruleOf(platformRules, selector, '平台 index.css'), platformVars)
    }
    const pluginVars = customsOf(pluginDecls, new Map(tokens))
    for (const selector of spec.localVarsFrom ?? []) {
      customsOf(ruleOf(pluginRules, selector, '插件 panel.module.css'), pluginVars)
    }
    for (const [prop, expected] of Object.entries(spec.props)) {
      const platformValue = normalizeValue(getDecl(platformDecls, prop), platformVars)
      const pluginValue = normalizeValue(getDecl(pluginDecls, prop), pluginVars)
      if (platformValue !== expected) {
        errors.push('平台 ' + spec.platform.join(' + ') + ' 的 ' + prop + ' = ' + platformValue + '，规格快照是 ' + expected)
      }
      if (pluginValue !== expected) {
        errors.push('插件 ' + spec.local + ' 的 ' + prop + ' = ' + pluginValue + '，规格快照是 ' + expected)
      }
    }
  }

  for (const spec of TAILWIND_SPECS) {
    const source = readFileSync(join(root, '..', spec.file), 'utf8')
    if (!source.includes(spec.snippet)) {
      errors.push(spec.file + ' 里不再有「' + spec.snippet + '」—— 平台改了工具类，先确认插件 ' + spec.local + ' 的值')
    }
    const decls = mergedDecls(pluginRules, [spec.local], '插件 panel.module.css')
    for (const [prop, expected] of Object.entries(spec.expect)) {
      const value = normalizeValue(getDecl(decls, prop), tokens)
      if (value !== expected) {
        errors.push('插件 ' + spec.local + ' 的 ' + prop + ' = ' + value + '，规格快照是 ' + expected)
      }
    }
  }

  if (errors.length > 0) {
    throw new Error('平台规格对不上：\n  - ' + errors.join('\n  - '))
  }
  console.log('  平台规格对得上：' + (RULE_SPECS.length + TAILWIND_SPECS.length) + ' 条断言')
}
