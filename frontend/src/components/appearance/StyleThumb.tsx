/**
 * 主题缩略预览：用主题自己的场景、结构色、材质、排版、滚动条、列表与推荐配色绘制
 * 两条消息气泡、列表行、滚动条与配色点；compact 变体不显示列表行与滚动条。
 *
 * 主题卡片在 iframe 内加载该主题的 theme.css 并绘制 .theme-scene，iframe 隔离主题样式；
 * 未选中卡片不播放动画，选中卡片保留动画。经典主题只按变量绘制。
 * 变量由 computeStylePreviewVars 计算：主题缺省字段回退核心默认值，自定义色与配色插件
 * 按当前颜色来源覆盖推荐配色；文字样本使用当前语言。
 */
import { useMemo, type CSSProperties } from 'react'
import { useAppearance } from '../../context/AppearanceContext'
import { useTheme } from '../../context/ThemeContext'
import { useT } from '../../i18n/I18nContext'
import { getApiBaseUrl } from '../../api/baseUrl'
import { computeStylePreviewVars } from '../../utils/appearance/apply'
import { themeCssHref } from '../../utils/appearance/themeCss'
import { effectivePalettePlugin, type StylePayload } from '../../utils/appearance/types'

interface ScenePlugin {
  id: string
  theme_css_hash?: string
}

/** 将变量表序列化为 CSS 声明；转义小于号，避免变量值提前闭合 style 元素。 */
function varsToCss(vars: Record<string, string>): string {
  return Object.entries(vars)
    .map(([name, value]) => `${name}:${String(value).replace(/</g, '\\3c ')}`)
    .join(';')
}

