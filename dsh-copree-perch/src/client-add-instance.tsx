// SPDX-License-Identifier: MIT
/**
 * 添加 AI 表单：填写地址与外驻令牌，提交给宿主端点校验并接入。
 * 令牌只存在于提交请求中，不在浏览器持久化；成功后由父级刷新实例列表。
 */
import { useId, useState } from 'react'
import styles from './panel.module.css'
import { apiJson } from './client-http.ts'

/** 添加一只 AI：表单填写地址与外驻令牌，提交给宿主端点校验并接入；令牌不留在浏览器。 */
export default function AddInstanceForm({ onCancel, onSaved }: {
  onCancel: () => void
  onSaved: (key: string) => void | Promise<void>
}) {
  const uid = useId()
  const [baseUrl, setBaseUrl] = useState('http://127.0.0.1:5228')
  const [token, setToken] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const baseId = 'perch-add-base-' + uid
  const tokenId = 'perch-add-token-' + uid

  const submit = async () => {
    if (busy || token.trim() === '' || baseUrl.trim() === '') return
    setBusy(true)
    setError(null)
    try {
      const result = await apiJson<{ key?: string }>('/copree-perch/instances', {
        method: 'POST',
        body: JSON.stringify({ baseUrl: baseUrl.trim(), token: token.trim() }),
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
          <label className={styles.fieldLabel} htmlFor={baseId}>Copree 地址</label>
          <input
            id={baseId}
            className={styles.field}
            value={baseUrl}
            placeholder="http://127.0.0.1:5228"
            spellCheck={false}
            onChange={(event) => { setBaseUrl(event.target.value) }}
          />
          <span className={styles.hint}>宿主机访问 Copree 后端的地址，默认 http://127.0.0.1:5228。</span>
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
        <div className={styles.actions}>
          <button
            type="button"
            className={styles.btn + ' ' + styles.btnPrimary}
            disabled={busy || token.trim() === '' || baseUrl.trim() === ''}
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
