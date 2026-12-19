/**
 * 调色台：编辑 9 个关键颜色。修改即时预览，保存后写入 ui_prefs.theme_colors。
 *
 * 预设包含内置平台默认与保存在 ui_prefs.theme_presets 的个人预设；应用预设只修改编辑值，仍需保存颜色才持久化。
 */
import { useEffect, useRef, useState } from 'react'
import { Trash2 } from 'lucide-react'
import { api } from '../../api/client'
import { useAppearance } from '../../context/AppearanceContext'
import { useAuth } from '../../context/AuthContext'
import { useT } from '../../i18n/I18nContext'
import { normalizeHex, readThemeColorGroups } from '../../utils/appearance/contrast'
import {
  BUILTIN_PALETTE_PRESETS,
  PALETTE_CANDIDATES,
  PALETTE_EDITOR_KEYS,
  type PaletteEditorKey,
} from '../../utils/appearance/types'
import { Button, IconButton } from '../ui'

const KEY_LABELS: Record<PaletteEditorKey, string> = {
  primary_400: 'appearance:paletteKeyPrimary400',
  primary_500: 'appearance:paletteKeyPrimary500',
  primary_600: 'appearance:paletteKeyPrimary600',
  accent_400: 'appearance:paletteKeyAccent400',
  accent_500: 'appearance:paletteKeyAccent500',
  mint_400: 'appearance:paletteKeyMint400',
  mint_500: 'appearance:paletteKeyMint500',
  rose_400: 'appearance:paletteKeyRose400',
  rose_500: 'appearance:paletteKeyRose500',
}

type EditorColors = Record<PaletteEditorKey, string>

function initialColors(customColors: Record<string, string>): EditorColors {
  const effective = readThemeColorGroups(PALETTE_EDITOR_KEYS)
  const out = {} as EditorColors
  for (const key of PALETTE_EDITOR_KEYS) {
    out[key] = normalizeHex(customColors[key]) || effective[key] || BUILTIN_PALETTE_PRESETS[0].colors[key]
  }
  return out
}

function validColors(colors: EditorColors): Record<string, string> {
  const out: Record<string, string> = {}
  for (const key of PALETTE_EDITOR_KEYS) {
    const hex = normalizeHex(colors[key])
    if (hex) out[key] = hex
  }
  return out
}

function sameColors(a: EditorColors, b: EditorColors): boolean {
  return PALETTE_EDITOR_KEYS.every((key) => normalizeHex(a[key]) === normalizeHex(b[key]))
}

function presetColors(preset: Record<string, string>, current: EditorColors): EditorColors {
  const out = {} as EditorColors
  for (const key of PALETTE_EDITOR_KEYS) {
    out[key] = normalizeHex(preset[key]) || current[key]
  }
  return out
}

function isHexKeyMap(raw: unknown): raw is Record<string, Record<string, string>> {
  if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) return false
  return Object.values(raw as Record<string, unknown>).every((value) =>
    typeof value === 'object' && value !== null && !Array.isArray(value),
  )
}

