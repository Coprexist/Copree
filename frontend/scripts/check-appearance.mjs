/**
 * 外观协议纯逻辑断言表（纯函数 + esbuild 打包加载）。
 *
 * 钉住以下行为：
 *   1. 核心默认结构色与材质与 index.css 的 :root / .dark 一致；
 *   2. 外观偏好归一化：未知字段、非法插件 id 与旧 chat_style 回退；
 *   3. 颜色组解析：主题推荐为底，自定义色与配色插件覆盖，主题取 light / dark；
 *   4. 根变量计算：结构色转三元组、角色与材质引用展开、无效主题回退核心；
 *   5. 气泡圆角、排版与文字明暗判定；
 *   6. 主题预览变量：缺省字段回退核心默认值，颜色来源与主题按当前状态覆盖；
 *   7. 事件绑定：整套替换与选择性启用只改插件声明的事件，停用插件回退默认；
 *   8. 特效参数归一化与旧版魔视界迁移；
 *   9. 特效编译与样式作用域；
 *   10. 核心默认颜色组、跨端协议清单与插件列表去重；
 *   11. 滚动条、列表与页面级主题变量，页面标识解析，以及主题场景层与预览隔离。
 */
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'

async function loadModule(relative) {
  const entry = fileURLToPath(new URL(relative, import.meta.url))
  const result = await build({
    entryPoints: [entry],
    bundle: true,
    write: false,
    format: 'esm',
    platform: 'node',
    logLevel: 'silent',
  })
  const js = result.outputFiles[0].text
  return import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
}

const types = await loadModule('../src/utils/appearance/types.ts')
const bubble = await loadModule('../src/utils/appearance/bubble.ts')
const apply = await loadModule('../src/utils/appearance/apply.ts')
const pages = await loadModule('../src/utils/appearance/pages.ts')
const effects = await loadModule('../src/utils/effects/css.ts')

let bad = 0
const check = (label, condition, detail) => {
  if (!condition) {
    console.error('✗ ' + label + (detail ? '：' + detail : ''))
    bad += 1
  }
}
const normalize = (value) => {
  if (Array.isArray(value)) return value.map(normalize)
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.keys(value).sort().map((key) => [key, normalize(value[key])]))
  }
  return value
}
const same = (label, got, want) => {
  const a = JSON.stringify(normalize(got))
  const b = JSON.stringify(normalize(want))
  check(label, a === b, '得到 ' + a + '，期望 ' + b)
}

