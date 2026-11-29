/**
 * 从聊天记录导入 —— 创建 AI 的第三个入口。
 *
 * 两步：选来源（链接 / 上传文件 / 粘贴全文）→ 预览（多少条、什么平台、几个附件没有原文件）
 * → 确认后直接带着这份对话进创建助手。解析在服务端（`/chat-import/resolve`），
 * 这一页只负责把「要导入什么」拿全，并让用户在真的落库之前看清楚。
 *
 * 2026-11-29 起「智能整理」不再是必经步骤：导入资料以 import_id 挂在草稿上，
 * 摘要由后端放进创建助手的上下文，正文由 search_import 工具按需检索——
 * 提炼人设这件事交给创建助手在对话里做，这一页只管「导入什么」。
 *
 * 链接这一格需要抓取插件：没装插件时后端回 409，这里直接把话说在前面，
 * 而不是等用户点了才报错。粘贴与上传永远可用——那是保底路径。
 */
import { useRef, useState } from 'react'
import { Link2, Upload, ClipboardPaste, AlertTriangle, ArrowLeft, FileText } from 'lucide-react'
import { api } from '../../api/client'
import { useT } from '../../i18n/I18nContext'
import { Button } from '../ui'
import ZipSessionPicker, { type ZipImportPayload } from './ZipSessionPicker'

export interface TranscriptStats {
  messages: number
  user_messages: number
  assistant_messages: number
  attachments: number
  missing_attachments: number
  first_at: string | null
  last_at: string | null
}

export interface ResolvedImport {
  transcript: Record<string, unknown>
  stats: TranscriptStats
  warnings: string[]
  origin: string
  /** 服务端落库的导入资料 id：挂到草稿上，创建助手才能检索到正文、建成后落历史 */
  import_id: number | null
}

type SourceType = 'url' | 'text' | 'file'

