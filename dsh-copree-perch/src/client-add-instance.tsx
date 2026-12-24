// SPDX-License-Identifier: MIT
/**
 * 添加 AI 表单：填写外驻令牌、模式与可选工作区名，提交给宿主端点校验并接入。
 * Copree 地址来自管理器设置里的统一地址；令牌只存在于提交请求中，不在浏览器持久化。
 */
import { useEffect, useId, useState } from 'react'
import styles from './panel.module.css'
import { apiJson } from './client-http.ts'

interface PresetOption {
  id: string
  name: string
  description?: string
}

/** 添加一只 AI：表单填写令牌、模式与工作区名，提交给宿主端点校验并接入；令牌不留在浏览器。 */
export default function AddInstanceForm({ onCancel, onSaved }: {
  onCancel: () => void
  onSaved: (key: string) => void | Promise<void>
}) {
  const uid = useId()
  const [baseUrl, setBaseUrl] = useState('')
  const [presets, setPresets] = useState<PresetOption[]>([])
  const [settingsError, setSettingsError] = useState<string | null>(null)
  const [presetId, setPresetId] = useState('')
  const [workspaceTitle, setWorkspaceTitle] = useState('')
  const [token, setToken] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const baseId = 'perch-add-base-' + uid
  const tokenId = 'perch-add-token-' + uid
  const presetIdAttr = 'perch-add-preset-' + uid
  const workspaceId = 'perch-add-workspace-' + uid

  useEffect(() => {
    let alive = true
    void apiJson<{ baseUrl?: string; presets?: PresetOption[] }>('/copree-perch/settings')
      .then((result) => {
        if (!alive) return
        setBaseUrl(typeof result.baseUrl === 'string' ? result.baseUrl : '')
        setPresets(Array.isArray(result.presets) ? result.presets : [])
      })
      .catch((reason: unknown) => {
        if (alive) setSettingsError(reason instanceof Error ? reason.message : String(reason))
      })
    return () => { alive = false }
  }, [])

  const submit = async () => {
    if (busy || token.trim() === '') return
    setBusy(true)
    setError(null)
    try {
      const result = await apiJson<{ key?: string }>('/copree-perch/instances', {
        method: 'POST',
        body: JSON.stringify({
          token: token.trim(),
          presetId,
          workspaceTitle: workspaceTitle.trim(),
        }),
      })
      setToken('')
      await onSaved(result.key ?? '')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className={styles.root}>
      <div className={styles.head}>
        <span className={styles.title}>添加 AI</span>
        <span className={styles.spacer} />
        <button type="button" className={styles.btn} disabled={busy} onClick={onCancel}>返回</button>
      </div>
      <section className={styles.panel}>
        <p className={styles.hint + ' ' + styles.panelLead}>
          在 Copree 对应 AI 的「外驻」页签创建外驻，复制令牌并填入。令牌只保存在宿主侧，保存后不再显示。
        </p>
        <div className={styles.fieldRow}>
          <label className={styles.fieldLabel} htmlFor={baseId}>Copree 地址（统一）</label>
          <input
            id={baseId}
            className={styles.field}
            value={baseUrl === '' ? '读取中…' : baseUrl}
            readOnly
          />
          <span className={styles.hint}>
            {settingsError === null
              ? '所有 AI 共用这一个地址，可在设置页「栖木」分区修改；可粘贴 Copree 外驻页面给出的 MCP 地址。'
              : '读取统一地址失败：' + settingsError + '。保存时宿主仍使用设置页里的统一地址。'}
          </span>
        </div>
        <div className={styles.fieldRow}>
          <label className={styles.fieldLabel} htmlFor={tokenId}>外驻令牌</label>
          <input
            id={tokenId}
            className={styles.field}
            type="password"
            value={token}
            placeholder="cpe_…"
            autoComplete="off"
            spellCheck={false}
            onChange={(event) => { setToken(event.target.value) }}
            onKeyDown={(event) => { if (event.key === 'Enter') void submit() }}
          />
          <span className={styles.hint}>令牌以 cpe_ 开头；明文只在 Copree 创建外驻时显示一次。</span>
        </div>
        <div className={styles.fieldRow}>
          <label className={styles.fieldLabel} htmlFor={presetIdAttr}>模式</label>
          <select
            id={presetIdAttr}
            className={styles.field}
            value={presetId}
            onChange={(event) => { setPresetId(event.target.value) }}
          >
            <option value="">默认</option>
            {presets.map((preset) => (
              <option key={preset.id} value={preset.id}>
                {preset.name === preset.id ? preset.id : preset.name + '（' + preset.id + '）'}
              </option>
            ))}
          </select>
          <span className={styles.hint}>
            新建对话使用此模式；「默认」沿用 DSH 当前默认模式。已有对话不改模式。
          </span>
        </div>
        <div className={styles.fieldRow}>
          <label className={styles.fieldLabel} htmlFor={workspaceId}>工作区名称</label>
          <input
            id={workspaceId}
            className={styles.field}
            value={workspaceTitle}
            placeholder="留空使用平台 AI 名"
            spellCheck={false}
            onChange={(event) => { setWorkspaceTitle(event.target.value) }}
          />
          <span className={styles.hint}>工作区标题；新建对话自动命名为「AI 名 · 帧标签」或「AI 名 · 单会话」。</span>
        </div>
        <div className={styles.actions}>
          <button
            type="button"
            className={styles.btn + ' ' + styles.btnPrimary}
            disabled={busy || token.trim() === ''}
            onClick={() => { void submit() }}
          >
            {busy ? '正在验证并接入…' : '添加并接入'}
          </button>
          {error === null
            ? <span className={styles.note}>保存后立即启动，无需重启 DSH</span>
            : <span className={styles.err}>{error}</span>}
        </div>
      </section>
    </div>
  )
}
