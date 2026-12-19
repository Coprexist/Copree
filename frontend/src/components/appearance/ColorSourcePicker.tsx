/**
 * 配色来源：默认、自定义（调色台）与配色插件。
 *
 * 配色插件同一时刻只生效一个；自定义模式下调色台就地展开。
 */
import { useAppearance } from '../../context/AppearanceContext'
import { useTheme } from '../../context/ThemeContext'
import { useT } from '../../i18n/I18nContext'
import { normalizeHex } from '../../utils/appearance/contrast'
import {
  effectivePalettePlugin,
  paletteUsable,
  type ColorMode,
  type PluginView,
  type ThemeMode,
} from '../../utils/appearance/types'
import { Button } from '../ui'
import PaletteStudio from './PaletteStudio'

const SOURCES: { id: ColorMode; titleKey: string; descKey: string }[] = [
  { id: 'default', titleKey: 'appearance:colorDefault', descKey: 'appearance:colorDefaultDesc' },
  { id: 'custom', titleKey: 'appearance:colorCustom', descKey: 'appearance:colorCustomDesc' },
  { id: 'plugin', titleKey: 'appearance:colorPlugin', descKey: 'appearance:colorPluginDesc' },
]

function paletteDot(palette: Record<string, string> | undefined, key: string, fallbackVar: string): string {
  const hex = normalizeHex(palette?.[key])
  return hex || 'rgb(var(--tw-' + fallbackVar + '))'
}

function PaletteDots({ plugin, theme }: { plugin: PluginView; theme: ThemeMode }) {
  const colors = plugin.palette?.[theme] || {}
  const dots: [string, string][] = [
    [paletteDot(colors, 'primary_500', 'primary-500'), 'primary'],
    [paletteDot(colors, 'accent_500', 'accent-500'), 'accent'],
    [paletteDot(colors, 'mint_500', 'mint-500'), 'mint'],
    [paletteDot(colors, 'rose_500', 'rose-500'), 'rose'],
    [paletteDot(colors, 'bubble', 'bubble'), 'bubble'],
  ]
  return (
    <span aria-hidden="true" className="flex -space-x-1">
      {dots.map(([background, key]) => (
        <span key={key} className="w-3.5 h-3.5 rounded-full border border-surface block" style={{ background }} />
      ))}
    </span>
  )
}

export default function ColorSourcePicker() {
  const t = useT()
  const { theme } = useTheme()
  const { appearance, plugins, setColorMode, selectPalette, stopPalette, pendingPluginOp } = useAppearance()
  const mode = appearance.color_mode
  const pendingPalette = pendingPluginOp?.kind === 'palette' ? pendingPluginOp.id : null
  const activePalette = effectivePalettePlugin(plugins)
  const palettes = plugins
    .filter((p) => p.category === 'palette' && p.global_enabled && paletteUsable(p.palette))
    .sort((a, b) => a.id.localeCompare(b.id))

  return (
    <div className="flex flex-col gap-3">
      <div className="grid gap-2 sm:grid-cols-3">
        {SOURCES.map((source) => (
          // ui-standard-ignore: 配色来源为整卡可选的单选卡片，不是按钮形态
          <button
            key={source.id}
            type="button"
            onClick={() => setColorMode(source.id)}
            aria-pressed={mode === source.id}
            className={`text-left rounded-card border p-3 transition-colors ${
              mode === source.id
                ? 'border-primary-400 bg-primary-500/10'
                : 'border-border bg-surface hover:border-primary-400/50'
            }`}
          >
            <div className="text-sm font-medium text-textPrimary">{t(source.titleKey)}</div>
            <div className="text-2xs text-textMuted mt-0.5 leading-relaxed">{t(source.descKey)}</div>
          </button>
        ))}
      </div>

      {mode === 'custom' && (
        <div id="appearance-palette-studio" className="scroll-mt-16">
          <PaletteStudio />
        </div>
      )}

      {mode === 'plugin' && (
        <div className="flex flex-col gap-2">
          {palettes.length === 0 && (
            <p className="text-2xs text-textMuted">{t('appearance:colorPluginNone')}</p>
          )}
          {palettes.map((plugin) => {
            const selected = mode === 'plugin' && activePalette?.id === plugin.id
            return (
              <div
                key={plugin.id}
                className={`rounded-card border p-3 flex items-center justify-between gap-3 transition-colors ${
                  selected ? 'border-primary-400 bg-primary-500/10' : 'border-border bg-surface'
                }`}
              >
                <div className="flex items-start gap-3 min-w-0">
                  <div className="pt-0.5 shrink-0">
                    <PaletteDots plugin={plugin} theme={theme} />
                  </div>
                  <div className="min-w-0">
                    <div className="text-sm font-medium text-textPrimary truncate">{plugin.name}</div>
                    <div className="text-2xs text-textMuted mt-0.5 leading-relaxed">{plugin.description}</div>
                  </div>
                </div>
                <Button
                  size="xs"
                  variant={selected ? 'secondary' : 'primary'}
                  loading={pendingPalette === plugin.id}
                  disabled={pendingPalette !== null && pendingPalette !== plugin.id}
                  onClick={() => {
                    if (selected) void stopPalette(plugin.id)
                    else void selectPalette(plugin.id)
                  }}
                >
                  {selected ? t('appearance:paletteStop') : t('appearance:paletteUse')}
                </Button>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
