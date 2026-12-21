/**
 * 编辑「一家厂商」—— 只有这一处能改协议、地址、模型清单、默认凭据。
 *
 * 协议决定这些字段怎么用：文字填模型名，语音条填音色，实时语音还要一个 wss 通话端点。
 * 凭据字段按协议引用的认证方案渲染：单 Key 方案是一个输入框，多字段方案按字段表排列。
 * 内置厂商的协议由预设决定、只读；自定义厂商按「协议族 → 协议分支」两级自选，
 * 列表来自后端注册表，只含已实现的分支。
 *
 * 配置档里不许再放一份厂商字段（2026-11-22 定的）：两处都能改就会各自漂，
 * 以后对不齐也查不出来。配置档那边缺厂商，走这里打开同一个编辑器补。
 *
 * 打开方式有三种，都在这里收敛成"拿到一条 provider 再编辑"：
 *   已有 id          → 直接取
 *   带 preset_key    → 先接入（POST /providers/connect），再编辑
 *   什么都没有       → 空白表单（自建厂商）
 */
import { memo, useCallback, useEffect, useState } from 'react'
import { Loader2, Plus, RefreshCw, Trash2 } from 'lucide-react'
import { api, errorText } from '../../api/client'
import { useT } from '../../i18n/I18nContext'
import { notifyOk } from '../../utils/toast'
import { Button, IconButton, Input, Modal, Select } from '../ui'
import CredentialFields, { initialCredentialInputs } from './CredentialFields'
import { groupProtocols } from './protocols'
import { FALLBACK_AUTH_SCHEME } from './types'
import type { ApiKind, ApiProtocol, ApiProvider, BuiltinPreset, ModelOption } from './types'

const ROW_LABEL_PLACEHOLDER = 'display name'

/**
 * 模型清单的一行。
 *
 * 单独抽出来 + memo：一家厂商的清单常有二三十条，合在一起写时每敲一个字
 * 整张清单（几十个受控 input）都要重渲染一遍，中文输入法下肉眼可见地顿。
 * 这里只比较 index / value / label，回调必须是稳定的（父层用 useCallback + index）。
 */
const OptionRow = memo(function OptionRow({
  index, value, label, valuePlaceholder, labelPlaceholder, onPatch, onRemove,
}: {
  index: number
  value: string
  label: string
  valuePlaceholder: string
  labelPlaceholder: string
  onPatch: (index: number, patch: Partial<ModelOption>) => void
  onRemove: (index: number) => void
}) {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_2rem] items-center gap-2">
      <Input fieldSize="sm" placeholder={valuePlaceholder} value={value}
        onChange={(e) => onPatch(index, { value: e.target.value })} />
      <Input fieldSize="sm" placeholder={labelPlaceholder} value={label}
        onChange={(e) => onPatch(index, { label: e.target.value })} />
      <IconButton label={ROW_LABEL_PLACEHOLDER} size="sm" icon={<Trash2 size={14} />}
        onClick={() => onRemove(index)} />
    </div>
  )
})