export default function PaletteStudio() {
  const t = useT()
  const { user } = useAuth()
  const { customColors, previewCustomColors, saveCustomColors, resetCustomColors } = useAppearance()
  const initialRef = useRef<EditorColors | null>(null)
  if (initialRef.current === null) initialRef.current = initialColors(customColors)
  const savedRef = useRef<EditorColors>(initialRef.current)
  const [colors, setColors] = useState<EditorColors>(() => initialRef.current as EditorColors)
  const [notice, setNotice] = useState<string | null>(null)
  const [presets, setPresets] = useState<Record<string, Record<string, string>>>(() =>
    isHexKeyMap(user?.ui_prefs?.theme_presets) ? user.ui_prefs.theme_presets : {},
  )
  const [presetName, setPresetName] = useState('')
  const [presetNotice, setPresetNotice] = useState<{ tone: 'ok' | 'err'; text: string } | null>(null)

  useEffect(() => () => { previewCustomColors(null) }, [])

  const dirty = !sameColors(colors, savedRef.current)

  const preview = (next: EditorColors) => {
    previewCustomColors(validColors(next))
  }

  const updateKey = (key: PaletteEditorKey, value: string) => {
    const next = { ...colors, [key]: value }
    setColors(next)
    setNotice(null)
    preview(next)
  }

  const applyPreset = (preset: Record<string, string>) => {
    const next = presetColors(preset, colors)
    setColors(next)
    setNotice(null)
    preview(next)
  }

  const save = () => {
    saveCustomColors(validColors(colors))
    savedRef.current = colors
    setNotice(t('appearance:paletteSaved'))
  }

  const reset = () => {
    resetCustomColors()
  }

  const persistPresets = async (next: Record<string, Record<string, string>>) => {
    try {
      await api.put('/user/settings', { ui_prefs: { theme_presets: next } })
      setPresets(next)
      return true
    } catch {
      setPresetNotice({ tone: 'err', text: t('appearance:saveFailed') })
      return false
    }
  }

  const savePreset = async () => {
    const name = presetName.trim()
    if (!name) {
      setPresetNotice({ tone: 'err', text: t('appearance:palettePresetNameRequired') })
      return
    }
    const next = { ...presets, [name]: validColors(colors) }
    if (await persistPresets(next)) {
      setPresetName('')
      setPresetNotice({ tone: 'ok', text: t('appearance:palettePresetSaved') })
    }
  }

  const deletePreset = async (name: string) => {
    const next = { ...presets }
    delete next[name]
    await persistPresets(next)
  }

  const myPresetNames = Object.keys(presets)

  return (
    <div className="rounded-card border border-border bg-surface p-4">
      <div className="flex flex-wrap items-start justify-between gap-2 mb-3">
        <div>
          <h3 className="text-sm font-semibold text-textPrimary">{t('appearance:paletteTitle')}</h3>
          <p className="text-2xs text-textMuted mt-0.5">{t('appearance:paletteDesc')}</p>
        </div>
        <div className="flex items-center gap-2">
          {dirty && <span className="text-3xs text-accent-400">{t('appearance:paletteUnsaved')}</span>}
          {notice && <span className="text-3xs text-mint-400">{notice}</span>}
          <Button size="xs" variant="secondary" onClick={reset}>{t('appearance:paletteReset')}</Button>
          <Button size="xs" variant="primary" onClick={save}>{t('appearance:paletteSave')}</Button>
        </div>
      </div>

      <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_220px]">
        <div className="flex flex-col gap-3">
          {PALETTE_EDITOR_KEYS.map((key) => (
            <div key={key}>
              <div className="flex items-center justify-between gap-2">
                <span className="text-2xs text-textSecondary">{t(KEY_LABELS[key])}</span>
                <div className="flex items-center gap-1.5">
                  <input
                    type="color"
                    aria-label={t('appearance:paletteHexLabel') + ' ' + t(KEY_LABELS[key])}
                    value={normalizeHex(colors[key]) || '#000000'}
                    onChange={(e) => updateKey(key, e.target.value)}
                    className="w-6 h-6 rounded-control border border-border bg-transparent cursor-pointer"
                  />
                  <input
                    className="field h-7 w-20 font-mono text-2xs px-2"
                    value={colors[key]}
                    maxLength={7}
                    aria-label={t('appearance:paletteHexLabel') + ' ' + t(KEY_LABELS[key])}
                    onChange={(e) => updateKey(key, e.target.value)}
                  />
                </div>
              </div>
              <div className="flex flex-wrap gap-1.5 mt-1.5">
                {PALETTE_CANDIDATES[key].map((hex) => (
                  // ui-standard-ignore: 候选色块为纯色点选择器，不是按钮形态
                  <button
                    key={hex}
                    type="button"
                    title={hex}
                    aria-label={t('appearance:paletteChooseColor').replace('{hex}', hex)}
                    onClick={() => updateKey(key, hex)}
                    className="w-5 h-5 rounded-full border border-border shrink-0"
                    style={{ background: hex }}
                  />
                ))}
              </div>
            </div>
          ))}
        </div>

        <div aria-hidden="true" className="rounded-card border border-border p-3 bg-canvas self-start">
          <div className="flex items-center gap-2">
            <span className="w-6 h-6 rounded-full block" style={{ background: 'rgb(var(--tw-primary-500))' }} />
            <span className="h-2.5 w-16 rounded-full block" style={{ background: 'rgb(var(--tw-text-primary))' }} />
            <span className="h-2 w-10 rounded-full block" style={{ background: 'rgb(var(--tw-text-muted))' }} />
          </div>
          <div className="mt-2.5 flex flex-col gap-1.5">
            <span
              className="h-5 max-w-[70%] rounded-control block"
              style={{ background: 'var(--tw-bubble-face-bg)', border: 'var(--tw-bubble-face-border)', boxShadow: 'var(--tw-bubble-face-shadow)' }}
            />
            <span
              className="h-5 w-[60%] self-end rounded-control block"
              style={{ background: 'var(--tw-bubble-self-bg)', border: 'var(--tw-bubble-self-border)', boxShadow: 'var(--tw-bubble-self-shadow)' }}
            />
          </div>
          <div className="mt-2.5 flex gap-1.5">
            <span className="h-5 w-12 rounded-full block" style={{ background: 'rgb(var(--tw-primary-500))' }} />
            <span className="h-5 w-9 rounded-full block" style={{ background: 'rgb(var(--tw-accent-400))' }} />
            <span className="h-5 w-9 rounded-full block" style={{ background: 'rgb(var(--tw-mint-500))' }} />
            <span className="h-5 w-9 rounded-full block" style={{ background: 'rgb(var(--tw-rose-500))' }} />
          </div>
        </div>
      </div>

      <div className="mt-4 pt-4 border-t border-border">
        <p className="text-2xs font-medium text-textSecondary mb-2">{t('appearance:palettePresets')}</p>
        <div className="flex flex-wrap gap-1.5">
          {BUILTIN_PALETTE_PRESETS.map((preset) => (
            <Button
              key={preset.id}
              size="xs"
              variant="secondary"
              onClick={() => applyPreset(preset.colors)}
              aria-label={t('appearance:paletteApplyPreset').replace('{name}', t(preset.nameKey))}
            >
              <span className="flex items-center gap-1.5">
                <span className="flex -space-x-1">
                  {(['primary_500', 'accent_400', 'mint_400', 'rose_500'] as const).map((key) => (
                    <span
                      key={key}
                      className="w-2.5 h-2.5 rounded-full border border-surface block"
                      style={{ background: preset.colors[key] }}
                    />
                  ))}
                </span>
                {t(preset.nameKey)}
              </span>
            </Button>
          ))}
        </div>

        <p className="text-2xs font-medium text-textSecondary mt-3 mb-2">{t('appearance:paletteMyPresets')}</p>
        {myPresetNames.length === 0 ? (
          <p className="text-2xs text-textMuted">{t('appearance:paletteMyPresetsEmpty')}</p>
        ) : (
          <div className="flex flex-wrap gap-1.5">
            {myPresetNames.map((name) => (
              <div key={name} className="inline-flex items-center gap-0.5">
                <Button
                  size="xs"
                  variant="secondary"
                  onClick={() => applyPreset(presets[name])}
                  aria-label={t('appearance:paletteApplyPreset').replace('{name}', name)}
                >
                  {name}
                </Button>
                <IconButton
                  icon={<Trash2 size={12} />}
                  label={t('appearance:paletteDeletePreset') + ' ' + name}
                  onClick={() => { void deletePreset(name) }}
                />
              </div>
            ))}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2 mt-3">
          <input
            className="field h-8 w-44 text-xs"
            value={presetName}
            maxLength={40}
            placeholder={t('appearance:palettePresetNamePlaceholder')}
            aria-label={t('appearance:palettePresetName')}
            onChange={(e) => { setPresetName(e.target.value); setPresetNotice(null) }}
            onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); void savePreset() } }}
          />
          <Button size="xs" variant="secondary" onClick={() => { void savePreset() }}>{t('appearance:paletteSavePreset')}</Button>
          {presetNotice && (
            <span className={'text-3xs ' + (presetNotice.tone === 'ok' ? 'text-mint-400' : 'text-rose-400')}>
              {presetNotice.text}
            </span>
          )}
        </div>
      </div>
    </div>
  )
}