// ── 1. 核心默认值与 index.css 一致 ──
const css = readFileSync(fileURLToPath(new URL('../src/index.css', import.meta.url)), 'utf8')
const rootCss = /:root\s*\{([^}]*)\}/.exec(css)?.[1] || ''
const darkCss = /\.dark\s*\{([^}]*)\}/.exec(css)?.[1] || ''
function parseVars(block) {
  const out = {}
  const re = /--tw-([a-z0-9-]+)\s*:\s*([^;]+);/g
  let match
  while ((match = re.exec(block))) out[match[1]] = match[2].replace(/\/\*[\s\S]*?\*\//g, '').trim()
  return out
}
const rootVars = parseVars(rootCss)
const darkVars = parseVars(darkCss)
const tripletToHex = (value) => {
  const parts = String(value || '').trim().split(/\s+/).map(Number)
  if (parts.length < 3 || parts.some((n) => !Number.isFinite(n))) return ''
  return '#' + parts.slice(0, 3).map((n) => n.toString(16).padStart(2, '0')).join('')
}
const normalizeCssValue = (value) => String(value || '').replace(/\s+/g, ' ').trim()

for (const [mode, vars] of [['light', rootVars], ['dark', darkVars]]) {
  for (const key of types.STRUCT_KEYS) {
    const cssName = key.replace(/_/g, '-')
    const expected = types.CORE_TOKENS[mode][key].toLowerCase()
    same('核心结构色 ' + mode + '.' + key, tripletToHex(vars[cssName]), expected)
  }
  for (const key of types.MATERIAL_KEYS) {
    const cssName = key.replace(/_/g, '-')
    const actual = mode === 'dark' ? (darkVars[cssName] ?? rootVars[cssName]) : rootVars[cssName]
    check(
      '核心材质 ' + mode + '.' + key,
      normalizeCssValue(actual) === normalizeCssValue(types.CORE_MATERIAL[mode][key]),
      'CSS=' + JSON.stringify(actual) + ' JS=' + JSON.stringify(types.CORE_MATERIAL[mode][key]),
    )
  }
}

for (const [mode, vars] of [['light', rootVars], ['dark', darkVars]]) {
  for (const key of types.COLOR_GROUP_KEYS) {
    const cssName = key.replace(/_/g, '-')
    same(
      '核心颜色组 ' + mode + '.' + key,
      tripletToHex(vars[cssName]),
      types.CORE_COLOR_GROUPS[mode][key].toLowerCase(),
    )
  }
}

// ── 2. 外观偏好归一化 ──
same('归一化：完整输入', types.normalizeAppearance({
  density: 'compact',
  color_mode: 'custom',
  effects: { 'message:appear': 'fx-1', typing: 'off', 'bogus:event': 'fx-1', 'message:send': 'INVALID ID' },
}, 'cozy'), {
  density: 'compact',
  color_mode: 'custom',
  effects: { 'message:appear': 'fx-1', typing: 'off' },
})
same('归一化：旧 chat_style 回退', types.normalizeAppearance({}, 'compact'), {
  density: 'compact', color_mode: 'default', effects: {},
})
same('归一化：非法值回退', types.normalizeAppearance({ density: 'x', color_mode: 'y', effects: null }, 'compact'), {
  density: 'compact', color_mode: 'default', effects: {},
})
same('归一化：default 绑定不落盘', types.normalizeAppearance({ effects: { 'message:appear': 'default' } }), {
  density: 'cozy', color_mode: 'default', effects: {},
})

// ── 3. 颜色组解析 ──
const style = {
  tokens: {
    light: { ...types.CORE_TOKENS.light },
    dark: { ...types.CORE_TOKENS.dark },
  },
  roles: {
    light: { action_bg: '$primary-600', action_ink: '#fff', focus_ring: '$text-primary' },
    dark: {},
  },
  material: {
    light: { bubble_face_bg: '$surface', bubble_self_shadow: 'none' },
    dark: {},
  },
  colors: {
    light: { primary_500: '#9A4E30', bubble: '#9A4E30' },
    dark: { primary_500: '#A8643F', bubble: '#8A4F31' },
  },
  errors: [],
}
check('主题可用性：合法', types.styleUsable(style))
check('主题可用性：有错误不可用', !types.styleUsable({ ...style, errors: ['tokens 缺失'] }))
check('配色可用性：空不可用', !types.paletteUsable({ light: {}, dark: {}, errors: [] }))

same('颜色组：默认取主题推荐', types.resolveColorGroups({
  theme: 'light', colorMode: 'default', style, palette: null, customColors: { primary_500: '#123456' },
}), { primary_500: '#9a4e30', bubble: '#9a4e30' })
same('颜色组：自定义在主题底上覆盖', types.resolveColorGroups({
  theme: 'dark', colorMode: 'custom', style, palette: null, customColors: { primary_500: '#123456', bubble: '#ABCDEF', bogus: '#000000' },
}), { primary_500: '#123456', bubble: '#abcdef' })
same('颜色组：配色插件按主题覆盖', types.resolveColorGroups({
  theme: 'dark', colorMode: 'plugin', style, palette: { light: { bubble: '#111111' }, dark: { bubble: '#222222' }, errors: [] }, customColors: {},
}), { primary_500: '#a8643f', bubble: '#222222' })
same('颜色组：无主题时仅自定义色', types.resolveColorGroups({
  theme: 'light', colorMode: 'custom', style: null, palette: null, customColors: { primary_500: '#123456' },
}), { primary_500: '#123456' })

// ── 4. 根变量计算 ──
const baseInput = { theme: 'light', appearance: { density: 'cozy', color_mode: 'default', effects: {} }, style, palette: null, customColors: {} }
const vars = apply.computeAppearanceVars(baseInput)
same('结构色转三元组', vars['--tw-canvas'], '248 250 252')
same('角色引用展开', vars['--tw-action-bg'], 'rgb(var(--tw-primary-600))')
same('角色 hex 归一化', vars['--tw-action-ink'], '#ffffff')
same('角色结构引用', vars['--tw-focus-ring'], 'rgb(var(--tw-text-primary))')
same('材质引用展开', vars['--tw-bubble-face-bg'], 'rgb(var(--tw-surface))')
same('材质 none 原样', vars['--tw-bubble-self-shadow'], 'none')
same('主题推荐配色', vars['--tw-primary-500'], '154 78 48')
same('主题推荐气泡色', vars['--tw-bubble'], '154 78 48')

const customVars = apply.computeAppearanceVars({
  ...baseInput,
  appearance: { ...baseInput.appearance, color_mode: 'custom' },
  customColors: { primary_500: '#123456' },
})
same('自定义色写入', customVars['--tw-primary-500'], '18 52 86')

const invalidVars = apply.computeAppearanceVars({
  ...baseInput,
  style: { ...style, errors: ['tokens.light 缺少 canvas'] },
  appearance: { ...baseInput.appearance, color_mode: 'custom' },
  customColors: { primary_500: '#123456' },
})
check('无效主题不写结构变量', invalidVars['--tw-canvas'] === undefined && invalidVars['--tw-bubble-face-bg'] === undefined)
same('无效主题仍写自定义色', invalidVars['--tw-primary-500'], '18 52 86')

same('暗色主题选择暗色 token', apply.computeAppearanceVars({ ...baseInput, theme: 'dark' })['--tw-canvas'], '12 10 20')

// ── 4.1 气泡圆角与排版 ──
const bubbleStyle = {
  ...style,
  material: {
    light: { ...(style.material?.light || {}), bubble_face_radius: '18px 18px 4px 18px', bubble_self_radius: '0' },
    dark: { ...(style.material?.dark || {}) },
  },
  typography: {
    light: {
      bubble_face_ink: '#111827', bubble_self_ink: '$text-primary',
      bubble_font_family: 'serif', bubble_font_size: 15, bubble_font_weight: 500, bubble_line_height: 1.7,
    },
    dark: { bubble_self_ink: '$bubble-ink', bubble_font_family: 'mono', bubble_font_size: 13 },
  },
}
const bubbleVars = apply.computeAppearanceVars({ ...baseInput, style: bubbleStyle })
same('气泡圆角写入变量', bubbleVars['--tw-bubble-face-radius'], '18px 18px 4px 18px')
same('气泡圆角可为零', bubbleVars['--tw-bubble-self-radius'], '0')
same('气泡文字色支持 hex', bubbleVars['--tw-bubble-face-ink-rgb'], '17 24 39')
same('气泡文字色支持结构引用', bubbleVars['--tw-bubble-self-ink-rgb'], 'var(--tw-text-primary)')
check('字体名称映射为字体栈', (bubbleVars['--tw-bubble-font-family'] || '').includes('serif'))
same('字号带 px', bubbleVars['--tw-bubble-font-size'], '15px')
same('字重写入', bubbleVars['--tw-bubble-font-weight'], '500')
same('行高写入', bubbleVars['--tw-bubble-line-height'], '1.7')
const darkBubbleVars = apply.computeAppearanceVars({ ...baseInput, theme: 'dark', style: bubbleStyle })
same('暗色排版独立生效', darkBubbleVars['--tw-bubble-self-ink-rgb'], 'var(--tw-bubble-ink)')
same('暗色字号独立生效', darkBubbleVars['--tw-bubble-font-size'], '13px')
check('默认主题不写排版变量', vars['--tw-bubble-face-ink-rgb'] === undefined && vars['--tw-bubble-font-size'] === undefined)
const bubbleInk = bubble.resolveBubbleInkIsLight
const inkMode = bubbleInk(bubbleStyle, 'light', 'default', null, {})
check('气泡文字明暗：深色字判定为浅底', inkMode.face === false)
check('气泡文字明暗：引用白色判定为深底', bubbleInk(bubbleStyle, 'dark', 'default', null, {}).self === true)
// 未声明排版时按默认文字色判定：对方取 $text-primary，自己取 $bubble-ink。
const defaultInk = bubbleInk(style, 'light', 'default', null, {})
check('未声明排版时对方按默认文字色判定', defaultInk.face === false)
check('未声明排版时自己按 bubble-ink 判定', defaultInk.self === true)
const noStyleDark = bubbleInk(null, 'dark', 'default', null, {})
check('无主题深色按默认文字色判定', noStyleDark.face === true && noStyleDark.self === true)
const noStyleLight = bubbleInk(null, 'light', 'default', null, {})
check('无主题浅色按默认文字色判定', noStyleLight.face === false && noStyleLight.self === true)
const darkInkStyle = { ...bubbleStyle, typography: { light: { bubble_self_ink: '#111827' }, dark: {} } }
const darkInkMode = bubbleInk(darkInkStyle, 'light', 'custom', null, { bubble_ink: '#0B1220' })
check('显式深色字按浅底处理', darkInkMode.face === false && darkInkMode.self === false)
const customBubbleInk = bubbleInk(style, 'light', 'custom', null, { bubble_ink: '#0B1220' })
check('自定义色覆盖 bubble_ink 时自己气泡按浅底处理', customBubbleInk.self === false)
const pluginBubbleInk = bubbleInk(style, 'light', 'plugin', { light: { bubble_ink: '#0B1220' }, dark: {}, errors: [] }, {})
check('配色插件覆盖 bubble_ink 时自己气泡按浅底处理', pluginBubbleInk.self === false)
const styleBubbleInk = bubbleInk(
  { ...style, colors: { ...style.colors, light: { ...style.colors.light, bubble_ink: '#111827' } } },
  'light', 'default', null, {},
)
check('主题推荐配色覆盖 bubble_ink 时自己气泡按浅底处理', styleBubbleInk.self === false)
const fixedInk = bubbleInk(
  { ...style, typography: { light: { bubble_self_ink: '$bubble-ink' }, dark: {} } },
  'light', 'custom', null, { bubble_ink: '#0B1220' },
)
check('显式引用 bubble-ink 跟随颜色来源', fixedInk.self === false)
check('气泡背景层使用圆角变量', /\.bubble-face\s*\{[^}]*border-radius:\s*var\(--tw-bubble-face-radius\)/.test(css) && /\.bubble-self\s*\{[^}]*border-radius:\s*var\(--tw-bubble-self-radius\)/.test(css))
check('气泡正文排版由变量控制', /\.bubble-content\s*\{[^}]*font-family:\s*var\(--tw-bubble-font-family\)[^}]*font-size:\s*var\(--tw-bubble-font-size\)[^}]*font-weight:\s*var\(--tw-bubble-font-weight\)[^}]*line-height:\s*var\(--tw-bubble-line-height\)/.test(css))

