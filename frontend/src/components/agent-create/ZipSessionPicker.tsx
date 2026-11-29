/**
 * DeepSeek 官方导出包（zip）的会话选择器
 *
 * 为什么在浏览器里解包：导出包常有几百 MB，而用户只想导入其中一篇。整包上传既慢又占
 * 服务端磁盘，还会撞上代理的体积上限。这里只解 chat_session_index.json 列出会话，
 * 用户单选一篇后把那一篇正文分片上传——压缩包始终不离开浏览器。
 *
 * 索引与正文的路径取自官方导出包的实测结构（chat_session_index.json +
 * chat_sessions/<id>.json）。没有索引文件就明确说「这个包不认识」，不猜别的结构。
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { AlertTriangle, Loader2, Pin, Search, X } from 'lucide-react'
import { useLang, useT } from '../../i18n/I18nContext'
import { Button, Input } from '../ui'
import { fmtDate } from '../../utils/time'
import { formatFileSize } from '../../utils/format'
import { openZip, ZipError, type ZipArchive, type ZipErrorCode } from '../../utils/zipReader'
import { matchPackageProfile, sessionPathFor, type PackageProfile } from '../../utils/packageProfile'
import { fetchPackageProfiles } from '../../utils/packageProfileApi'
import {
  ChunkUploadError,
  getUploadLimits,
  uploadBlob,
  type ChunkUploadErrorCode,
  type ChunkUploadProgress,
} from '../../utils/upload'
import { resolveChatImportUpload } from './creationApi'
import type { TranscriptStats } from './ChatImportPanel'

/** 列表一次渲染多少行：导出包的会话数可能上千，全量挂 DOM 会明显卡输入 */
const PAGE_SIZE = 50

type Translate = (path: string, vars?: Record<string, string | number>) => string

type Phase = 'opening' | 'list' | 'uploading' | 'resolving' | 'failed'

interface SessionRow {
  id: string
  title: string
  pinned: boolean
  /** 导出索引里的 message_count；缺失时按 0 显示（不是 0 条，只是索引没给） */
  messageCount: number
  /** updated_at 优先，没有就退回 inserted_at；两种可能是 ISO 串也可能是毫秒数 */
  updatedAt: string | number | null
}

/** 服务端解析出的导入材料：与 /chat-import/resolve 的返回结构一致 */
export interface ZipImportPayload {
  transcript: Record<string, unknown>
  stats: TranscriptStats
  warnings: string[]
  suggested_summary?: string
  /** resolve-upload 落库后的导入资料 id：挂到草稿上，创建助手据此检索正文 */
  import_id?: number | null
}

/** 失败分成两类：包打不开（结构问题）和上传/解析失败。渲染时再翻译，避免 effect 依赖语言 */
type Failure =
  | { kind: 'zip'; code: ZipErrorCode; detail: string }
  | { kind: 'upload'; code: ChunkUploadErrorCode; detail: string; limit?: number }
  | { kind: 'api'; detail: string }

function describeFailure(failure: Failure, t: Translate): string {
  // 拿不到包型清单是网络/后端的问题，不能报成「压缩包损坏」
  if (failure.kind === 'api') return t('modal:importZipProfilesFailed')
  if (failure.kind === 'zip') {
    switch (failure.code) {
      case 'not_zip': return t('modal:importZipNotZip')
      case 'unsupported':
      case 'encrypted': return t('modal:importZipUnsupported')
      case 'too_large': return t('modal:importZipEntryTooLarge')
      case 'not_found': return t('modal:importZipNotRecognized')
      default: return t('modal:importZipOpenFailed', { err: failure.detail })
    }
  }
  switch (failure.code) {
    case 'too_large': {
      // 上限由服务端策略下发、随错误一起带回来。缺了就说明不是正常路径，
      // 这里不编一个数字出来——通用的上传失败文案比一个错的上限诚实
      if (!failure.limit) return t('modal:importZipUploadFailed', { err: 'too large' })
      return t('modal:importZipTooLarge', { max: formatFileSize(failure.limit) })
    }
    case 'resolve_failed': return t('modal:importZipResolveFailed', { err: failure.detail })
    default: return t('modal:importZipUploadFailed', { err: failure.detail })
  }
}

/** 索引不是数组 / 元素缺 id 都算「结构不认识」：宁可明确拒绝，也不按猜测的字段拼列表。
 *  字段名来自后端下发的 profile（不同平台叫法不同），所以这里只认映射，不认具体名字。 */
