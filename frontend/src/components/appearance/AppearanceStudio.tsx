/**
 * 主题工坊：编辑插件清单与载荷，调用后端校验接口，预览后导出 zip 安装包。
 *
 * 载荷校验复用 /plugins/appearance/validate；导出前必须通过校验。草稿保存在浏览器本地。
 */
import { useEffect, useRef, useState } from 'react'
import { CheckCircle2, Play, X, XCircle } from 'lucide-react'
import { strToU8, zipSync } from 'fflate'
import { api } from '../../api/client'
import { useAuth } from '../../context/AuthContext'
import { useTheme } from '../../context/ThemeContext'
import { useT } from '../../i18n/I18nContext'
import { isPluginIconName, PLUGIN_ICON_NAMES } from '../PluginIcon'
import { notifyFail, notifyOk } from '../../utils/toast'
import { compileEffect } from '../../utils/effects/css'
import {
  ART_ASSET_SUFFIXES,
  ART_MAX_FILE_BYTES,
  ART_MAX_KEYS,
  ART_MAX_TOTAL_BYTES,
  ART_PATH_RE,
  CORE_TOKENS,
  EVENT_TEXT_KEYS,
  styleUsable,
  type AppearanceEvent,
  type EffectEventDef,
  type EffectPayload,
  type PalettePayload,
  type StylePayload,
} from '../../utils/appearance/types'
import { STUDIO_DRAFT_STORAGE_KEY } from '../../utils/appearance/storage'
import { Button, Dialog } from '../ui'
import StyleThumb from './StyleThumb'

type StudioCategory = 'skin' | 'palette' | 'effect'

interface StudioManifest {
  id: string
  name: string
  description: string
  version: string
  author: string
  icon: string
}

interface StudioDraft {
  category: StudioCategory
  manifest: StudioManifest
  payloadText: string
  cssText: string
}

interface ValidationResult {
  ok: boolean
  errors: string[]
  parsed: Record<string, any>
}

interface StudioArtImage {
  name: string
  bytes: Uint8Array
  url: string
  size: number
}

/** 美术图片文件名：字母或数字开头，只含字母、数字、点、下划线与连字符，后缀为支持的位图格式。 */
function isSafeArtName(name: string): boolean {
  if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(name)) return false
  const lower = name.toLowerCase()
  return ART_ASSET_SUFFIXES.some((suffix) => lower.endsWith(suffix))
}

const ENTRY_FILE: Record<StudioCategory, string> = {
  skin: 'style.json',
  palette: 'palette.json',
  effect: 'effect.json',
}

const CATEGORY_TEXT: Record<StudioCategory, string> = {
  skin: 'appearance:studioCategoryStyle',
  palette: 'appearance:studioCategoryPalette',
  effect: 'appearance:studioCategoryEffect',
}

const CATEGORIES: StudioCategory[] = ['skin', 'palette', 'effect']

/** 主题 CSS 初始示例：场景层、柔光背景与 24 秒往复动画；只在 CSS 文本框为空时填入。 */
const SKIN_CSS_TEMPLATE = `/* 主题 CSS 示例：显示场景层，绘制柔光背景，并让光斑缓慢移动。 */
& .app-shell,
& .app-main,
& .page-canvas,
& .chat-canvas {
  background-color: transparent;
}

& .theme-scene {
  display: block;
  background-color: rgb(var(--tw-canvas));
  background-image: radial-gradient(ellipse 70% 60% at 70% 20%, rgb(var(--tw-primary-500) / .18), transparent 70%);
  background-repeat: no-repeat;
}

& .theme-scene-layer:nth-child(1)::before {
  content: "";
  position: absolute;
  inset: 0;
  background-image: radial-gradient(ellipse 40% 36% at 30% 70%, rgb(var(--tw-primary-300) / .2), transparent 70%);
  opacity: .8;
  animation-name: demo-drift;
  animation-duration: 24s;
  animation-timing-function: ease-in-out;
  animation-iteration-count: infinite;
  animation-direction: alternate;
}

@keyframes demo-drift {
  from {
    transform: translate3d(-2%, 0, 0);
  }
  to {
    transform: translate3d(2%, -1%, 0);
  }
}
`