/** 生成缩略场景文档：iframe 内只有 .theme-scene 与场景层，主题 CSS 由浏览器按 URL 缓存加载。 */
function sceneDocument(vars: Record<string, string>, dark: boolean, href: string, animate: boolean): string {
  const motion = animate ? '' : '*,*::before,*::after{animation:none !important;transition:none !important}'
  const safeHref = href.replace(/"/g, '&quot;')
  return '<!doctype html><html data-theme="preview" class="' + (dark ? 'dark' : '') + '"><head><meta charset="utf-8">'
    + '<style>:root{' + varsToCss(vars) + '}html,body{margin:0;width:100%;height:100%;background:rgb(var(--tw-canvas));overflow:hidden}'
    + '.app-shell{position:relative;width:100%;height:100%;isolation:isolate}'
    + '.theme-scene{display:none;position:fixed;inset:0;z-index:0;overflow:hidden;pointer-events:none}'
    + '.theme-scene-layer{position:absolute;inset:0;pointer-events:none}' + motion + '</style>'
    + '<link rel="stylesheet" href="' + safeHref + '"></head><body><div class="app-shell"><div class="theme-scene" aria-hidden="true">'
    + '<div class="theme-scene-layer"></div><div class="theme-scene-layer"></div><div class="theme-scene-layer"></div></div></div></body></html>'
}

function bubbleTextStyle(ink: string): CSSProperties {
  return {
    color: ink,
    fontFamily: 'var(--tw-bubble-font-family)',
    fontSize: 'var(--tw-bubble-font-size)',
    fontWeight: 'var(--tw-bubble-font-weight)' as unknown as CSSProperties['fontWeight'],
    lineHeight: 'var(--tw-bubble-line-height)',
  }
}

interface StyleThumbProps {
  style?: StylePayload | null
  /** 提供主题插件时，在 iframe 内加载主题 CSS 并绘制场景层。 */
  plugin?: ScenePlugin | null
  /** 当前选中的主题播放场景动画，其余主题使用静态画面。 */
  animate?: boolean
  /** 紧凑变体：不显示列表行与滚动条，只保留消息气泡与配色点。 */
  compact?: boolean
}

export default function StyleThumb({ style, plugin, animate = false, compact = false }: StyleThumbProps) {
  const { theme } = useTheme()
  const { appearance, plugins, appliedColors } = useAppearance()
  const t = useT()
  const palette = effectivePalettePlugin(plugins)?.palette ?? null
  // 预览 iframe 的文档地址是 about:srcdoc，美术资源地址需要带 origin 才能加载。
  const artBase = useMemo(() => {
    const base = getApiBaseUrl()
    if (typeof window === 'undefined') return base
    return /^https?:\/\//.test(base) ? base : window.location.origin + base
  }, [])
  const vars = useMemo(() => computeStylePreviewVars({
    theme,
    appearance,
    style: style ?? null,
    palette,
    customColors: appliedColors,
    stylePluginId: plugin?.id,
    artBase,
  }), [theme, appearance, style, palette, appliedColors, plugin?.id, artBase])
  const sceneDoc = useMemo(() => {
    if (!plugin?.id || !plugin.theme_css_hash) return ''
    const raw = themeCssHref(plugin.id, plugin.theme_css_hash)
    const href = typeof window !== 'undefined' && raw.startsWith('/') ? window.location.origin + raw : raw
    return sceneDocument(vars, theme === 'dark', href, animate)
  }, [plugin?.id, plugin?.theme_css_hash, theme, vars, animate])
  const hasScene = sceneDoc !== ''
  const surfaceStyle: CSSProperties = hasScene
    ? (vars as CSSProperties)
    : { ...(vars as CSSProperties), background: 'rgb(var(--tw-canvas))' }
  const faceStyle: CSSProperties = {
    background: 'var(--tw-bubble-face-bg)',
    border: 'var(--tw-bubble-face-border)',
    boxShadow: 'var(--tw-bubble-face-shadow)',
    borderRadius: 'var(--tw-bubble-face-radius)',
    ...bubbleTextStyle('rgb(var(--tw-bubble-face-ink-rgb))'),
  }
  const selfStyle: CSSProperties = {
    background: 'var(--tw-bubble-self-bg)',
    border: 'var(--tw-bubble-self-border)',
    boxShadow: 'var(--tw-bubble-self-shadow)',
    borderRadius: 'var(--tw-bubble-self-radius)',
    ...bubbleTextStyle('rgb(var(--tw-bubble-self-ink-rgb))'),
  }
  // 列表行展示选中态：背景使用 elevated，左侧指示条使用主色，内边距读取 lists 变量。
  const listRowStyle: CSSProperties = {
    padding: 'var(--tw-list-row-py) var(--tw-list-row-px)',
    background: hasScene ? 'rgb(var(--tw-elevated) / .82)' : 'rgb(var(--tw-elevated))',
    borderLeft: 'var(--tw-list-active-bar-w) solid rgb(var(--tw-primary-400))',
  }
  const listBoxStyle: CSSProperties = {
    background: hasScene ? 'rgb(var(--tw-surface) / .72)' : 'rgb(var(--tw-surface))',
    borderRadius: '8px',
  }

  return (
    <div
      aria-hidden="true"
      className="relative rounded-card border border-border overflow-hidden select-none"
      style={surfaceStyle}
    >
      {hasScene && (
        <iframe
          title=""
          aria-hidden="true"
          tabIndex={-1}
          sandbox=""
          loading="lazy"
          srcDoc={sceneDoc}
          className="pointer-events-none absolute inset-0 h-full w-full border-0"
        />
      )}
      <div className={`relative flex flex-col ${compact ? 'p-2.5 gap-1.5' : 'p-3 gap-2'}`}>
        <div className="flex items-start gap-1.5 min-w-0">
          <span
            className="w-4 h-4 rounded-full shrink-0 block mt-0.5"
            style={{ background: 'rgb(var(--tw-primary-500))' }}
          />
          <span className={`${compact ? 'px-2 py-1' : 'px-2.5 py-1.5'} max-w-[78%] truncate block`} style={faceStyle}>
            {t('appearance:stylePreviewFace')}
          </span>
        </div>
        <div className="flex justify-end min-w-0">
          <span className={`${compact ? 'px-2 py-1' : 'px-2.5 py-1.5'} max-w-[78%] truncate block`} style={selfStyle}>
            {t('appearance:stylePreviewSelf')}
          </span>
        </div>
        <div className={compact ? 'hidden' : 'flex items-stretch gap-2'}>
          <div
            className="flex-1 min-w-0 overflow-hidden border border-border/60"
            style={listBoxStyle}
          >
            <div className="flex items-center gap-1.5" style={listRowStyle}>
              <span className="w-3 h-3 rounded-full block shrink-0" style={{ background: 'rgb(var(--tw-primary-500))' }} />
              <span className="h-1.5 w-10 rounded-full block" style={{ background: 'rgb(var(--tw-text-secondary))' }} />
              <span className="h-1 w-6 rounded-full block ml-auto" style={{ background: 'rgb(var(--tw-text-muted))' }} />
            </div>
          </div>
          <span
            className="relative shrink-0 block overflow-hidden"
            style={{
              width: 'var(--scrollbar-w)',
              background: 'var(--tw-scrollbar-track)',
              borderRadius: 'var(--tw-scrollbar-radius)',
            }}
          >
            <span
              className="absolute left-0 right-0 top-0.5 h-3/5 block"
              style={{ background: 'rgb(var(--tw-scrollbar-thumb))', borderRadius: 'var(--tw-scrollbar-radius)' }}
            />
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <span className="w-2 h-2 rounded-full block" style={{ background: 'rgb(var(--tw-primary-500))' }} />
          <span className="w-2 h-2 rounded-full block" style={{ background: 'rgb(var(--tw-accent-500))' }} />
          <span className="w-2 h-2 rounded-full block" style={{ background: 'rgb(var(--tw-rose-500))' }} />
          <span className="h-1 w-6 rounded-full block ml-auto" style={{ background: 'rgb(var(--tw-text-muted))' }} />
        </div>
      </div>
    </div>
  )
}
