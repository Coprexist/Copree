/**
 * 外观设置：按页签组织显示、主题、配色、特效与工具。
 *
 * 本组件只负责编排各区块；状态与持久化由 AppearanceProvider 负责。
 * 页签切换只改变可见性，主题缩略图不会在页签之间反复重建。
 */
import { useEffect, useState } from 'react'
import { Palette, Sparkles } from 'lucide-react'
import { useAppearance } from '../../context/AppearanceContext'
import { useAuth } from '../../context/AuthContext'
import { useTheme } from '../../context/ThemeContext'
import { useT } from '../../i18n/I18nContext'
import Toggle from '../Toggle'
import { Button, UnderlineTabs, type UnderlineTabItem } from '../ui'
import AppearanceStudio from './AppearanceStudio'
import ColorSourcePicker from './ColorSourcePicker'
import EffectBindings from './EffectBindings'
import PluginImport from './PluginImport'
import ChatListSettings from '../settings/ChatListSettings'
import StylePicker from './StylePicker'

type AppearanceSection = 'display' | 'theme' | 'color' | 'effects' | 'tools'

export default function AppearanceSettings() {
  const t = useT()
  const { theme, toggleTheme } = useTheme()
  const { user } = useAuth()
  const { appearance, plugins, setDensity, setColorMode, refreshPlugins } = useAppearance()
  const [studioOpen, setStudioOpen] = useState(false)
  const [section, setSection] = useState<AppearanceSection>('theme')

  // 打开设置页时拉取一次最新插件状态（管理员可能在控制台改过开关或安装过插件）
  useEffect(() => { void refreshPlugins() }, [])
  const isAdmin = user?.role === 'admin'
  const paletteTool = plugins.find((p) =>
    p.category === 'tool' && p.tool_key === 'palette-studio' && p.global_enabled && p.effective,
  )
  const studioTool = plugins.find((p) =>
    p.category === 'tool' && p.tool_key === 'appearance-studio' && p.global_enabled && p.effective,
  )
  const hasTools = Boolean(paletteTool || studioTool || isAdmin)
  const tabs: UnderlineTabItem<AppearanceSection>[] = [
    { key: 'display', label: t('appearance:tabDisplay') },
    { key: 'theme', label: t('appearance:styleTitle') },
    { key: 'color', label: t('appearance:colorTitle') },
    { key: 'effects', label: t('appearance:effectsTitle') },
  ]
  if (hasTools) tabs.push({ key: 'tools', label: t('appearance:toolsTitle') })

  const openPalette = () => {
    setColorMode('custom')
    setSection('color')
    window.setTimeout(() => {
      document.getElementById('appearance-palette-studio')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }, 80)
  }

  const densityOptions = [
    { value: 'cozy' as const, titleKey: 'appearance:densityCozy', descKey: 'appearance:densityCozyDesc' },
    { value: 'compact' as const, titleKey: 'appearance:densityCompact', descKey: 'appearance:densityCompactDesc' },
  ]

  return (
    <div className="flex flex-col gap-4">
      <UnderlineTabs items={tabs} value={section} onChange={setSection} />

      <div className={section === 'display' ? 'flex flex-col gap-5' : 'hidden'}>
        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="text-sm font-medium text-textPrimary">{t('settings:darkMode')}</p>
            <p className="text-xs text-textMuted mt-0.5">
              {theme === 'dark' ? t('settings:darkModeDesc') : t('settings:lightModeDesc')}
            </p>
          </div>
          <Toggle checked={theme === 'dark'} onChange={() => toggleTheme()} ariaLabel={t('settings:darkMode')} />
        </div>

        <section className="pt-5 border-t border-border">
          <h3 className="text-sm font-semibold text-textPrimary">{t('appearance:densityTitle')}</h3>
          <p className="text-2xs text-textMuted mt-0.5">{t('appearance:densityDesc')}</p>
          <div className="grid gap-2 sm:grid-cols-2 mt-2.5">
            {densityOptions.map((option) => (
              // ui-standard-ignore: 密度选项为整卡可选的单选卡片，不是按钮形态
              <button
                key={option.value}
                type="button"
                onClick={() => setDensity(option.value)}
                aria-pressed={appearance.density === option.value}
                className={`text-left rounded-card border p-3 transition-colors ${
                  appearance.density === option.value
                    ? 'border-primary-400 bg-primary-500/10'
                    : 'border-border bg-surface hover:border-primary-400/50'
                }`}
              >
                <div className="text-sm font-medium text-textPrimary">{t(option.titleKey)}</div>
                <div className="text-2xs text-textMuted mt-0.5 leading-relaxed">{t(option.descKey)}</div>
              </button>
            ))}
          </div>
        </section>

        <ChatListSettings />
      </div>

      <div className={section === 'theme' ? '' : 'hidden'}>
        <p className="text-2xs text-textMuted mb-3">{t('appearance:styleDesc')}</p>
        <StylePicker />
      </div>

      <div className={section === 'color' ? '' : 'hidden'}>
        <p className="text-2xs text-textMuted mb-3">{t('appearance:colorDesc')}</p>
        <ColorSourcePicker />
      </div>

      <div className={section === 'effects' ? '' : 'hidden'}>
        <p className="text-2xs text-textMuted mb-3">{t('appearance:effectsDesc')}</p>
        <EffectBindings />
      </div>

      {hasTools && (
        <div className={section === 'tools' ? 'flex flex-col gap-4' : 'hidden'}>
          <p className="text-2xs text-textMuted">{t('appearance:toolsDesc')}</p>
          {(paletteTool || studioTool) && (
            <div className="flex flex-wrap gap-2">
              {paletteTool && (
                <Button variant="secondary" icon={<Palette size={14} />} onClick={openPalette}>
                  {t('appearance:toolOpenPalette')}
                </Button>
              )}
              {studioTool && (
                <Button variant="secondary" icon={<Sparkles size={14} />} onClick={() => setStudioOpen(true)}>
                  {t('appearance:toolOpenStudio')}
                </Button>
              )}
            </div>
          )}
          {isAdmin && (
            <div className="pt-4 border-t border-border">
              <PluginImport />
            </div>
          )}
        </div>
      )}

      {studioOpen && studioTool && (
        <AppearanceStudio onClose={() => setStudioOpen(false)} />
      )}
    </div>
  )
}