function templateFor(category: StudioCategory): Record<string, unknown> {
  if (category === 'skin') {
    const bubbleMaterial = {
      bubble_face_bg: '$surface',
      bubble_face_border: '1px solid $border',
      bubble_face_shadow: 'none',
      bubble_face_radius: '8px 16px 16px 16px',
      bubble_self_bg: '$primary-600',
      bubble_self_border: '1px solid transparent',
      bubble_self_shadow: 'none',
      bubble_self_radius: '16px 8px 16px 16px',
    }
    const bubbleTypography = {
      bubble_face_ink: '$text-primary',
      bubble_self_ink: '$bubble-ink',
      bubble_font_family: 'sans',
      bubble_font_size: 14,
      bubble_font_weight: 400,
      bubble_line_height: 1.65,
    }
    return {
      tokens: {
        light: { ...CORE_TOKENS.light },
        dark: { ...CORE_TOKENS.dark },
      },
      material: {
        light: { ...bubbleMaterial },
        dark: { ...bubbleMaterial },
      },
      typography: {
        light: { ...bubbleTypography },
        dark: { ...bubbleTypography },
      },
      shapes: {
        control_radius: '8px',
        card_radius: '16px',
        dialog_radius: '16px',
      },
      surfaces: {
        light: {
          sidebar: '$surface', list_hover: '$elevated',
          table_head: '$primary-100', table_zebra: '$primary-50', table_hover: '$primary-100',
        },
        dark: {
          sidebar: '$surface', list_hover: '$elevated',
          table_head: '$primary-900', table_zebra: '$primary-800', table_hover: '$primary-600',
        },
      },
      scrollbar: {
        light: { thumb: '#CBD5E1', thumb_hover: '#94A3B8', track: 'transparent', width: '6px', thumb_radius: '3px' },
        dark: { thumb: '#4A4270', thumb_hover: '#665C94', track: 'transparent', width: '6px', thumb_radius: '3px' },
      },
      lists: {
        light: { row_padding_x: '12px', row_padding_y: '8px', divider: '$border', active_bar_width: '2px' },
        dark: { row_padding_x: '12px', row_padding_y: '8px', divider: '$border', active_bar_width: '2px' },
      },
      pages: {
        chat: {
          light: { canvas: '#F8FAFC', sidebar: '#FFFFFF' },
          dark: { canvas: '#0C0A14', sidebar: '#151223' },
        },
      },
    }
  }
  if (category === 'palette') {
    return {
      light: { primary_500: '#8B5CF6', bubble: '#8B5CF6' },
      dark: { primary_500: '#8B5CF6', bubble: '#4C2E82' },
    }
  }
  return {
    events: {
      'message:appear': {
        keyframes: '@keyframes my-appear { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: translateY(0); } }',
        animation: 'my-appear 280ms ease-out both',
      },
    },
  }
}

function defaultManifest(author: string): StudioManifest {
  return { id: '', name: '', description: '', version: '1.0.0', author, icon: 'Puzzle' }
}