function readSessionIndex(text: string, fields: Record<string, string>): SessionRow[] | null {
  let raw: unknown
  try {
    raw = JSON.parse(text)
  } catch {
    return null
  }
  if (!Array.isArray(raw)) return null
  const rows: SessionRow[] = []
  for (const item of raw) {
    if (!item || typeof item !== 'object') return null
    const record = item as Record<string, unknown>
    // 统一叫法 → 包里的实际字段名，映射由 profile 提供
    const pick = (key?: string) => (key ? record[key] : undefined)
    const rawId = pick(fields.id)
    const id = typeof rawId === 'string'
      ? rawId
      : typeof rawId === 'number' ? String(rawId) : ''
    if (!id) return null
    const rawTitle = pick(fields.title)
    const title = typeof rawTitle === 'string' && rawTitle.trim() ? rawTitle.trim() : id
    const rawUpdated = pick(fields.updatedAt) ?? pick(fields.insertedAt)
    const updatedAt = typeof rawUpdated === 'string' || typeof rawUpdated === 'number'
      ? rawUpdated
      : null
    const rawCount = pick(fields.count)
    rows.push({
      id,
      title,
      pinned: pick(fields.pinned) === true,
      messageCount: typeof rawCount === 'number' && Number.isFinite(rawCount) ? rawCount : 0,
      updatedAt,
    })
  }
  return rows
}