// ── 4.2 主题预览变量 ──
const previewStyle = {
  ...bubbleStyle,
  material: {
    light: {
      ...(bubbleStyle.material?.light || {}),
      bubble_self_bg: '#123456',
      elev_md: '0 2px 8px rgb(0 0 0 / 0.2)',
    },
    dark: { ...(bubbleStyle.material?.dark || {}) },
  },
  colors: {
    light: { primary_500: '#9A4E30', primary_600: '#7A3A22', bubble: '#9A4E30' },
    dark: { primary_500: '#A8643F', primary_600: '#8A4F31', bubble: '#8A4F31' },
  },
}
const defaultPreview = apply.computeStylePreviewVars({ ...baseInput, style: null })
same('预览：缺省圆角回退核心', defaultPreview['--tw-bubble-face-radius'], types.CORE_MATERIAL.light.bubble_face_radius)
same('预览：缺省排版回退核心', defaultPreview['--tw-bubble-font-size'], '14px')
same('预览：缺省文字色引用核心结构色', defaultPreview['--tw-bubble-face-ink-rgb'], 'var(--tw-text-primary)')
same('预览：缺省配色回退核心', defaultPreview['--tw-primary-500'], '139 92 246')
same('预览：缺省阴影档位回退核心', defaultPreview['--tw-elev-md'], types.CORE_MATERIAL.light.elev_md)
same('预览：缺省滚动条回退核心滑块色', defaultPreview['--tw-scrollbar-thumb'], '203 213 225')
same('预览：缺省滚动条宽度回退核心', defaultPreview['--scrollbar-w'], '5px')
same('预览：缺省列表行距回退核心', [defaultPreview['--tw-list-row-px'], defaultPreview['--tw-list-row-py']], ['12px', '8px'])
same('预览：缺省列表分隔线引用结构色', defaultPreview['--tw-list-divider'], 'rgb(var(--tw-border) / 0.5)')
check('核心默认：滚动条滑块色与 index.css 一致', tripletToHex(rootVars['scrollbar-thumb']) === types.CORE_SCROLLBAR.light.thumb.toLowerCase() && tripletToHex(darkVars['scrollbar-thumb-hover']) === types.CORE_SCROLLBAR.dark.thumb_hover.toLowerCase())
check('核心默认：列表行距与 index.css 一致', parseFloat(rootVars['list-row-px']) * 16 + 'px' === types.CORE_LISTS.light.row_padding_x && parseFloat(rootVars['list-row-py']) * 16 + 'px' === types.CORE_LISTS.light.row_padding_y)
const previewChromeVars = apply.computeStylePreviewVars({
  ...baseInput,
  style: {
    ...previewStyle,
    scrollbar: { light: { thumb: '#123456', width: '8px', thumb_radius: '0' }, dark: {} },
    lists: { light: { row_padding_x: '18px', row_padding_y: '10px', divider: 'transparent', active_bar_width: '3px' }, dark: {} },
  },
})
same('预览：滚动条覆盖滑块色', previewChromeVars['--tw-scrollbar-thumb'], '18 52 86')
same('预览：滚动条覆盖宽度', previewChromeVars['--scrollbar-w'], '8px')
same('预览：滚动条覆盖圆角', previewChromeVars['--tw-scrollbar-radius'], '0')
same('预览：列表覆盖行内边距', previewChromeVars['--tw-list-row-px'], '18px')
same('预览：列表覆盖分隔线', previewChromeVars['--tw-list-divider'], 'transparent')
same('预览：列表覆盖指示条宽度', previewChromeVars['--tw-list-active-bar-w'], '3px')
const stylePreviewVars = apply.computeStylePreviewVars({ ...baseInput, style: previewStyle })
same('预览：圆角来自主题', stylePreviewVars['--tw-bubble-face-radius'], '18px 18px 4px 18px')
same('预览：排版来自主题', stylePreviewVars['--tw-bubble-font-size'], '15px')
check('预览：字体栈来自主题', (stylePreviewVars['--tw-bubble-font-family'] || '').includes('serif'))
same('预览：推荐配色写入', stylePreviewVars['--tw-primary-500'], '154 78 48')
same('预览：自身阴影来自主题', stylePreviewVars['--tw-elev-md'], '0 2px 8px rgb(0 0 0 / 0.2)')
same('预览：未声明材质回退核心', stylePreviewVars['--tw-bubble-face-shadow'], types.CORE_MATERIAL.light.bubble_face_shadow)
check('预览：材质变量完整', [...types.MATERIAL_KEYS].every((key) => typeof stylePreviewVars['--tw-' + key.replace(/_/g, '-')] === 'string'))
const previewCustom = apply.computeStylePreviewVars({
  ...baseInput,
  style: previewStyle,
  appearance: { ...baseInput.appearance, color_mode: 'custom' },
  customColors: { primary_500: '#123456' },
})
same('预览：自定义色覆盖主题推荐', previewCustom['--tw-primary-500'], '18 52 86')
same('预览：未覆盖色保留主题推荐', previewCustom['--tw-primary-600'], '122 58 34')
const previewPalette = apply.computeStylePreviewVars({
  ...baseInput,
  style: previewStyle,
  appearance: { ...baseInput.appearance, color_mode: 'plugin' },
  palette: { light: { primary_500: '#222222', bubble: '#333333' }, dark: {}, errors: [] },
})
same('预览：配色插件覆盖', previewPalette['--tw-primary-500'], '34 34 34')
same('预览：配色插件未覆盖项保留主题推荐', previewPalette['--tw-primary-600'], '122 58 34')
const previewDark = apply.computeStylePreviewVars({ ...baseInput, theme: 'dark', style: previewStyle })
same('预览：暗色主题使用暗色排版', previewDark['--tw-bubble-font-size'], '13px')
same('预览：暗色主题未声明圆角回退核心', previewDark['--tw-bubble-face-radius'], types.CORE_MATERIAL.dark.bubble_face_radius)
const previewInvalid = apply.computeStylePreviewVars({
  ...baseInput,
  style: { ...previewStyle, errors: ['bad'] },
})
same('预览：无效主题回退核心圆角', previewInvalid['--tw-bubble-face-radius'], types.CORE_MATERIAL.light.bubble_face_radius)
same('预览：无效主题回退核心配色', previewInvalid['--tw-primary-500'], '139 92 246')