export default function ChatImportPanel({ onReady, onBack }: {
  /** 确认导入：父组件会建草稿、挂 import_id，然后直接进创建助手 */
  onReady: (resolved: ResolvedImport) => void | Promise<void>
  onBack: () => void
}) {
  const t = useT()
  const [type, setType] = useState<SourceType>('url')
  const [url, setUrl] = useState('')
  const [text, setText] = useState('')
  const [fileName, setFileName] = useState<string | null>(null)
  // 选中 zip 后把它交给 ZipSessionPicker：几百 MB 的包不进 text，也不整体读进内存
  const [zipFile, setZipFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [resolved, setResolved] = useState<ResolvedImport | null>(null)
  // 确认后父组件要建草稿 + 挂 import_id，两次请求；这段时间按钮该转起来
  const [preparing, setPreparing] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)

  const pickFile = async (file: File | null) => {
    if (!file) return
    setError('')
    setZipFile(null)
    // .zip 是容器：按文本读只会得到乱码，几百 MB 还会把标签页卡死。
    // 交给 ZipSessionPicker 在浏览器里按需解包，只把选中的那一篇正文传上去
    if (/\.zip$/i.test(file.name)) {
      setZipFile(file)
      setFileName(file.name)
      setText('')
      return
    }
    try {
      setText(await file.text())
      setFileName(file.name)
    } catch {
      setError(t('modal:importReadFailed'))
    }
  }

  /** zip 里选中一篇并上传成功后，走与 /chat-import/resolve 完全相同的预览状态 */
  const applyZipResolved = (payload: ZipImportPayload) => {
    setZipFile(null)
    const origin = String((payload.transcript as any)?.origin?.platform || '')
    setResolved({
      transcript: payload.transcript,
      stats: payload.stats,
      warnings: payload.warnings,
      origin,
      import_id: payload.import_id ?? null,
    })
  }

  const resolve = async () => {
    setBusy(true)
    setError('')
    try {
      // 上传文件在前端读成文本再提交：解析只看内容（JSON / Markdown / 纯文本都是文本），
      // 服务端不必为"文件"再开一条接收通道，文件名只用来给这段对话起标题
      const source = type === 'url'
        ? { type: 'url', value: url.trim() }
        : { type: 'text', value: text, filename: fileName || undefined }
      const res = await api.post<{
        transcript: Record<string, unknown>
        stats: TranscriptStats
        warnings: string[]
        import_id?: number | null
      }>('/chat-import/resolve', { source })
      const origin = String((res.transcript as any)?.origin?.platform || '')
      setResolved({
        transcript: res.transcript,
        stats: res.stats,
        warnings: res.warnings,
        origin,
        import_id: res.import_id ?? null,
      })
    } catch (err: any) {
      setError(err?.message || t('modal:importFailed'))
    } finally {
      setBusy(false)
    }
  }

  const canResolve = type === 'url' ? url.trim().length > 0 : text.trim().length > 0
  const tabs: Array<{ id: SourceType; icon: typeof Link2; label: string }> = [
    { id: 'url', icon: Link2, label: t('modal:importSourceUrl') },
    { id: 'file', icon: Upload, label: t('modal:importSourceFile') },
    { id: 'text', icon: ClipboardPaste, label: t('modal:importSourceText') },
  ]

  return (
    <div className="flex h-full flex-col bg-canvas">
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-[720px] px-4 py-5 md:px-6 md:py-6">
          <button onClick={onBack} className="mb-4 inline-flex items-center gap-1 text-xs text-textMuted hover:text-textSecondary">
            <ArrowLeft size={13} /> {t('modal:importBack')}
          </button>
          <h2 className="text-lg font-semibold text-textPrimary">{t('modal:importTitle')}</h2>
          <p className="mt-1 text-xs text-textSecondary">{t('modal:importHint')}</p>

          {/* 未解析前：选来源 */}
          {!resolved && (
            <>
              <div className="mt-4 flex gap-1.5">
                {tabs.map(({ id, icon: Icon, label }) => (
                  <Button
                    key={id}
                    size="sm"
                    variant={type === id ? 'tinted' : 'ghost'}
                    icon={<Icon size={13} />}
                    onClick={() => { setType(id); setError('') }}
                  >
                    {label}
                  </Button>
                ))}
              </div>

              <div className="mt-3">
                {type === 'url' && (
                  <div>
                    <input
                      value={url}
                      onChange={(e) => setUrl(e.target.value)}
                      placeholder="https://chat.deepseek.com/share/…"
                      className="field w-full text-sm"
                    />
                    <p className="mt-1.5 text-3xs text-textMuted">{t('modal:importUrlHint')}</p>
                  </div>
                )}
                {type === 'file' && (
                  zipFile ? (
                    // 选中 zip 后这一格直接换成会话选择器：解包、选一篇、分片上传都在里面
                    <ZipSessionPicker
                      file={zipFile}
                      onResolved={applyZipResolved}
                      onCancel={() => { setZipFile(null); setFileName(null) }}
                    />
                  ) : (
                    <div>
                      {/* ui-standard-ignore: 整块可拖可点的文件选择区（虚线框 + 图标 + 说明），不是按钮形态 */}
                      <button
                        type="button"
                        onClick={() => fileRef.current?.click()}
                        className="flex w-full flex-col items-center gap-2 rounded-card border border-dashed border-border px-4 py-8 text-textMuted transition-colors hover:border-primary-400/60 hover:text-textSecondary"
                      >
                        <FileText size={22} />
                        <span className="text-xs">{fileName || t('modal:importFilePick')}</span>
                        <span className="text-3xs">{t('modal:importFileFormats')}</span>
                      </button>
                      <input
                        ref={fileRef}
                        type="file"
                        accept=".zip,.json,.txt,.md,application/zip,application/json,text/plain,text/markdown"
                        className="hidden"
                        onChange={(e) => pickFile(e.target.files?.[0] || null)}
                      />
                    </div>
                  )
                )}
                {type === 'text' && (
                  <textarea
                    value={text}
                    onChange={(e) => setText(e.target.value)}
                    rows={10}
                    placeholder={t('modal:importTextPlaceholder')}
                    className="field min-h-[220px] w-full resize-y text-sm leading-relaxed"
                  />
                )}
              </div>

              {error && (
                <p className="mt-3 flex items-start gap-1.5 text-xs text-rose-400">
                  <AlertTriangle size={13} className="mt-0.5 shrink-0" /> {error}
                </p>
              )}

              {/* zip 那条路径用自己的「确认导入」与上传进度（见 ZipSessionPicker）；
                  这一行只给链接与粘贴两种来源，选着包的时候留着它只会是个灰按钮 */}
              {!zipFile && (
                <div className="mt-4 flex items-center gap-2">
                  <Button size="sm" onClick={resolve} disabled={!canResolve || busy}>
                    {busy ? t('modal:importResolving') : t('modal:importResolve')}
                  </Button>
                  <span className="text-3xs text-textMuted">{t('modal:importResolveHint')}</span>
                </div>
              )}
            </>
          )}

          {/* 解析后：预览。看完就确认——接着直接进创建助手（左对话、右表单），
              不再先走一遍「智能整理」 */}
          {resolved && (
            <div className="mt-4">
              <div className="rounded-card border border-border bg-surface p-4">
                <p className="text-sm font-medium text-textPrimary">
                  {t('modal:importPreviewTitle').replace('{platform}', resolved.origin || t('modal:importPlatformUnknown'))}
                </p>
                <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-textSecondary">
                  <span>{t('modal:importPreviewMessages').replace('{n}', String(resolved.stats.messages))}</span>
                  <span>{t('modal:importPreviewTurns').replace('{u}', String(resolved.stats.user_messages)).replace('{a}', String(resolved.stats.assistant_messages))}</span>
                  {resolved.stats.attachments > 0 && (
                    <span className={resolved.stats.missing_attachments ? 'text-accent-400' : ''}>
                      {t('modal:importPreviewAttachments').replace('{n}', String(resolved.stats.attachments))}
                      {resolved.stats.missing_attachments > 0 &&
                        ' ' + t('modal:importPreviewMissing').replace('{n}', String(resolved.stats.missing_attachments))}
                    </span>
                  )}
                  {resolved.stats.first_at && (
                    <span>{t('modal:importPreviewRange')
                      .replace('{from}', resolved.stats.first_at.slice(0, 10))
                      .replace('{to}', (resolved.stats.last_at || resolved.stats.first_at).slice(0, 10))}</span>
                  )}
                </div>
                {resolved.warnings.length > 0 && (
                  <ul className="mt-2 space-y-1">
                    {resolved.warnings.map((w, i) => (
                      <li key={i} className="flex items-start gap-1.5 text-3xs text-accent-400">
                        <AlertTriangle size={11} className="mt-0.5 shrink-0" /> {w}
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <p className="mt-3 text-3xs text-textMuted">{t('modal:importApplyHint')}</p>
              <div className="mt-3 flex items-center gap-2">
                <Button
                  size="sm"
                  loading={preparing}
                  onClick={async () => {
                    setPreparing(true)
                    try { await onReady(resolved) } finally { setPreparing(false) }
                  }}
                >
                  {t('modal:importContinue')}
                </Button>
                <Button size="sm" variant="outline" onClick={() => { setResolved(null); setError('') }}>
                  {t('modal:importReselect')}
                </Button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