export default function ZipSessionPicker({ file, onResolved, onCancel }: {
  file: File
  /** 解析完成：交给父组件走现有的 resolved 预览，不在这里重复实现 */
  onResolved: (payload: ZipImportPayload) => void
  /** 回到「选择文件」：换一个包或干脆改用粘贴 */
  onCancel: () => void
}) {
  const t = useT()
  const lang = useLang()
  const [phase, setPhase] = useState<Phase>('opening')
  const [archive, setArchive] = useState<ZipArchive | null>(null)
  // 后端下发的包型描述：界面与取文件路径都按它来，组件不认识任何平台
  const [profile, setProfile] = useState<PackageProfile | null>(null)
  const [rows, setRows] = useState<SessionRow[]>([])
  const [query, setQuery] = useState('')
  const [limit, setLimit] = useState(PAGE_SIZE)
  const [selectedId, setSelectedId] = useState('')
  const [failure, setFailure] = useState<Failure | null>(null)
  const [progress, setProgress] = useState<ChunkUploadProgress | null>(null)
  const abortRef = useRef<AbortController | null>(null)

  // 打开 zip 只解析中央目录（见 zipReader）：这里不读任何正文，几百 MB 的包也只碰索引
  useEffect(() => {
    let disposed = false
    setPhase('opening')
    setFailure(null)
    setRows([])
    setArchive(null)
    setProfile(null)
    setSelectedId('')
    setQuery('')
    setLimit(PAGE_SIZE)
    setProgress(null)

    const load = async () => {
      try {
        // 包型清单与解包并行：前者决定「用哪个界面、按哪个路径取文件」，
        // 几百字节，藏在读中央目录（393KB）后面，用户感知不到
        const [zip, profiles] = await Promise.all([openZip(file), fetchPackageProfiles()])
        if (disposed) return
        const matched = matchPackageProfile(zip.entries.map((entry) => entry.name), profiles)
        // 认不出就直说「这个包不认识」，不按猜测的字段拼列表
        if (!matched) throw new ZipError('not_found', 'no package profile matches this archive')
        // 这一版只实现「索引 + 分篇」：single_file（一个文件装全部会话）要另一套
        // 流式读取器，等拿到真实样本再补，不在这里猜
        if (matched.layout !== 'per_session' || !matched.index) {
          throw new ZipError('unsupported', 'package layout not implemented: ' + matched.layout)
        }
        const indexEntry = zip.findEntry(matched.index.path)
        if (!indexEntry) throw new ZipError('not_found', 'index file missing: ' + matched.index.path)
        const parsed = readSessionIndex(await zip.readText(indexEntry), matched.index.fields)
        if (!parsed) throw new ZipError('not_found', 'index shape unexpected')
        if (disposed) return
        setProfile(matched)
        setArchive(zip)
        setRows(parsed)
        setPhase('list')
      } catch (error) {
        if (disposed) return
        // ZipError 是包的问题；其余基本是拿不到包型清单——不能报成「压缩包损坏」
        setFailure(error instanceof ZipError
          ? { kind: 'zip', code: error.code, detail: error.message }
          : { kind: 'api', detail: String((error as Error)?.message || error) })
        setPhase('failed')
      }
    }
    load()
    return () => { disposed = true }
  }, [file])

  // 组件卸载时掐断上传：用户切走页面后不该继续往服务端灌分片
  useEffect(() => () => { abortRef.current?.abort() }, [])

  const filtered = useMemo(() => {
    const keyword = query.trim().toLowerCase()
    if (!keyword) return rows
    // 标题可能很长、id 是 uuid：两种都能搜，用户不必知道导出包里的 id 长什么样
    return rows.filter((row) => row.title.toLowerCase().includes(keyword) || row.id.toLowerCase().includes(keyword))
  }, [rows, query])
  const visible = useMemo(() => filtered.slice(0, limit), [filtered, limit])
  const remaining = filtered.length - visible.length
  const selected = selectedId ? rows.find((row) => row.id === selectedId) || null : null
  const percentage = progress && progress.total > 0
    ? Math.min(100, Math.round((progress.sent / progress.total) * 100))
    : 0

  const startUpload = async () => {
    if (!archive || !selected || !profile) return
    // 正文路径由 profile 的模板给出，组件不知道它长什么样
    const sessionPath = sessionPathFor(profile, selected.id)
    const entry = sessionPath ? archive.findEntry(sessionPath) : undefined
    if (!entry) {
      setFailure({ kind: 'zip', code: 'not_found', detail: 'session body missing' })
      return
    }
    // 超限时连上传都不开始：这一篇可能上不去，用户不必先等一轮 init。
    // 上限按「导入」这个用途取——它和附件是两个业务口径，不能互相顶替
    const limits = await getUploadLimits()
    const importMax = limits.max_bytes_by_purpose.chat_import ?? limits.channel_max_bytes
    if (entry.size > importMax) {
      setFailure({ kind: 'upload', code: 'too_large', detail: '', limit: importMax })
      return
    }

    const controller = new AbortController()
    abortRef.current = controller
    setFailure(null)
    setProgress({ sent: 0, total: entry.size, chunkIndex: 0, chunkCount: 0 })
    setPhase('uploading')
    try {
      const bytes = await archive.readBytes(entry)
      const blob = new Blob([bytes], { type: 'application/json' })
      // 单篇会话通常在几 MB 以内：uploadBlob 会挑直传，大篇才切分片
      const uploaded = await uploadBlob(blob, {
        // 文件名用 id，与包内一致：后端只拿它登记，真正的标题来自正文解析
        filename: selected.id + '.json',
        purpose: 'chat_import',
        signal: controller.signal,
        onProgress: setProgress,
      })
      setPhase('resolving')
      const payload = await resolveChatImportUpload<ZipImportPayload>(uploaded.uploadId)
      // 后端正常会回 transcript/stats；回了个空壳就明说解析失败，别让父组件的预览页崩在这里
      if (!payload?.transcript || !payload.stats) {
        throw new ChunkUploadError('resolve_failed', 'resolve response is incomplete')
      }
      onResolved(payload)
    } catch (error) {
      // 解压阶段出问题还是包的问题（损坏 / zip64 / 浏览器没解压器），不该说成「上传失败」
      if (error instanceof ZipError) {
        setFailure({ kind: 'zip', code: error.code, detail: error.message })
      } else if (error instanceof ChunkUploadError) {
        if (error.code === 'canceled') {
          // 取消是用户的主动行为，不是错误：退回列表让他重选或换文件
          setPhase('list')
          setProgress(null)
          return
        }
        setFailure({ kind: 'upload', code: error.code, detail: error.detail, limit: error.limit })
      } else {
        setFailure({ kind: 'upload', code: 'chunk_failed', detail: String((error as Error)?.message || error) })
      }
      setPhase('list')
      setProgress(null)
    } finally {
      abortRef.current = null
    }
  }

  const failureText = failure ? describeFailure(failure, t) : ''

  return (
    <div className="rounded-card border border-border bg-surface p-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate text-xs font-medium text-textPrimary">{file.name}</p>
          <p className="mt-0.5 text-3xs text-textMuted">
            {profile ? profile.platform + ' · ' : ''}{t('modal:importZipBrowserOnly')}
          </p>
        </div>
        {phase !== 'uploading' && phase !== 'resolving' && (
          <Button size="xs" variant="ghost" icon={<X size={12} />} onClick={onCancel}>
            {t('modal:importZipChangeFile')}
          </Button>
        )}
      </div>

      {failureText && (
        <p className="mt-2 flex items-start gap-1.5 text-3xs text-rose-400">
          <AlertTriangle size={12} className="mt-0.5 shrink-0" /> {failureText}
        </p>
      )}

      {phase === 'opening' && (
        <p className="mt-3 flex items-center gap-2 text-3xs text-textMuted">
          <Loader2 size={12} className="animate-spin" /> {t('modal:importZipOpening')}
        </p>
      )}

      {phase === 'list' && (
        <div className="mt-2">
          <Input
            fieldSize="sm"
            icon={<Search size={13} />}
            value={query}
            onChange={(event) => { setQuery(event.target.value); setLimit(PAGE_SIZE) }}
            placeholder={t('modal:importZipSearch')}
            aria-label={t('modal:importZipSearch')}
          />
          {filtered.length > 0 && (
            <p className="mt-2 text-3xs text-textMuted">
              {t('modal:importZipCount', { shown: visible.length, total: filtered.length })}
            </p>
          )}
          {filtered.length === 0 ? (
            <p className="py-6 text-center text-3xs text-textMuted">{t('modal:importZipEmpty')}</p>
          ) : (
            <div role="radiogroup" aria-label={t('modal:importZipListLabel')} className="mt-1 max-h-[320px] space-y-1 overflow-y-auto pr-0.5">
              {visible.map((row) => {
                const isSelected = row.id === selectedId
                const when = row.updatedAt === null ? '' : fmtDate(row.updatedAt, lang)
                return (
                  // ui-standard-ignore: 会话列表整行可点条目（标题+两行元信息+单选圈），不是按钮形态
                  <button
                    key={row.id}
                    type="button"
                    role="radio"
                    aria-checked={isSelected}
                    onClick={() => setSelectedId(row.id)}
                    className={`flex w-full items-start gap-2.5 rounded-card border px-3 py-2 text-left transition-colors ${
                      isSelected
                        ? 'border-primary-400 bg-primary-500/10'
                        : 'border-transparent hover:bg-elevated'
                    }`}
                  >
                    <span className={`mt-0.5 flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-full border ${
                      isSelected ? 'border-primary-400' : 'border-border'
                    }`}>
                      {isSelected && <span className="h-1.5 w-1.5 rounded-full bg-primary-400" />}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center gap-1.5">
                        {row.pinned && <Pin size={11} className="shrink-0 text-primary-400" />}
                        <span className="truncate text-xs text-textPrimary">{row.title}</span>
                        {row.pinned && (
                          <span className="shrink-0 text-3xs text-primary-400">{t('modal:importZipPinned')}</span>
                        )}
                      </span>
                      <span className="mt-0.5 flex flex-wrap items-center gap-x-2 text-3xs text-textMuted">
                        <span>{t('modal:importZipMessageCount', { n: row.messageCount })}</span>
                        {when && <span>{t('modal:importZipUpdated', { date: when })}</span>}
                      </span>
                    </span>
                  </button>
                )
              })}
            </div>
          )}

          <div className="mt-2 flex flex-wrap items-center gap-2">
            {remaining > 0 && (
              <Button size="xs" variant="ghost" onClick={() => setLimit((current) => current + PAGE_SIZE)}>
                {t('modal:importZipLoadMore', { n: remaining })}
              </Button>
            )}
            <Button size="sm" onClick={startUpload} disabled={!selected}>
              {t('modal:importZipConfirm')}
            </Button>
            <span className="text-3xs text-textMuted">{t('modal:importZipUploadHint')}</span>
          </div>
        </div>
      )}

      {(phase === 'uploading' || phase === 'resolving') && (
        <div className="mt-3">
          <div className="flex items-baseline justify-between gap-2 text-xs">
            <span className="text-textSecondary">
              {phase === 'resolving'
                ? t('modal:importZipResolving')
                : t('modal:importZipUploading', { pct: percentage })}
            </span>
            {progress && progress.chunkCount > 0 && (
              <span className="tabular-nums text-3xs text-textMuted">
                {t('modal:importZipChunkProgress', { index: progress.chunkIndex, total: progress.chunkCount })}
              </span>
            )}
          </div>
          <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-canvas">
            <div className="h-full rounded-full bg-primary-500 transition-all" style={{ width: `${percentage}%` }} />
          </div>
          {phase === 'uploading' && (
            <div className="mt-2">
              <Button size="xs" variant="outline" onClick={() => abortRef.current?.abort()}>
                {t('modal:importZipCancelUpload')}
              </Button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