// ── 4.2.1 主题美术资源 ──
const artStyle = {
  ...style,
  art: {
    light: {
      far: { path: 'assets/light-far.webp', bytes: 1024, hash: 'abc123' },
      birds: { path: 'assets/people/birds.png', bytes: 64, hash: 'h2' },
      bad: { path: '../style.json', hash: 'x' },
      missing: { hash: 'y' },
    },
    dark: {
      far: { path: 'assets/dark-far.webp', bytes: 1024, hash: 'd1' },
      birds: { path: 'assets/people/birds.png', bytes: 64, hash: 'h2' },
    },
  },
}
const artVars = apply.computeAppearanceVars({
  ...baseInput,
  style: artStyle,
  stylePluginId: 'skin-ink',
  artBase: '/api',
})
same('美术资源：按当前模式写入变量', artVars['--theme-art-far'], 'url("/api/plugins/skin-ink/art/assets/light-far.webp?v=abc123")')
same('美术资源：嵌套路径保留斜杠', artVars['--theme-art-birds'], 'url("/api/plugins/skin-ink/art/assets/people/birds.png?v=h2")')
check('美术资源：跳过越界与缺失路径', artVars['--theme-art-bad'] === undefined && artVars['--theme-art-missing'] === undefined)
const artDarkVars = apply.computeAppearanceVars({
  ...baseInput,
  theme: 'dark',
  style: artStyle,
  stylePluginId: 'skin-ink',
  artBase: 'https://example.test/api/',
})
same('美术资源：深色模式使用深色资源', artDarkVars['--theme-art-far'], 'url("https://example.test/api/plugins/skin-ink/art/assets/dark-far.webp?v=d1")')
check('美术资源：未提供插件 id 不写变量', apply.computeAppearanceVars({ ...baseInput, style: artStyle, artBase: '/api' })['--theme-art-far'] === undefined)
const artPreviewVars = apply.computeStylePreviewVars({
  ...baseInput,
  style: { ...previewStyle, art: artStyle.art },
  stylePluginId: 'skin-ink',
  artBase: 'http://127.0.0.1:5227/api',
})
same('预览：美术资源使用绝对地址', artPreviewVars['--theme-art-far'], 'url("http://127.0.0.1:5227/api/plugins/skin-ink/art/assets/light-far.webp?v=abc123")')
const artPreviewDark = apply.computeStylePreviewVars({
  ...baseInput,
  theme: 'dark',
  style: { ...previewStyle, art: artStyle.art },
  stylePluginId: 'skin-ink',
  artBase: 'http://127.0.0.1:5227/api',
})
same('预览：深色美术资源使用深色模式', artPreviewDark['--theme-art-far'], 'url("http://127.0.0.1:5227/api/plugins/skin-ink/art/assets/dark-far.webp?v=d1")')