export default function ProviderEditor({
  open,
  kind,
  protocols,
  providerId,
  presetKey,
  onClose,
  onSaved,
}: {
  open: boolean
  kind: ApiKind
  protocols: ApiProtocol[]
  providerId?: number
  presetKey?: string
  onClose: () => void
  onSaved: (provider: ApiProvider) => void
}) {
  const t = useT()
  const [provider, setProvider] = useState<ApiProvider | null>(null)
  const [name, setName] = useState('')
  const [protocol, setProtocol] = useState('')
  const [baseUrl, setBaseUrl] = useState('')
  const [wsUrl, setWsUrl] = useState('')
  const [ttsModel, setTtsModel] = useState('')
  const [credentialInputs, setCredentialInputs] = useState<Record<string, string>>({})
  const [credentialTouched, setCredentialTouched] = useState<Record<string, boolean>>({})
  const [clearCredentials, setClearCredentials] = useState(false)
  const [primary, setPrimary] = useState('')
  const [secondary, setSecondary] = useState('')
  const [options, setOptions] = useState<ModelOption[]>([])
  const [thinking, setThinking] = useState(false)
  // 空串 = 「自动识别」：交给后端按 手选 > 探测 > 预设 > 地址 判一次
  const [layout, setLayout] = useState('')
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [refreshing, setRefreshing] = useState(false)
  const [refreshNote, setRefreshNote] = useState<{ ok: boolean; text: string } | null>(null)
  const [reprobing, setReprobing] = useState(false)
  const [layoutNote, setLayoutNote] = useState('')

  const schemeOf = useCallback((key: string) => {
    return protocols.find((item) => item.key === key)?.auth_scheme || FALLBACK_AUTH_SCHEME
  }, [protocols])

  const resetCredentials = useCallback((key: string, state?: ApiProvider['credentials'], defaults = true) => {
    setCredentialInputs(initialCredentialInputs(schemeOf(key), state, { defaults }))
    setCredentialTouched({})
    setClearCredentials(false)
  }, [schemeOf])

  useEffect(() => {
    if (!open) return
    let alive = true
    setError('')
    setRefreshNote(null)
    setLoading(true)
    const load = async () => {
      let row: ApiProvider | undefined
      if (providerId) {
        const res = await api.get<{ providers: ApiProvider[] }>('/user/api-config/providers?kind=' + kind)
        row = res.providers.find((p) => p.id === providerId)
      }
      if (!alive) return
      if (row) {
        setProvider(row)
        setName(row.name || '')
        setProtocol(row.protocol || '')
        setBaseUrl(row.base_url || '')
        setWsUrl(row.ws_url || '')
        setTtsModel(row.tts_model || '')
        resetCredentials(row.protocol || '', row.credentials, true)
        setPrimary(row.default_primary || '')
        setSecondary(row.default_secondary || '')
        setOptions(row.options || [])
        setThinking(!!row.thinking_supported)
        // 只有用户自己选过的才回填；探测/预设/猜出来的都显示「自动识别」——
        // 否则一保存就把自动结论固化成手选，之后再也不会重新判定
        setLayout(row.system_layout_source === 'user' ? row.system_layout : '')
        return
      }
      if (presetKey) {
        // 从内置清单点进来：**只预填、不落库**。
        // 以前这里直接调 connect，用户只是点开看一眼、点了取消，厂商就已经进他的配置了。
        // 真正的接入放在「保存」里（POST /providers 带 preset_key）。
        const res = await api.get<{ presets: BuiltinPreset[] }>('/user/provider-presets?kind=' + kind)
        const preset = (res.presets || []).find((p) => p.key === presetKey)
        if (!alive || !preset) return
        setProvider(null)
        setName(preset.label || '')
        setProtocol(preset.protocol || '')
        setBaseUrl(preset.base_url || '')
        setWsUrl(preset.ws_url || '')
        setTtsModel(preset.tts_model || '')
        resetCredentials(preset.protocol || '', undefined, true)
        setPrimary(preset.chat_model || preset.voice_id || '')
        setSecondary(preset.work_model || '')
        setOptions((preset.models || preset.voices || []) as ModelOption[])
        setThinking(!!preset.thinking_supported)
        setLayout('')   // 从清单点进来：布局交给判定，预设本身就是它的依据之一
      }
    }
    load()
      .catch((e) => { if (alive) setError(errorText(e, t('apiConfig:loadFailed'))) })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [open, kind, providerId, presetKey])

  // 协议清单异步到达或协议变化时，为新增字段补上初始值（不覆盖已填写的内容）
  useEffect(() => {
    if (!open) return
    const scheme = protocols.find((item) => item.key === protocol)?.auth_scheme
    if (!scheme) return
    setCredentialInputs((prev) => {
      let changed = false
      const next = { ...prev }
      for (const field of scheme.fields) {
        if (next[field.key] === undefined) {
          next[field.key] = field.type === 'text' ? (field.default || '') : ''
          changed = true
        }
      }
      return changed ? next : prev
    })
  }, [open, protocol, protocols])

  // 稳定引用：OptionRow 是 memo 的，回调每次新建会让所有行都重渲染
  const patchOption = useCallback((index: number, patch: Partial<ModelOption>) => {
    setOptions((prev) => prev.map((x, j) => (j === index ? { ...x, ...patch } : x)))
  }, [])
  const removeOption = useCallback((index: number) => {
    setOptions((prev) => prev.filter((_, j) => j !== index))
  }, [])

  const onChangeCredential = useCallback((key: string, value: string) => {
    setCredentialInputs((prev) => ({ ...prev, [key]: value }))
    setCredentialTouched((prev) => ({ ...prev, [key]: true }))
    setClearCredentials(false)
  }, [])

  const onClearCredentials = useCallback(() => {
    setClearCredentials(true)
    setCredentialInputs(initialCredentialInputs(schemeOf(protocol), undefined, { defaults: true }))
    setCredentialTouched({})
  }, [protocol, schemeOf])

  /**
   * 从端点拉一次真实模型清单。
   *
   * 不是自动的：模型是用户自己机器的状态，什么时候变了只有他知道（`ollama pull` 之后
   * 点一下即可）。也不覆盖已有的行——手动改过的显示名、手动删掉的条目都留着，
   * 因为这个清单正在支撑已经在跑的 AI，一次刷新不该把它们弄断。
   */
  const refreshModels = async () => {
    if (!baseUrl.trim()) {
      setRefreshNote({ ok: false, text: t('apiConfig:refreshNoBaseUrl') })
      return
    }
    setRefreshing(true)
    setRefreshNote(null)
    try {
      // provider_id 让后端用「这条厂商自己的 Key」；不传就会退化成"无 Key 探测"，
      // 绝不借用用户账号级 Key（Key 不跨厂商借，探测也不例外）
      const data = await api.post<{ ok: boolean; message: string; kind?: string; models?: string[] }>(
        '/user/test-api-connection',
        { api_base_url: baseUrl.trim(), api_key: credentialInputs.api_key || null, provider_id: provider?.id ?? null },
      )
      if (!data.ok) {
        // 内网地址要先"登记"（保存过才允许探）——这是探针的安全策略，不是配置写错了，
        // 所以给一句能照着做的，而不是把后端的拒绝原文摊给用户
        const text = data.kind === 'blocked_private'
          ? t('apiConfig:refreshNeedSaveFirst')
          : (data.message || t('apiConfig:refreshFailed'))
        setRefreshNote({ ok: false, text })
        return
      }
      const found = data.models || []
      if (found.length === 0) {
        setRefreshNote({ ok: false, text: t('apiConfig:refreshEmpty') })
        return
      }
      const known = new Set(options.map((o) => o.value))
      const added = found.filter((id) => !known.has(id)).map((id) => ({ value: id, label: id }))
      if (added.length === 0) {
        setRefreshNote({ ok: true, text: t('apiConfig:refreshUpToDate', { count: found.length }) })
        return
      }
      setOptions((prev) => [...prev, ...added])
      setRefreshNote({ ok: true, text: t('apiConfig:refreshAdded', { count: added.length }) })
    } catch (e) {
      setRefreshNote({ ok: false, text: errorText(e, t('apiConfig:refreshFailed')) })
    } finally {
      setRefreshing(false)
    }
  }

  /**
   * 「重新识别」：让后端读一次对端 chat 模板，并把结论存下来。
   *
   * 只在已保存的厂商上可用——地址没进库时后端不允许探私网（防扫描），所以新建的那一刻
   * 只能靠「按地址猜」；保存之后点这里才是精确结论。改了地址要先保存，按钮会跟着变灰。
   */
  const reprobeLayout = async () => {
    if (!provider?.id || !baseUrl.trim()) return
    setReprobing(true)
    setLayoutNote('')
    try {
      const r = await api.post<{ layout: string; source: string; message: string }>(
        `/user/api-config/providers/${provider.id}/probe-layout`,
      )
      setLayout(r.layout)
      setLayoutNote(r.message || t('apiConfig:reprobeLayout'))
    } catch (e) {
      setLayoutNote(errorText(e, t('apiConfig:reprobeLayout')))
    } finally {
      setReprobing(false)
    }
  }

  // 自定义新建没有预设可依据：等协议清单到了再给一个默认值（清单首个就是该类别最常用的），
  // 用户随时可以改；清单没加载出来就留空，后端按类别补默认值。
  useEffect(() => {
    if (!open || protocol) return
    const fallback = protocols[0]?.key || ''
    if (fallback) setProtocol(fallback)
  }, [open, protocols, protocol])

  const save = async () => {
    if (!name.trim()) {
      setError(t('apiConfig:nameRequired'))
      return
    }
    setSaving(true)
    setError('')
    if (kind === 'realtime' && !wsUrl.trim()) {
      setError(t('apiConfig:wsUrlRequired'))
      return
    }
    const scheme = schemeOf(protocol)
    const credentialPatch: Record<string, string> = {}
    for (const field of scheme.fields) {
      if (credentialTouched[field.key]) credentialPatch[field.key] = credentialInputs[field.key] ?? ''
    }
    const body: Record<string, unknown> = {
      name: name.trim(),
      protocol: protocol || undefined,
      base_url: baseUrl.trim(),
      ws_url: kind === 'realtime' ? wsUrl.trim() : undefined,
      default_primary: primary.trim() || null,
      default_secondary: secondary.trim() || null,
      // 语音没有副模型：合成模型单独一列，别借用 default_secondary
      tts_model: isVoice ? (ttsModel.trim() || null) : undefined,
      options: options.filter((o) => o.value.trim()),
      thinking_supported: thinking,
      system_layout: layout || null,
    }
    if (clearCredentials) body.clear_credentials = true
    else if (Object.keys(credentialPatch).length > 0) body.credentials = credentialPatch
    try {
      const created = !provider?.id
      const saved = provider?.id
        ? await api.put<ApiProvider>('/user/api-config/providers/' + provider.id, body)
        : await api.post<ApiProvider>('/user/api-config/providers', {
            ...body,
            kind,
            // 从内置清单点进来的：带上 preset_key，后端按预设补掉没填的字段
            ...(presetKey ? { preset_key: presetKey } : {}),
          })
      if (created) notifyOk(t('apiConfig:providerSavedNext'))
      onSaved(saved)
      onClose()
    } catch (e) {
      setError(errorText(e, t('apiConfig:loadFailed')))
    } finally {
      setSaving(false)
    }
  }

  const isVoice = kind === 'voice'
  // 实时语音只需一个模型名：没有 /v1/models 可刷、没有「工作模型」、没有深度推理开关
  const isRealtime = kind === 'realtime'
  const editing = !!provider?.id
  // 内置厂商的协议由预设决定；自定义厂商自己选（只有已实现的协议才会出现在列表里）
  const protocolLocked = !!provider?.preset_key || !!presetKey
  const protocolInfo = protocols.find((item) => item.key === protocol) || null
  const families = groupProtocols(protocols)
  const familyInfo = families.find((item) =>
    item.branches.some((branch) => branch.key === protocol)) || null
  const scheme = protocolInfo?.auth_scheme || provider?.auth_scheme || FALLBACK_AUTH_SCHEME
  // 换族或换分支都重置凭据输入：字段表可能整体换掉
  const chooseProtocol = (nextKey: string) => {
    if (nextKey === protocol) return
    setProtocol(nextKey)
    resetCredentials(nextKey, undefined, true)
  }
  const pickFamily = (familyKey: string) => {
    const next = families.find((item) => item.key === familyKey)?.branches[0]
    if (next) chooseProtocol(next.key)
  }
  const dialogTitle = isRealtime
    ? (editing ? t('apiConfig:editTitleRealtime') : t('apiConfig:connectTitleRealtime'))
    : isVoice
      ? (editing ? t('apiConfig:editTitleVoice') : t('apiConfig:connectTitleVoice'))
      : (editing ? t('apiConfig:providerEditTitle') : t('apiConfig:connectTitle'))

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      title={dialogTitle}
      bodyClassName="min-h-[24rem]"
      footer={
        <>
          <Button variant="ghost" size="sm" onClick={onClose}>{t('apiConfig:cancel')}</Button>
          <Button variant="primary" size="sm" loading={saving} onClick={save}>{t('apiConfig:save')}</Button>
        </>
      }
    >
      {loading ? (
        <p className="text-sm text-textMuted">{t('apiConfig:loading')}</p>
      ) : (
        <div className="space-y-3">
          {error && <p className="text-xs text-rose-400">{error}</p>}

          {/* 协议：内置厂商只读（由预设决定），自定义可选。放在最前，因为它决定了下面字段的含义。
              只读值不套用输入框样式：显示为文本行，避免被误认为禁用态的输入框。 */}
          <div className="space-y-1.5">
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-sm font-medium text-textSecondary">{t('apiConfig:protocolLabel')}</span>
              {protocolLocked && (
                <span className="text-3xs text-textMuted">{t('apiConfig:protocolFromPreset')}</span>
              )}
            </div>
            {protocolLocked ? (
              <>
                <p className="text-sm text-textPrimary">
                  {protocolInfo?.label || protocol || t('apiConfig:protocolUnknown')}
                </p>
                <p className="text-xs text-textMuted">
                  {protocolInfo?.summary || t('apiConfig:protocolHint')}
                </p>
              </>
            ) : (
              <>
                <div className="grid gap-3 sm:grid-cols-2">
                  <Select
                    label={t('apiConfig:protocolFamily')}
                    fieldSize="sm"
                    hint={familyInfo?.summary}
                    options={families.map((item) => ({ value: item.key, label: item.label }))}
                    value={familyInfo?.key || ''}
                    onChange={(e) => pickFamily(e.target.value)}
                  />
                  <Select
                    label={t('apiConfig:protocolBranch')}
                    fieldSize="sm"
                    options={(familyInfo?.branches || []).map((item) => ({
                      value: item.key, label: item.branch_label,
                    }))}
                    value={protocol}
                    onChange={(e) => chooseProtocol(e.target.value)}
                  />
                </div>
                <p className="text-xs text-textMuted">
                  {protocolInfo?.summary || t('apiConfig:protocolHint')}
                </p>
              </>
            )}
          </div>

          <Input label={t('apiConfig:providerName')} fieldSize="sm"
            value={name} onChange={(e) => setName(e.target.value)} />

          {isRealtime ? (
            <div className="space-y-3">
              <Input label={t('apiConfig:providerBaseUrlHttp')} fieldSize="sm" className="font-mono"
                value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)}
                hint={t('apiConfig:providerBaseUrlHttpHint')} />
              <Input label={t('apiConfig:providerWsUrl')} fieldSize="sm" className="font-mono"
                value={wsUrl} onChange={(e) => setWsUrl(e.target.value)}
                // i18n-exempt: 示例地址，与语言无关
                placeholder="wss://example.com/v1/realtime"
                hint={t('apiConfig:providerWsUrlHint')} />
            </div>
          ) : (
            <Input label={t('apiConfig:providerBaseUrl')} fieldSize="sm" className="font-mono"
              value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} />
          )}

          <CredentialFields
            scheme={scheme}
            values={credentialInputs}
            state={provider?.credentials}
            onChange={onChangeCredential}
            onClear={provider?.has_key ? onClearCredentials : undefined}
            clearPending={clearCredentials}
            scope="provider"
          />
          <p className="text-3xs text-textMuted">
            {clearCredentials ? t('apiConfig:credentialClearPending') : t('apiConfig:providerKeyHint')}
          </p>

          {!isVoice && !isRealtime && (
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center gap-2">
                <Button variant="secondary" size="sm" loading={refreshing} icon={<RefreshCw size={14} />}
                  onClick={refreshModels}>
                  {t('apiConfig:refreshModels')}
                </Button>
                <span className="text-3xs text-textMuted">{t('apiConfig:refreshHint')}</span>
              </div>
              {refreshNote && (
                <p className={'text-3xs ' + (refreshNote.ok ? 'text-emerald-400' : 'text-rose-400')}>
                  {refreshNote.text}
                </p>
              )}
            </div>
          )}

          <div className="grid gap-3 sm:grid-cols-2">
            {isVoice ? (
              /* 音色 id 是账号资源，只能由用户填自己账号下的；清单（providerVoices）是他自己维护的，
                 只用来"点一下填进去"，不能反过来限制填什么。 */
              <>
                <Input
                  label={t('apiConfig:providerVoicePrimary')}
                  fieldSize="sm"
                  className="font-mono"
                  value={primary}
                  onChange={(e) => setPrimary(e.target.value)}
                  placeholder={t('apiConfig:providerVoicePlaceholder')}
                  hint={t('apiConfig:providerVoiceHint')}
                />
                <Input
                  label={t('apiConfig:providerTtsModel')}
                  fieldSize="sm"
                  className="font-mono"
                  value={ttsModel}
                  onChange={(e) => setTtsModel(e.target.value)}
                  hint={t('apiConfig:providerTtsModelHint')}
                />
              </>
            ) : (
              <Select
                label={isRealtime ? t('apiConfig:providerPrimaryRealtime') : t('apiConfig:providerPrimary')}
                fieldSize="sm"
                placeholder={t('apiConfig:pickModel')}
                options={options.filter((o) => o.value).map((o) => ({ value: o.value, label: o.label || o.value }))}
                value={primary}
                onChange={(e) => setPrimary(e.target.value)}
              />
            )}
            {!isVoice && !isRealtime && (
              <Select
                label={t('apiConfig:providerSecondary')}
                fieldSize="sm"
                placeholder={t('apiConfig:pickModel')}
                options={options.filter((o) => o.value).map((o) => ({ value: o.value, label: o.label || o.value }))}
                value={secondary}
                onChange={(e) => setSecondary(e.target.value)}
              />
            )}
          </div>

          <div className="space-y-2">
            <span className="text-3xs text-textMuted">
              {isVoice
                ? t('apiConfig:providerVoices')
                : isRealtime
                  ? t('apiConfig:providerModelsRealtime')
                  : t('apiConfig:providerModels')}
            </span>
            {/* 列头：和数据行共用同一套 grid 轨道，否则 flex 下两个输入框宽度随内容浮动，表头必然错位 */}
            <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_2rem] gap-2">
              <span className="text-3xs text-textMuted">
                {isVoice ? t('apiConfig:modelValueVoice') : t('apiConfig:modelValue')}
              </span>
              <span className="text-3xs text-textMuted">{t('apiConfig:modelLabel')}</span>
              <span />
            </div>
            {options.map((opt, i) => (
              <OptionRow
                key={i}
                index={i}
                value={opt.value}
                label={opt.label}
                valuePlaceholder={isVoice ? t('apiConfig:modelValueVoice') : t('apiConfig:modelValue')}
                labelPlaceholder={t('apiConfig:modelLabel')}
                onPatch={patchOption}
                onRemove={removeOption}
              />
            ))}
            <Button variant="ghost" size="sm" icon={<Plus size={14} />}
              onClick={() => setOptions((prev) => [...prev, { value: '', label: '' }])}>
              {isVoice ? t('apiConfig:addVoice') : t('apiConfig:addModel')}
            </Button>
            {isRealtime && (
              <p className="text-3xs text-textMuted">{t('apiConfig:realtimeVoiceNote')}</p>
            )}
          </div>

          {/* 两列同构：标签在上、控件在下。混用「有 label 的 Select」和「没 label 的 Button」
              会让两个控件基线错开，看起来像没对齐。语音用不上这两项，直接不出现 */}
          {!isVoice && !isRealtime && (
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <span className="block text-xs font-medium text-textSecondary">
                  {t('apiConfig:thinkingTitle')}
                </span>
                <Button size="sm" variant="secondary" className={'mt-1.5 ' + (thinking ? 'is-active' : '')}
                  onClick={() => setThinking((v) => !v)}>
                  {thinking ? t('apiConfig:thinkingOn') : t('apiConfig:thinkingOff')}
                </Button>
              </div>
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="block text-xs font-medium text-textSecondary">
                    {t('apiConfig:providerSystemLayout')}
                  </span>
                  <Button variant="ghost" size="sm"
                    icon={reprobing ? <Loader2 size={12} className="animate-spin" /> : <RefreshCw size={12} />}
                    disabled={reprobing || !provider?.id || !baseUrl.trim()
                      || baseUrl.trim() !== provider.base_url}
                    onClick={reprobeLayout}>
                    {t('apiConfig:reprobeLayout')}
                  </Button>
                </div>
                <Select fieldSize="sm" className="mt-1.5"
                  options={[
                    { value: '', label: t('apiConfig:layoutAuto') },
                    { value: 'anywhere', label: t('apiConfig:layoutAnywhere') },
                    { value: 'leading', label: t('apiConfig:layoutLeading') },
                    { value: 'none', label: t('apiConfig:layoutNone') },
                  ]}
                  value={layout} onChange={(e) => setLayout(e.target.value)} />
                {layoutNote && <p className="mt-1 text-3xs text-textMuted">{layoutNote}</p>}
              </div>
            </div>
          )}
        </div>
      )}
    </Modal>
  )
}