function loadDraft(): StudioDraft | null {
  try {
    const raw = localStorage.getItem(STUDIO_DRAFT_STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object') return null
    const category: StudioCategory =
      parsed.category === 'palette' || parsed.category === 'effect' || parsed.category === 'skin'
        ? parsed.category
        : 'skin'
    const source = typeof parsed.manifest === 'object' && parsed.manifest !== null ? parsed.manifest : {}
    const manifest: StudioManifest = {
      id: typeof source.id === 'string' ? source.id : '',
      name: typeof source.name === 'string' ? source.name : '',
      description: typeof source.description === 'string' ? source.description : '',
      version: typeof source.version === 'string' ? source.version : '1.0.0',
      author: typeof source.author === 'string' ? source.author : '',
      icon: typeof source.icon === 'string' && isPluginIconName(source.icon) ? source.icon : 'Puzzle',
    }
    const payloadText = typeof parsed.payloadText === 'string'
      ? parsed.payloadText
      : JSON.stringify(templateFor(category), null, 2)
    const cssText = typeof parsed.cssText === 'string' ? parsed.cssText : ''
    return { category, manifest, payloadText, cssText }
  } catch {
    return null
  }
}

export default function AppearanceStudio({ onClose }: { onClose: () => void }) {
  const t = useT()
  const { user } = useAuth()
  const { theme } = useTheme()
  const initialRef = useRef<StudioDraft | null>(null)
  if (initialRef.current === null) {
    initialRef.current = loadDraft() || {
      category: 'skin',
      manifest: defaultManifest(user?.username || ''),
      payloadText: JSON.stringify(templateFor('skin'), null, 2),
      cssText: '',
    }
  }
  const initial = initialRef.current
  const [category, setCategory] = useState<StudioCategory>(initial.category)
  const [manifest, setManifest] = useState<StudioManifest>(initial.manifest)
  const [payloadText, setPayloadText] = useState(initial.payloadText)
  const [cssText, setCssText] = useState(initial.cssText)
  const [checking, setChecking] = useState(false)
  const [result, setResult] = useState<ValidationResult | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [preview, setPreview] = useState<{ css: string; key: string; event: string; seq: number } | null>(null)
  const [artImages, setArtImages] = useState<StudioArtImage[]>([])
  const artInputRef = useRef<HTMLInputElement | null>(null)
  const artImagesRef = useRef<StudioArtImage[]>([])
  artImagesRef.current = artImages
  const seqRef = useRef(0)
  const latestRef = useRef<StudioDraft>({ category, manifest, payloadText, cssText })
  latestRef.current = { category, manifest, payloadText, cssText }

  useEffect(() => () => {
    for (const image of artImagesRef.current) URL.revokeObjectURL(image.url)
  }, [])

  useEffect(() => {
    const timer = window.setTimeout(() => {
      try { localStorage.setItem(STUDIO_DRAFT_STORAGE_KEY, JSON.stringify(latestRef.current)) } catch { /* 存储不可用时忽略 */ }
    }, 300)
    return () => window.clearTimeout(timer)
  }, [category, manifest, payloadText, cssText])

  useEffect(() => () => {
    try { localStorage.setItem(STUDIO_DRAFT_STORAGE_KEY, JSON.stringify(latestRef.current)) } catch { /* 存储不可用时忽略 */ }
  }, [])

  const updateManifest = (key: keyof StudioManifest, value: string) => {
    setManifest((prev) => ({ ...prev, [key]: value }))
    setNotice(null)
    setResult(null)
    setPreview(null)
  }

  const selectCategory = (next: StudioCategory) => {
    if (next === category) return
    setCategory(next)
    setPayloadText(JSON.stringify(templateFor(next), null, 2))
    setResult(null)
    setPreview(null)
    setNotice(null)
  }

  const fillTemplate = () => {
    setPayloadText(JSON.stringify(templateFor(category), null, 2))
    if (category === 'skin' && !cssText.trim()) setCssText(SKIN_CSS_TEMPLATE)
    setResult(null)
    setPreview(null)
    setNotice(null)
  }

  const addArtImages = async (files: FileList | null) => {
    if (!files || files.length === 0) return
    setNotice(null)
    let next = [...artImagesRef.current]
    let total = next.reduce((sum, image) => sum + image.size, 0)
    for (const file of Array.from(files)) {
      const name = file.name
      if (!isSafeArtName(name)) {
        setNotice(t('appearance:studioArtBadName').replace('{name}', name))
        continue
      }
      if (file.size > ART_MAX_FILE_BYTES) {
        setNotice(t('appearance:studioArtTooLarge').replace('{name}', name))
        continue
      }
      if (next.some((image) => image.name === name)) {
        setNotice(t('appearance:studioArtDuplicate').replace('{name}', name))
        continue
      }
      if (next.length >= ART_MAX_KEYS * 2) {
        setNotice(t('appearance:studioArtTooMany'))
        break
      }
      if (total + file.size > ART_MAX_TOTAL_BYTES) {
        setNotice(t('appearance:studioArtTotal'))
        continue
      }
      const bytes = new Uint8Array(await file.arrayBuffer())
      next = [...next, { name, bytes, url: URL.createObjectURL(file), size: bytes.length }]
      total += bytes.length
    }
    setArtImages(next)
    artImagesRef.current = next
    if (artInputRef.current) artInputRef.current.value = ''
  }

  const removeArtImage = (name: string) => {
    const target = artImagesRef.current.find((image) => image.name === name)
    if (target) URL.revokeObjectURL(target.url)
    const next = artImagesRef.current.filter((image) => image.name !== name)
    artImagesRef.current = next
    setArtImages(next)
    setResult(null)
    setNotice(null)
  }

  /** 校验载荷中的 art 声明：每个资源的文件都必须已加入图片列表。 */
  const checkArtFiles = (payload: unknown): string[] => {
    if (category !== 'skin' || typeof payload !== 'object' || payload === null || Array.isArray(payload)) return []
    const raw = (payload as Record<string, unknown>).art
    if (raw === undefined) return []
    if (typeof raw !== 'object' || raw === null || Array.isArray(raw)) return [t('appearance:studioArtInvalid')]
    const available = new Set(artImagesRef.current.map((image) => 'assets/' + image.name))
    const errors: string[] = []
    for (const mode of ['light', 'dark'] as const) {
      const section = (raw as Record<string, unknown>)[mode]
      if (section === undefined) continue
      if (typeof section !== 'object' || section === null || Array.isArray(section)) {
        errors.push(t('appearance:studioArtInvalid'))
        continue
      }
      const entries = Object.entries(section as Record<string, unknown>)
      if (entries.length > ART_MAX_KEYS) {
        errors.push(t('appearance:studioArtModeTooMany').replace('{mode}', mode).replace('{max}', String(ART_MAX_KEYS)))
      }
      for (const [key, value] of entries) {
        if (typeof value !== 'string' || !ART_PATH_RE.test(value)) {
          errors.push(t('appearance:studioArtBadPath').replace('{path}', mode + '.' + key))
          continue
        }
        if (!available.has(value)) {
          errors.push(t('appearance:studioArtMissing').replace('{path}', value))
        }
      }
    }
    return errors
  }

  const validatePayload = async (): Promise<boolean> => {
    setNotice(null)
    setPreview(null)
    let payload: unknown
    try {
      payload = JSON.parse(payloadText)
    } catch {
      setResult({ ok: false, errors: [t('appearance:studioPayloadParseError')], parsed: {} })
      return false
    }
    const artErrors = checkArtFiles(payload)
    setChecking(true)
    try {
      const res = await api.post<Record<string, any>>('/plugins/appearance/validate', {
        category,
        payload,
        css: category === 'skin' ? cssText : '',
      })
      const payloadErrors: string[] = Array.isArray(res.errors) ? res.errors.map((item: unknown) => String(item)) : []
      const cssErrors: string[] = Array.isArray(res.css_errors) ? res.css_errors.map((item: unknown) => String(item)) : []
      const errors = [...payloadErrors, ...cssErrors, ...artErrors]
      const ok = res.ok === true && errors.length === 0
      setResult({ ok, errors, parsed: res })
      return ok
    } catch (err: any) {
      setResult({ ok: false, errors: [err?.message || t('appearance:saveFailed'), ...artErrors], parsed: {} })
      return false
    } finally {
      setChecking(false)
    }
  }

  const exportZip = async () => {
    setNotice(null)
    const id = manifest.id.trim()
    const name = manifest.name.trim()
    const description = manifest.description.trim()
    const version = manifest.version.trim() || '1.0.0'
    if (!id || !name || !description) {
      setNotice(t('appearance:studioRequired'))
      return
    }
    if (!/^[a-z0-9][a-z0-9_.-]{0,39}$/.test(id)) {
      setNotice(t('appearance:studioIdInvalid'))
      return
    }
    if (!/^[0-9]+\.[0-9]+\.[0-9]+/.test(version)) {
      setNotice(t('appearance:studioVersionInvalid'))
      return
    }
    const valid = await validatePayload()
    if (!valid) return
    const entry = ENTRY_FILE[category]
    const pluginManifest: Record<string, unknown> = {
      id,
      name,
      description,
      category,
      version,
      author: manifest.author.trim(),
      icon: manifest.icon.trim() || 'Puzzle',
      entry,
    }
    const files: Record<string, Uint8Array> = {
      [id + '/plugin.json']: strToU8(JSON.stringify(pluginManifest, null, 2) + '\n'),
      [id + '/' + entry]: strToU8(payloadText.trim() + '\n'),
    }
    if (category === 'skin' && cssText.trim()) {
      pluginManifest.css = 'theme.css'
      files[id + '/plugin.json'] = strToU8(JSON.stringify(pluginManifest, null, 2) + '\n')
      files[id + '/theme.css'] = strToU8(cssText.trim() + '\n')
    }
    if (category === 'skin') {
      for (const image of artImagesRef.current) {
        files[id + '/assets/' + image.name] = image.bytes
      }
    }
    try {
      const zipped = zipSync(files)
      const blob = new Blob([zipped], { type: 'application/zip' })
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = id + '-' + version + '.zip'
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      URL.revokeObjectURL(url)
      notifyOk(t('appearance:studioExportDone'))
    } catch {
      notifyFail(t('appearance:studioExportFailed'))
    }
  }

  const stylePreview = result?.ok && category === 'skin' && styleUsable(result.parsed as StylePayload)
    ? result.parsed as StylePayload
    : null
  const palettePreview = result?.ok && category === 'palette'
    ? result.parsed as PalettePayload
    : null
  const effectPreview = result?.ok && category === 'effect'
    ? result.parsed as EffectPayload
    : null
  const effectEvents = effectPreview && effectPreview.events
    ? Object.entries(effectPreview.events)
    : []

  const playEvent = (event: string, def: EffectEventDef) => {
    const compiled = compileEffect('studio-preview', event, def)
    seqRef.current += 1
    setPreview({ css: compiled.css, key: compiled.key, event, seq: seqRef.current })
  }

  const eventLabel = (event: string) => {
    const keys = EVENT_TEXT_KEYS[event as AppearanceEvent]
    return keys ? t(keys.label) : event
  }

  return (
    <Dialog onClose={onClose} layer="modal" className="flex items-center justify-center p-4">
      <div
        role="document"
        aria-labelledby="appearance-studio-title"
        className="bg-elevated border border-border rounded-dialog w-full max-w-3xl max-h-[92vh] overflow-y-auto p-5 elev-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 mb-3">
          <div>
            <h3 id="appearance-studio-title" className="text-sm font-semibold text-textPrimary">{t('appearance:studioTitle')}</h3>
            <p className="text-2xs text-textMuted mt-0.5">{t('appearance:studioDesc')}</p>
          </div>
          <button
            type="button"
            className="icon-btn-sm text-textMuted shrink-0"
            aria-label={t('common:close')}
            onClick={onClose}
          >
            <X size={16} />
          </button>
        </div>

        <div className="flex flex-col gap-3">
          <div>
            <p className="text-2xs font-medium text-textSecondary mb-1.5">{t('appearance:studioCategory')}</p>
            <div className="flex flex-wrap gap-2">
              {CATEGORIES.map((item) => (
                <label
                  key={item}
                  className={`flex items-center gap-2 rounded-card border px-3 py-2 cursor-pointer text-xs transition-colors ${
                    category === item
                      ? 'border-primary-400 bg-primary-500/10 text-textPrimary'
                      : 'border-border bg-surface text-textSecondary hover:border-primary-400/50'
                  }`}
                >
                  <input
                    type="radio"
                    name="appearance-studio-category"
                    className="accent-primary-500"
                    checked={category === item}
                    onChange={() => selectCategory(item)}
                  />
                  {t(CATEGORY_TEXT[item])}
                </label>
              ))}
            </div>
          </div>

          <div>
            <p className="text-2xs font-medium text-textSecondary mb-1.5">{t('appearance:studioManifest')}</p>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="flex flex-col gap-1">
                <span className="text-2xs text-textMuted">{t('appearance:studioId')}</span>
                <input
                  className="field w-full font-mono text-xs"
                  value={manifest.id}
                  maxLength={40}
                  aria-label={t('appearance:studioId')}
                  onChange={(e) => updateManifest('id', e.target.value)}
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="text-2xs text-textMuted">{t('appearance:studioName')}</span>
                <input
                  className="field w-full text-xs"
                  value={manifest.name}
                  maxLength={60}
                  aria-label={t('appearance:studioName')}
                  onChange={(e) => updateManifest('name', e.target.value)}
                />
              </label>
            </div>
            <p className="text-3xs text-textMuted mt-1">{t('appearance:studioIdHint')}</p>
            <label className="flex flex-col gap-1 mt-3">
              <span className="text-2xs text-textMuted">{t('appearance:studioDescription')}</span>
              <input
                className="field w-full text-xs"
                value={manifest.description}
                maxLength={200}
                aria-label={t('appearance:studioDescription')}
                onChange={(e) => updateManifest('description', e.target.value)}
              />
            </label>
            <div className="grid gap-3 sm:grid-cols-3 mt-3">
              <label className="flex flex-col gap-1">
                <span className="text-2xs text-textMuted">{t('appearance:studioVersion')}</span>
                <input
                  className="field w-full font-mono text-xs"
                  value={manifest.version}
                  maxLength={20}
                  aria-label={t('appearance:studioVersion')}
                  onChange={(e) => updateManifest('version', e.target.value)}
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="text-2xs text-textMuted">{t('appearance:studioAuthor')}</span>
                <input
                  className="field w-full text-xs"
                  value={manifest.author}
                  maxLength={40}
                  aria-label={t('appearance:studioAuthor')}
                  onChange={(e) => updateManifest('author', e.target.value)}
                />
              </label>
              <label className="flex flex-col gap-1">
                <span className="text-2xs text-textMuted">{t('appearance:studioIcon')}</span>
                <input
                  className="field w-full text-xs"
                  value={manifest.icon}
                  maxLength={40}
                  list="appearance-plugin-icons"
                  aria-label={t('appearance:studioIcon')}
                  onChange={(e) => updateManifest('icon', e.target.value)}
                />
                <datalist id="appearance-plugin-icons">
                  {PLUGIN_ICON_NAMES.map((name) => <option key={name} value={name} />)}
                </datalist>
              </label>
            </div>
            <p className="text-3xs text-textMuted mt-1">{t('appearance:studioIconHint')}</p>
          </div>

          <div>
            <div className="flex items-center justify-between gap-2 mb-1.5">
              <p className="text-2xs font-medium text-textSecondary">{t('appearance:studioPayload')}</p>
              <Button size="xs" variant="ghost" onClick={fillTemplate}>{t('appearance:studioTemplate')}</Button>
            </div>
            <textarea
              className="field w-full font-mono text-xs min-h-[220px] leading-relaxed"
              spellCheck={false}
              value={payloadText}
              aria-label={t('appearance:studioPayload')}
              onChange={(e) => {
                setPayloadText(e.target.value)
                setResult(null)
                setPreview(null)
                setNotice(null)
              }}
            />
            <p className="text-3xs text-textMuted mt-1 leading-relaxed">{t('appearance:studioHint')}</p>
          </div>

          {category === 'skin' && (
            <div>
              <p className="text-2xs font-medium text-textSecondary mb-1.5">{t('appearance:studioCss')}</p>
              <textarea
                className="field w-full font-mono text-xs min-h-[150px] leading-relaxed"
                spellCheck={false}
                value={cssText}
                aria-label={t('appearance:studioCss')}
                onChange={(e) => {
                  setCssText(e.target.value)
                  setResult(null)
                  setPreview(null)
                  setNotice(null)
                }}
              />
              <p className="text-3xs text-textMuted mt-1 leading-relaxed">{t('appearance:studioCssHint')}</p>
            </div>
          )}

          {category === 'skin' && (
            <div>
              <div className="flex items-center justify-between gap-2 mb-1.5">
                <p className="text-2xs font-medium text-textSecondary">{t('appearance:studioArtTitle')}</p>
                <Button size="xs" variant="ghost" onClick={() => artInputRef.current?.click()}>
                  {t('appearance:studioArtAdd')}
                </Button>
                <input
                  ref={artInputRef}
                  type="file"
                  accept=".webp,.png,.jpg,.jpeg,image/webp,image/png,image/jpeg"
                  multiple
                  className="hidden"
                  aria-label={t('appearance:studioArtAdd')}
                  onChange={(e) => { void addArtImages(e.target.files) }}
                />
              </div>
              <p className="text-3xs text-textMuted leading-relaxed mb-2">{t('appearance:studioArtHint')}</p>
              {artImages.length === 0 ? (
                <p className="text-2xs text-textMuted">{t('appearance:studioArtEmpty')}</p>
              ) : (
                <ul className="flex flex-col gap-1.5">
                  {artImages.map((image) => (
                    <li key={image.name} className="flex items-center gap-2 rounded-card border border-border bg-surface px-2 py-1.5">
                      <img
                        src={image.url}
                        alt=""
                        className="w-10 h-10 object-contain rounded border border-border shrink-0 bg-elevated"
                      />
                      <div className="min-w-0 flex-1">
                        <p className="text-2xs text-textPrimary truncate">{'assets/' + image.name}</p>
                        <p className="text-3xs text-textMuted">{Math.max(1, Math.round(image.size / 1024)) + ' KB'}</p>
                      </div>
                      <button
                        type="button"
                        className="icon-btn-sm text-textMuted shrink-0"
                        aria-label={t('appearance:studioArtRemove').replace('{name}', image.name)}
                        onClick={() => removeArtImage(image.name)}
                      >
                        <X size={14} />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              <p className="text-3xs text-textMuted mt-1.5">{t('appearance:studioArtDraft')}</p>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="secondary"
              loading={checking}
              onClick={() => { void validatePayload() }}
            >
              {checking ? t('appearance:studioValidating') : t('appearance:studioValidate')}
            </Button>
            <Button variant="primary" onClick={() => { void exportZip() }}>{t('appearance:studioExport')}</Button>
            <span className="text-3xs text-textMuted">{t('appearance:studioDraftHint')}</span>
            {notice && <span className="text-2xs text-rose-400">{notice}</span>}
          </div>

          {result && (
            <div
              className={`rounded-card border p-3 text-2xs ${
                result.ok
                  ? 'border-mint-400/30 bg-mint-400/5 text-mint-400'
                  : 'border-rose-400/30 bg-rose-400/5 text-rose-400'
              }`}
            >
              <div className="flex items-center gap-1.5 font-medium">
                {result.ok ? <CheckCircle2 size={13} /> : <XCircle size={13} />}
                {result.ok ? t('appearance:studioValid') : t('appearance:studioInvalid')}
              </div>
              {!result.ok && result.errors.length > 0 && (
                <ul className="mt-1.5 space-y-1 list-disc pl-4 text-textSecondary">
                  {result.errors.map((message, index) => (
                    <li key={index}>{message}</li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {result?.ok && (
            <div>
              <p className="text-2xs font-medium text-textSecondary mb-1.5">{t('appearance:studioPreview')}</p>
              {category === 'skin' && stylePreview && (
                <div className="max-w-[220px]">
                  <StyleThumb style={stylePreview} />
                </div>
              )}
              {category === 'palette' && palettePreview && (
                <div className="flex flex-wrap gap-2">
                  {Object.entries(palettePreview[theme] || {}).slice(0, 16).map(([key, value]) => (
                    <span
                      key={key}
                      title={key + ' ' + value}
                      className="w-6 h-6 rounded-full border border-border block"
                      style={{ background: value }}
                    />
                  ))}
                </div>
              )}
              {category === 'effect' && effectPreview && (
                <div className="flex flex-col gap-2">
                  {effectEvents.length === 0 ? (
                    <p className="text-2xs text-textMuted">{t('appearance:studioNoEvents')}</p>
                  ) : (
                    <>
                      <p className="text-2xs text-textMuted">
                        {t('appearance:studioDeclaredEvents').replace(
                          '{events}',
                          effectEvents.map(([event]) => eventLabel(event)).join('、'),
                        )}
                      </p>
                      {preview && <style>{preview.css}</style>}
                      <div
                        key={preview ? preview.seq : 'idle'}
                        data-fx-active={preview?.key}
                        className="rounded-card border border-border bg-surface h-16 w-full max-w-xs grid place-items-center text-2xs text-textMuted"
                      >
                        {preview ? eventLabel(preview.event) : t('appearance:studioPreview')}
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {effectEvents.map(([event, def]) => (
                          <Button
                            key={event}
                            size="xs"
                            variant="secondary"
                            icon={<Play size={12} />}
                            onClick={() => playEvent(event, def as EffectEventDef)}
                          >
                            {eventLabel(event)}
                          </Button>
                        ))}
                      </div>
                    </>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </Dialog>
  )
}