// ── 4.3 主题表面与形状 ──
for (const name of [
  'sidebar', 'chatlist', 'contacts', 'list-hover', 'list-active', 'list-active-border', 'list-active-ink',
  'table-head-light', 'table-zebra-light', 'table-hover-light', 'table-border-light',
  'table-head-dark', 'table-zebra-dark', 'table-hover-dark', 'table-border-dark',
  'table-head', 'table-zebra', 'table-hover', 'table-border',
]) {
  check('表面默认变量存在于 index.css：' + name, Object.prototype.hasOwnProperty.call(rootVars, name))
}
check('表格默认变量由主题主色推导', rootCss.includes('--tw-table-head-light: rgb(var(--tw-primary-100));') && rootCss.includes('--tw-table-zebra-dark: rgb(var(--tw-primary-800) / 0.5);') && rootCss.includes('--tw-table-hover-dark: rgb(var(--tw-primary-600) / 0.8);'))
check('表格斑马纹规则只有一份', (css.match(/\.markdown-table-wrapper tbody tr:nth-child\(even\)/g) || []).length === 1)
check('表格悬停使用独立高亮层', /\.markdown-table-wrapper tbody tr:hover\s*\{[\s\S]*?background-image:\s*linear-gradient\(/.test(css))

// 主题未声明 surfaces.table_* 时，按该模式色阶推导；深色套取深色模式色阶，不受当前明暗影响。
const derivedTableVars = apply.computeAppearanceVars({ ...baseInput, style: { ...style, surfaces: undefined } })
same('表格推导：浅色表头取 primary-100', derivedTableVars['--tw-table-head-light'], 'rgb(237 233 254)')
same('表格推导：浅色斑马纹取 primary-50', derivedTableVars['--tw-table-zebra-light'], 'rgb(245 243 255)')
same('表格推导：深色表头取深色 primary-900', derivedTableVars['--tw-table-head-dark'], 'rgb(76 29 149)')
same('表格推导：深色斑马纹取深色 primary-800 半透明', derivedTableVars['--tw-table-zebra-dark'], 'rgb(91 33 182 / 0.5)')
same('表格推导：深色悬停取深色 primary-600 高亮层', derivedTableVars['--tw-table-hover-dark'], 'rgb(124 58 237 / 0.8)')
const greenStyle = {
  ...style,
  colors: {
    light: { primary_50: '#F3F9F5', primary_100: '#E3F0E7' },
    dark: { primary_600: '#346544', primary_800: '#23432E', primary_900: '#1A3222' },
  },
}
const greenTableVars = apply.computeAppearanceVars({ ...baseInput, style: greenStyle })
same('表格推导：绿色主题浅色表头跟随主色', greenTableVars['--tw-table-head-light'], 'rgb(227 240 231)')
same('表格推导：绿色主题深色表头取深色色阶', greenTableVars['--tw-table-head-dark'], 'rgb(26 50 34)')
same('表格推导：绿色主题斑马纹跟随主色', greenTableVars['--tw-table-zebra-dark'], 'rgb(35 67 46 / 0.5)')

const surfaceStyle = {
  ...style,
  surfaces: {
    light: {
      sidebar: '#111111', chatlist: '#222222', contacts: '#333333',
      list_hover: '#444444', list_active: '#555555', list_active_border: '#666666', list_active_ink: '#777777',
      table_head: '#888888', table_zebra: '#999999', table_hover: '#aaaaaa', table_border: '#bbbbbb',
    },
    dark: {
      sidebar: '#121212', table_head: '#272727', table_zebra: '#282828',
      table_hover: '#292929', table_border: '#2a2a2a', list_active_ink: '#dddddd',
    },
  },
  shapes: { control_radius: '4px', card_radius: '10px', dialog_radius: '14px' },
}
const surfaceVars = apply.computeAppearanceVars({ ...baseInput, style: surfaceStyle })
same('表面：侧栏写入', surfaceVars['--tw-sidebar'], '#111111')
same('表面：会话列表写入', surfaceVars['--tw-chatlist'], '#222222')
same('表面：通讯录写入', surfaceVars['--tw-contacts'], '#333333')
same('表面：列表悬停写入', surfaceVars['--tw-list-hover'], '#444444')
same('表面：列表选中写入', surfaceVars['--tw-list-active'], '#555555')
same('表面：列表选中描边写入', surfaceVars['--tw-list-active-border'], '#666666')
same('表面：列表选中文字写入', surfaceVars['--tw-list-active-ink'], '#777777')
same('表面：表格浅色套写入', surfaceVars['--tw-table-head-light'], '#888888')
same('表面：表格深色套写入', surfaceVars['--tw-table-head-dark'], '#272727')
same('表面：表格斑马纹双主题写入', surfaceVars['--tw-table-zebra-light'], '#999999')
same('表面：表格悬停深色写入', surfaceVars['--tw-table-hover-dark'], '#292929')
same('表面：表格边框浅色写入', surfaceVars['--tw-table-border-light'], '#bbbbbb')
same('形状：控件圆角写入', surfaceVars['--r-control'], '4px')
same('形状：卡片圆角写入', surfaceVars['--r-card'], '10px')
same('形状：弹窗圆角写入', surfaceVars['--r-dialog'], '14px')
const darkSurfaceVars = apply.computeAppearanceVars({ ...baseInput, theme: 'dark', style: surfaceStyle })
same('表面：深色主题侧栏取深色值', darkSurfaceVars['--tw-sidebar'], '#121212')
same('表面：深色主题列表文字取深色值', darkSurfaceVars['--tw-list-active-ink'], '#dddddd')
same('表面：浅色表格套在深色主题下仍写入', darkSurfaceVars['--tw-table-head-light'], '#888888')
const refSurfaceVars = apply.computeAppearanceVars({
  ...baseInput,
  style: {
    ...style,
    surfaces: { light: { sidebar: '$surface', list_active_border: 'transparent' }, dark: {} },
  },
})
same('表面：颜色引用展开', refSurfaceVars['--tw-sidebar'], 'rgb(var(--tw-surface))')
same('表面：transparent 原样写入', refSurfaceVars['--tw-list-active-border'], 'transparent')
const previewShapeVars = apply.computeStylePreviewVars({
  ...baseInput,
  style: { ...previewStyle, shapes: { card_radius: '10px' } },
})
same('预览：形状变量透传', previewShapeVars['--r-card'], '10px')

// ── 4.4 滚动条、列表与页面级主题 ──
for (const name of [
  'scrollbar-thumb', 'scrollbar-thumb-hover', 'scrollbar-track', 'scrollbar-radius',
  'list-row-px', 'list-row-py', 'list-divider', 'list-active-bar-w',
]) {
  check('主题默认变量存在于 index.css：' + name, Object.prototype.hasOwnProperty.call(rootVars, name))
}
check('滚动条宽度与默认圆角由 index.css 提供', /--scrollbar-w\s*:\s*5px/.test(rootCss) && /--tw-scrollbar-radius\s*:\s*calc\(var\(--scrollbar-w\) \/ 2\)/.test(rootCss))
check('滚动条轨道使用主题变量', /::-webkit-scrollbar-track\s*\{\s*background-color:\s*var\(--tw-scrollbar-track\)/.test(css))
check('滚动条滑块圆角使用主题变量', /::-webkit-scrollbar-thumb\s*\{[\s\S]*?border-radius:\s*var\(--tw-scrollbar-radius\)/.test(css))
check('Firefox 滚动条回退只在标准属性生效时启用', /@supports \(-moz-appearance: none\)\s*\{\s*html\s*\{\s*scrollbar-color:/.test(css))
check('列表语义类存在', ['.list-row {', '.list-active-bar {', '.list-active-bar.is-active {', '.list-divide > * + * {', '.list-divider-b {'].every((sel) => css.includes(sel)))
const themedStyle = {
  ...style,
  scrollbar: {
    light: { thumb: '#CBD5E1', track: '$surface', width: '6px', thumb_radius: '3px' },
    dark: { thumb: '#4a4270', thumb_hover: '#665C94', width: '8px' },
  },
  lists: {
    light: { row_padding_x: '16px', row_padding_y: '12px', divider: '$border', active_bar_width: '0' },
    dark: { divider: 'transparent', active_bar_width: '3px' },
  },
  pages: {
    chat: {
      light: { canvas: '#F5F0E6', surface: '#FFFCF5', sidebar: '$surface', chatlist: 'transparent' },
      dark: { canvas: '#171310', list_hover: '$elevated' },
    },
    settings: { light: { list_active: '#EEEEEE' } },
  },
}
const themedVars = apply.computeAppearanceVars({ ...baseInput, style: themedStyle })
same('滚动条：滑块转三元组', themedVars['--tw-scrollbar-thumb'], '203 213 225')
same('滚动条：未声明悬停色沿用滑块色', themedVars['--tw-scrollbar-thumb-hover'], '203 213 225')
same('滚动条：轨道引用展开', themedVars['--tw-scrollbar-track'], 'rgb(var(--tw-surface))')
same('滚动条：宽度写入 --scrollbar-w', themedVars['--scrollbar-w'], '6px')
same('滚动条：滑块圆角写入', themedVars['--tw-scrollbar-radius'], '3px')
const darkThemedVars = apply.computeAppearanceVars({ ...baseInput, theme: 'dark', style: themedStyle })
same('滚动条：深色主题取深色值', darkThemedVars['--tw-scrollbar-thumb'], '74 66 112')
same('滚动条：深色主题悬停色写入', darkThemedVars['--tw-scrollbar-thumb-hover'], '102 92 148')
same('滚动条：深色主题宽度写入', darkThemedVars['--scrollbar-w'], '8px')
same('列表：行左内边距写入', themedVars['--tw-list-row-px'], '16px')
same('列表：行右内边距写入', themedVars['--tw-list-row-py'], '12px')
same('列表：分隔线引用展开', themedVars['--tw-list-divider'], 'rgb(var(--tw-border))')
same('列表：选中指示条宽度写入', themedVars['--tw-list-active-bar-w'], '0')
same('列表：深色透明分隔线写入', darkThemedVars['--tw-list-divider'], 'transparent')
same('列表：深色指示条宽度写入', darkThemedVars['--tw-list-active-bar-w'], '3px')
same('页面：当前页结构色与表面色展开', apply.computePageVars('chat', 'light', themedStyle), {
  '--tw-canvas': '245 240 230',
  '--tw-surface': '255 252 245',
  '--tw-sidebar': 'rgb(var(--tw-surface))',
  '--tw-chatlist': 'transparent',
})
same('页面：深色主题取深色值', apply.computePageVars('chat', 'dark', themedStyle), {
  '--tw-canvas': '23 19 16',
  '--tw-list-hover': 'rgb(var(--tw-elevated))',
})
same('页面：未声明页面返回空对象', apply.computePageVars('admin', 'light', themedStyle), {})
same('页面：无页面标识返回空对象', apply.computePageVars(null, 'light', themedStyle), {})
same('页面：无效主题返回空对象', apply.computePageVars('chat', 'light', { ...themedStyle, errors: ['bad'] }), {})
same('页面：只返回该页声明的字段', apply.computePageVars('settings', 'light', themedStyle), { '--tw-list-active': '#eeeeee' })
same('路径：群聊与私信归入 chat', [
  pages.pageIdFromPath('/chat'), pages.pageIdFromPath('/chat/gm/3'),
  pages.pageIdFromPath('/dm/9'), pages.pageIdFromPath('/chat/dm/abc'),
], ['chat', 'chat', 'chat', 'chat'])
same('路径：通讯录包含旧地址', [pages.pageIdFromPath('/list'), pages.pageIdFromPath('/friends')], ['contacts', 'contacts'])
same('路径：页面标识按顶层路由划分', [
  pages.pageIdFromPath('/agents/12'), pages.pageIdFromPath('/worlds/3/design'),
  pages.pageIdFromPath('/worlds'), pages.pageIdFromPath('/world-view/3'),
  pages.pageIdFromPath('/market/publish'), pages.pageIdFromPath('/manual/admin'),
  pages.pageIdFromPath('/admin/capabilities'), pages.pageIdFromPath('/dsh'),
  pages.pageIdFromPath('/instance-setup'),
], ['agents', 'world-design', 'worlds', 'world-view', 'market', 'manual', 'admin', 'admin', 'setup'])
same('路径：未知路径返回 null', pages.pageIdFromPath('/unknown'), null)

// ── 4.5 主题场景层与预览隔离 ──
check('场景层默认隐藏、固定铺满并位于内容下方', /\.theme-scene\s*\{[\s\S]*?display:\s*none;[\s\S]*?position:\s*fixed;[\s\S]*?z-index:\s*-1;/.test(css))
check('场景层在打印时隐藏', /@media print\s*\{\s*\[data-theme\] \.theme-scene\s*\{\s*display:\s*none !important;\s*\}\s*\}/.test(css))
check('外壳建立场景层叠上下文', /\.app-shell\s*\{\s*isolation:\s*isolate;\s*\}/.test(css))
check('场景与表面语义类存在', ['.theme-scene {', '.theme-scene-layer {', '.chatlist-surface {', '.contacts-surface {'].every((sel) => css.includes(sel)))
const readFront = (rel) => readFileSync(fileURLToPath(new URL(rel, import.meta.url)), 'utf8')
const layoutSource = readFront('../src/components/Layout.tsx')
check('Layout 根节点带 app-shell 并挂载场景层', layoutSource.includes('app-shell') && layoutSource.includes('className="theme-scene"') && layoutSource.includes('app-main'))
check('页面壳与会话区域带主题语义类', readFront('../src/components/ui/PageShell.tsx').includes('page-canvas') && readFront('../src/components/chat/MessageList.tsx').includes('chat-canvas') && readFront('../src/components/ChatSidebar.tsx').includes('chatlist-surface') && readFront('../src/pages/ListPage.tsx').includes('contacts-surface'))
const thumbSource = readFront('../src/components/appearance/StyleThumb.tsx')
const applySource = readFront('../src/utils/appearance/apply.ts')
const storageSource = readFront('../src/utils/appearance/storage.ts')
check('美术资源变量按前缀清理', applySource.includes('startsWith(ART_VAR_PREFIX)') && applySource.includes('root.style.removeProperty(name)'))
check('首屏快照恢复主题美术变量', storageSource.includes("name.startsWith('--theme-art-')"))
check('主题预览传入插件标识与绝对资源基地址', thumbSource.includes('stylePluginId: plugin?.id') && thumbSource.includes('artBase') && thumbSource.includes('window.location.origin + base'))
check('主题预览 iframe 延迟加载', thumbSource.includes('loading="lazy"'))
check('主题缩略预览在隔离 iframe 内加载主题 CSS', thumbSource.includes('sandbox=""') && thumbSource.includes('themeCssHref') && thumbSource.includes('data-theme="preview"') && thumbSource.includes('animation:none !important'))
const pickerSource = readFront('../src/components/appearance/StylePicker.tsx')
check('主题选择器向缩略预览传入插件与选中状态', pickerSource.includes('plugin={card.plugin}') && pickerSource.includes('animate={active}'))
check('主题卡片预览使用紧凑变体', thumbSource.includes('compact = false') && pickerSource.includes('compact />'))
check('收起态会话栏默认样式存在', css.includes('.chatlist-rail-item.is-active {') && css.includes('.chatlist-rail-divider { background-color: rgb(var(--tw-border)); }'))
const sidebarSource = readFront('../src/components/ChatSidebar.tsx')
check('会话列表收起态带主题语义类', ['is-rail', 'chatlist-rail-head', 'chatlist-rail-body', 'chatlist-rail-section', 'chatlist-rail-divider', 'chatlist-rail-fold', 'chatlist-rail-item', 'chatlist-rail-unread'].every((name) => sidebarSource.includes(name)))

// ── 5. 事件绑定与来源解析 ──
const plugin = (over = {}) => ({
  id: 'fx-one', name: '特效', description: '', category: 'effect', version: '1.0.0', author: '', icon: '',
  builtin: true, global_enabled: true, user_enabled: true, effective: true, is_admin: false,
  ...over,
})
const effectPayload = (events) => ({ events, runtime: '', config_schema: {}, errors: [] })
const eventDef = { keyframes: '@keyframes x { from { opacity: 0; } to { opacity: 1; } }', animation: 'x 300ms ease-out both', duration_ms: 300 }
const plugins = [
  plugin({ id: 'fx-one', effect: effectPayload({ 'message:appear': eventDef, 'message:mention': eventDef }) }),
  plugin({ id: 'fx-off', effective: false, effect: effectPayload({ typing: eventDef }) }),
  plugin({ id: 'fx-none', effect: effectPayload({}) }),
  plugin({ id: 'skin-one', category: 'skin', style }),
  plugin({ id: 'skin-broken', category: 'skin', style: { ...style, errors: ['bad'] } }),
]
same('有效主题选择跳过无效主题插件', types.effectiveStylePlugin(plugins)?.id, 'skin-one')
check('有效配色为空', types.effectivePalettePlugin(plugins) === null)

const prefs = (effects) => ({ density: 'cozy', color_mode: 'default', effects })
same('来源：绑定插件', types.resolveEventSource('message:appear', prefs({ 'message:appear': 'fx-one' }), plugins).source, 'fx-one')
same('来源：插件未声明事件回退默认', types.resolveEventSource('typing', prefs({ typing: 'fx-one' }), plugins).source, 'default')
same('来源：插件未生效回退默认', types.resolveEventSource('typing', prefs({ typing: 'fx-off' }), plugins).source, 'default')
same('来源：关闭', types.resolveEventSource('message:appear', prefs({ 'message:appear': 'off' }), plugins).source, 'off')
same('出现模式：默认', types.resolveAppearMode(prefs({}), plugins), 'default')
same('出现模式：关闭', types.resolveAppearMode(prefs({ 'message:appear': 'off' }), plugins), 'off')
same('出现模式：插件', types.resolveAppearMode(prefs({ 'message:appear': 'fx-one' }), plugins), 'plugin')

same('绑定：整套替换', types.mergeEffectBindings(
  { 'message:appear': 'old', typing: 'off' }, 'fx-one', 'all', [], ['message:appear', 'message:mention'],
), { 'message:appear': 'fx-one', 'message:mention': 'fx-one', typing: 'off' })
same('绑定：选择性启用', types.mergeEffectBindings(
  { 'message:appear': 'old' }, 'fx-one', 'pick', ['message:mention'], ['message:appear', 'message:mention'],
), { 'message:appear': 'old', 'message:mention': 'fx-one' })
same('绑定：未勾选的原绑定清除', types.mergeEffectBindings(
  { 'message:appear': 'fx-one' }, 'fx-one', 'pick', [], ['message:appear', 'message:mention'],
), {})

// ── 6. 特效参数与迁移 ──
const schema = {
  scope: {
    type: 'select', title: '范围', default: 'ui',
    options: [{ value: 'ui', label: '界面' }, { value: 'all', label: '全部' }],
  },
  blur: { type: 'filter', title: '模糊', default: 0, min: 0, max: 20, step: 0.5, unit: 'px' },
  brightness: { type: 'filter', title: '亮度', default: 100, min: 0, max: 300, step: 1, unit: '%' },
}
same('参数默认值', types.defaultEffectParams(schema), {
  scope: 'ui', blur: { enabled: false, value: 0 }, brightness: { enabled: false, value: 100 },
})
same('参数归一化与夹紧', types.normalizeEffectParams(schema, {
  scope: 'evil', blur: { enabled: true, value: 99 }, brightness: { enabled: true, value: -5 }, bogus: 1,
}), {
  scope: 'ui', blur: { enabled: true, value: 20 }, brightness: { enabled: true, value: 0 },
})
same('旧魔视界迁移', types.migrateMagicVision({
  enabled: true, scope: 'images', filters: { blur: { enabled: true, value: 3 } },
}), {
  params: { scope: 'images', blur: { enabled: true, value: 3 } }, enabled: true,
})
check('旧魔视界空输入', types.migrateMagicVision(null) === null)

// ── 7. 特效编译与绑定解析 ──
const compiled = effects.compileEffect('fx-one', 'message:appear', eventDef)
same('编译 key', compiled.key, 'fx-one|message:appear')
same('编译时长', compiled.durationMs, 300)
check('编译含动效偏好包裹', compiled.css.startsWith('@media (prefers-reduced-motion: no-preference) {'))
check('编译重命名关键帧', compiled.css.includes('@keyframes fx-fx-one-message_appear-x'))
check('编译重命名动画引用', compiled.css.includes('animation: fx-fx-one-message_appear-x 300ms ease-out both;'))
check('编译限定作用域', compiled.css.includes('[data-fx-active="fx-one|message:appear"]'))
const bound = effects.compileBoundEffects(
  prefs({ 'message:appear': 'fx-one', typing: 'fx-off', 'message:mention': 'off' }),
  plugins,
)
same('只编译绑定且生效的事件', bound.map((item) => item.event), ['message:appear'])
same('样式表拼接', effects.buildEffectStylesheet([]), '')

// ── 8. 核心样式规则存在 ──
check('核心入场动画受根属性控制', /html\[data-effect-appear="default"\] \.msg-enter\s*\{[^}]*animation:\s*fadeIn/.test(css))
check('核心入场动画在减少动效下关闭', /@media \(prefers-reduced-motion: reduce\)[\s\S]*?html\[data-effect-appear="default"\] \.msg-enter\s*\{\s*animation:\s*none/.test(css))

// ── 10. 本地偏好应用：主题与配色同类别互斥 ──
const localPrefBase = [
  { id: 'skin-a', category: 'skin', global_enabled: true, user_enabled: true, effective: true },
  { id: 'skin-b', category: 'skin', global_enabled: true, user_enabled: false, effective: false },
  { id: 'palette-a', category: 'palette', global_enabled: true, user_enabled: true, effective: true },
  { id: 'palette-b', category: 'palette', global_enabled: true, user_enabled: false, effective: false },
  { id: 'effect-a', category: 'effect', global_enabled: true, user_enabled: true, effective: true },
]
const switchedSkin = types.applyPluginPref(localPrefBase, 'skin-b', true)
same('本地偏好：启用主题立即生效', switchedSkin.filter((p) => p.effective).map((p) => p.id), ['skin-b', 'palette-a', 'effect-a'])
check('本地偏好：同类别其它主题停用', switchedSkin.find((p) => p.id === 'skin-a').user_enabled === false)
check('本地偏好：跨类别偏好保持', switchedSkin.find((p) => p.id === 'palette-a').effective === true)
const switchedPalette = types.applyPluginPref(localPrefBase, 'palette-b', true)
same('本地偏好：启用配色立即生效', switchedPalette.filter((p) => p.effective).map((p) => p.id), ['skin-a', 'palette-b', 'effect-a'])
const globalOff = types.applyPluginPref(
  [{ ...localPrefBase[0], global_enabled: false }], 'skin-a', true,
)
check('本地偏好：全局关闭的插件不生效', globalOff[0].effective === false && globalOff[0].user_enabled === true)
const defaultStyle = types.disableStylePlugins(switchedSkin)
same('本地偏好：切回经典主题停用全部主题', defaultStyle.filter((p) => p.category === 'skin' && p.effective).map((p) => p.id), [])
check('本地偏好：切回经典主题保留其它类别', defaultStyle.find((p) => p.id === 'palette-a').effective === true)

// ── 12. 弹窗头部圆角不被主题 top-bar 覆盖 ──
const modalTopBarRule = /\.top-bar:first-child:not\(\.top-bar-nav\)\s*\{[^}]*border-start-start-radius:\s*inherit\s*!important[^}]*border-start-end-radius:\s*inherit\s*!important[^}]*\}/.exec(css)
check('弹窗头部上两角继承卡片圆角且不被主题 top-bar 覆盖', !!modalTopBarRule)

if (bad > 0) {
  console.error('外观断言失败：' + bad + ' 项')
  process.exit(1)
}
console.log('外观断言全部通过')

// ── 8. 跨端协议清单一致 ──
const backendPy = readFileSync(
  fileURLToPath(new URL('../../backend/app/utils/pure/appearance.py', import.meta.url)), 'utf8',
)
const parsePyTuple = (name) => {
  const match = new RegExp('^' + name + '[^=]*=\\s*\\(([\\s\\S]*?)\\)', 'm').exec(backendPy)
  return match ? [...match[1].matchAll(/"([^"]+)"/g)].map((item) => item[1]) : []
}
same('跨端协议清单：材质字段与后端一致', [...types.MATERIAL_KEYS], parsePyTuple('MATERIAL_KEYS'))
same('跨端协议清单：排版字段与后端一致', [...types.TYPOGRAPHY_KEYS], parsePyTuple('TYPOGRAPHY_KEYS'))
same('跨端协议清单：表面字段与后端一致', [...types.SURFACE_KEYS], parsePyTuple('SURFACE_KEYS'))
same('跨端协议清单：形状字段与后端一致', [...types.SHAPE_KEYS], parsePyTuple('SHAPE_KEYS'))
same('跨端协议清单：滚动条字段与后端一致', [...types.SCROLLBAR_KEYS], parsePyTuple('SCROLLBAR_KEYS'))
same('跨端协议清单：列表字段与后端一致', [...types.LIST_KEYS], parsePyTuple('LIST_KEYS'))
same('跨端协议清单：页面标识与后端一致', [...pages.PAGE_IDS], parsePyTuple('PAGE_KEYS'))
same('跨端协议清单：页面结构色字段与后端一致', [...pages.PAGE_TOKEN_KEYS], parsePyTuple('STRUCT_KEYS'))
same('跨端协议清单：页面表面字段与后端一致', [...pages.PAGE_SURFACE_KEYS], parsePyTuple('PAGE_SURFACE_KEYS'))
same('跨端协议清单：字体枚举与后端一致', Object.keys(bubble.BUBBLE_FONT_FAMILIES), parsePyTuple('FONT_FAMILIES'))
const stepsMap = {}
for (const match of backendPy.matchAll(/_(STEPS_FULL|STEPS_SHORT)\s*=\s*\(([^)]*)\)/g)) {
  stepsMap[match[1]] = [...match[2].matchAll(/\d+/g)].map((item) => Number(item[0]))
}
const backendColorKeys = []
for (const match of backendPy.matchAll(/"(\w+)":\s*_(STEPS_FULL|STEPS_SHORT)/g)) {
  for (const step of stepsMap[match[2]] || []) backendColorKeys.push(match[1] + '_' + step)
}
backendColorKeys.push('bubble', 'bubble_ink', 'bubble_glow')
same('跨端协议清单：颜色组键与后端一致', [...types.COLOR_GROUP_KEYS], backendColorKeys)
const pyConst = (name) => {
  const match = new RegExp('^' + name + '\\s*=\\s*(.+)$', 'm').exec(backendPy)
  return match ? match[1].split('#')[0].trim() : ''
}
same('跨端协议清单：美术资源后缀与后端一致', [...types.ART_ASSET_SUFFIXES], parsePyTuple('ART_ASSET_SUFFIXES'))
same('跨端协议清单：美术资源目录与后端一致', pyConst('ART_ASSET_DIR'), '"' + 'assets' + '"')
same('跨端协议清单：美术资源键数上限与后端一致', pyConst('ART_MAX_KEYS'), String(types.ART_MAX_KEYS))
same('跨端协议清单：美术资源单张上限与后端一致', pyConst('ART_MAX_FILE_BYTES'), '2 * 1024 * 1024')
same('跨端协议清单：美术资源总量上限与后端一致', pyConst('ART_MAX_TOTAL_BYTES'), '16 * 1024 * 1024')
check('跨端协议清单：美术资源路径上限与前端一致', pyConst('ART_MAX_PATH_LEN') === '160' && types.ART_PATH_RE.test('assets/a.webp') && !types.ART_PATH_RE.test('assets/../a.webp'))

// ── 9. 插件列表去重 ──
const pluginA = { id: 'a', name: 'A', icon: 'Palette', category: 'skin', effective: true }
const pluginB = { id: 'b', name: 'B', icon: 'Palette', category: 'skin', effective: false }
check('插件列表去重：相同内容视为一致', types.samePluginList([pluginA, pluginB], [{ ...pluginA }, { ...pluginB }]))
check('插件列表去重：字段变化视为不一致', !types.samePluginList([pluginA], [{ ...pluginA, effective: false }]))
check('插件列表去重：长度变化视为不一致', !types.samePluginList([pluginA], [pluginA, pluginB]))
