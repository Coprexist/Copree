/**
 * 分片上传客户端 —— 平台级「按大小自适应」的统一入口。
 *
 * 为什么要自适应：一次请求的请求体受浏览器内存、反向代理体积上限、后端进程内存三层
 * 约束，这三层随部署而变。小文件（≤ CHUNK_UPLOAD_DIRECT_MAX_BYTES）一次发完最省；
 * 大文件按后端给的片大小切开，才能穿过代理、能续传、能如实报进度。
 *
 * 通道只认「upload_id」，不认识业务：complete 之后由业务方拿 upload_id 去自己的
 * 接口取走（例如聊天导入的 /chat-import/resolve-upload）。
 *
 * 这里直接 fetch 原始字节：api.post 会把 body 做 JSON.stringify，二进制走不了那条路。
 * base URL 与 Bearer 头仍复用 api/client 的同一份来源（嵌入模式的宿主代理前缀
 * 只有那里知道），不再手拼 /api。
 */
import { api, authHeaders, errorText, getApiBaseUrl } from '../api/client'

/** 服务端不可达时的兜底值。**真实阈值来自 `/user/config/upload-limits`**（见 getUploadLimits），
 *  这里只是「拉不到时也别让上传直接崩」的最后一道保险，不是真相。 */
const CHUNK_UPLOAD_MAX_BYTES = 32 * 1024 * 1024
const CHUNK_UPLOAD_DIRECT_MAX_BYTES = 8 * 1024 * 1024

export interface UploadLimits {
  /** 一片多少字节（部署契约，后端定） */
  chunk_size: number
  /** 小文件一次发完的阈值 */
  direct_max_bytes: number
  /** 分片通道能收多大：由各业务上限派生，永远 ≥ 它们 */
  channel_max_bytes: number
  /** 每个用途自己的上限（attachment / chat_import 各自独立） */
  max_bytes_by_purpose: Record<string, number>
}

const LIMITS_TTL_MS = 5 * 60 * 1000
const FALLBACK_LIMITS: UploadLimits = {
  chunk_size: CHUNK_UPLOAD_DIRECT_MAX_BYTES,
  direct_max_bytes: CHUNK_UPLOAD_DIRECT_MAX_BYTES,
  channel_max_bytes: CHUNK_UPLOAD_MAX_BYTES,
  max_bytes_by_purpose: {
    attachment: CHUNK_UPLOAD_MAX_BYTES,
    chat_import: CHUNK_UPLOAD_MAX_BYTES,
  },
}

let limitsCache: { at: number; promise: Promise<UploadLimits> } | null = null

/**
 * 取当前上传策略（缓存 5 分钟）。
 *
 * 为什么不让前端写死：管理员在管理台调的是**业务上限**，后端据此派生通道上限与直传阈值。
 * 前端自己存一份，两边一错就只能靠 413 降级来兜——那是出错之后的补救，不是设计。
 * 缓存过期最多让前端慢一拍，降级兜底仍然在：协商 + 兜底两层。
 */
export async function getUploadLimits(): Promise<UploadLimits> {
  const now = Date.now()
  if (limitsCache && now - limitsCache.at < LIMITS_TTL_MS) return limitsCache.promise
  const promise = (async (): Promise<UploadLimits> => {
    try {
      const res = await fetch(`${getApiBaseUrl()}/user/config/upload-limits`, { headers: authHeaders() })
      if (!res.ok) return FALLBACK_LIMITS
      const data = (await res.json()) as Partial<UploadLimits>
      if (!(Number(data.chunk_size) > 0) || !(Number(data.direct_max_bytes) > 0)) return FALLBACK_LIMITS
      return {
        chunk_size: Number(data.chunk_size),
        direct_max_bytes: Number(data.direct_max_bytes),
        channel_max_bytes: Number(data.channel_max_bytes) > 0
          ? Number(data.channel_max_bytes)
          : FALLBACK_LIMITS.channel_max_bytes,
        max_bytes_by_purpose: {
          ...FALLBACK_LIMITS.max_bytes_by_purpose,
          ...(data.max_bytes_by_purpose || {}),
        },
      }
    } catch {
      // 网络抖动不该让上传直接失败：用兜底值继续，服务端仍会按真实上限校验
      return FALLBACK_LIMITS
    }
  })()
  limitsCache = { at: now, promise }
  return promise
}

/** 通道的业务标记：complete 之后由谁取走这份内容 */
export type UploadPurpose = 'chat_import' | 'attachment' | 'generic'

export type ChunkUploadErrorCode =
  | 'too_large'       // 超过 max_bytes：不发请求，直接告诉用户
  | 'init_failed'     // POST /uploads 失败
  | 'direct_failed'   // POST /uploads/direct 失败
  | 'chunk_failed'    // 某一片 PUT 失败
  | 'complete_failed' // 收尾失败
  | 'resolve_failed'  // 上传成功但业务方处理失败（如导入解析）
  | 'claim_failed'    // 分片传完了，但业务端点认领（落盘入库）失败
  | 'canceled'        // 用户取消（AbortController）

export class ChunkUploadError extends Error {
  readonly code: ChunkUploadErrorCode
  /** 后端 detail 原文：调用方要展示具体原因时用它，不要自己拼一段英文 */
  readonly detail: string
  /** 触发 too_large 的那个上限（字节）。让错误自带上下文，调用方不必回头再查一次策略 */
  readonly limit?: number

  constructor(code: ChunkUploadErrorCode, message: string, detail = '', limit?: number) {
    super(message)
    this.name = 'ChunkUploadError'
    this.code = code
    this.detail = detail || message
    this.limit = limit
  }
}

export interface ChunkUploadProgress {
  /** 已发送字节：已发完的片 + 当前片已发送的部分 */
  sent: number
  /** 文件总字节 */
  total: number
  /** 当前片序号，从 1 起 */
  chunkIndex: number
  /** 总片数 */
  chunkCount: number
}

export interface UploadOptions {
  /** 后端登记的上传名（只影响列表展示与日志，正文解析出的标题会覆盖它） */
  filename: string
  /** 业务标记，默认 generic；导入传 chat_import */
  purpose?: UploadPurpose
  /** 分片路径逐片回调，按整数百分比去重；直传是一次请求，没有中间进度 */
  onProgress?: (progress: ChunkUploadProgress) => void
  /** 取消信号：abort 后本函数会 DELETE 掉半截上传，并抛 code='canceled' 的错误 */
  signal?: AbortSignal
}

export interface UploadResult {
  uploadId: string
  size: number
  /** complete / direct 返回的存档摘要：业务方要核对完整性时用，不必自己算 */
  sha256: string
}

interface UploadInitResponse {
  upload_id: string
  chunk_size: number
  max_bytes: number
  direct_max_bytes?: number
}

interface UploadDoneResponse {
  upload_id: string
  size: number
  sha256?: string
}

function isAbortError(error: unknown): boolean {
  return (error instanceof DOMException && error.name === 'AbortError')
    || (error as { name?: string } | null)?.name === 'AbortError'
}

async function readErrorDetail(res: Response): Promise<string> {
  try {
    const data = await res.clone().json()
    return errorText((data as { detail?: unknown } | null)?.detail, `HTTP ${res.status}`)
  } catch {
    return `HTTP ${res.status}`
  }
}

async function parseJson<T>(res: Response): Promise<T> {
  const text = await res.text()
  if (!text) return {} as T
  try {
    return JSON.parse(text) as T
  } catch {
    return {} as T
  }
}

/** 从响应体文本取错误原文：XHR 分支与 fetch 分支共用同一套 detail 优先级 */
function errorDetailFromText(text: string, status: number): string {
  try {
    const data = text ? JSON.parse(text) as { detail?: unknown } | null : null
    return errorText(data?.detail, `HTTP ${status}`)
  } catch {
    return `HTTP ${status}`
  }
}

async function postJson<T>(
  path: string,
  body: unknown,
  signal: AbortSignal | undefined,
  code: ChunkUploadErrorCode,
): Promise<T> {
  // complete 没有请求体：连 Content-Type 都不发，免得代理把它当成一个空的 JSON 体
  const headers: Record<string, string> = { ...authHeaders() }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const res = await fetch(`${getApiBaseUrl()}${path}`, {
    method: 'POST',
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  })
  if (!res.ok) throw new ChunkUploadError(code, await readErrorDetail(res))
  return parseJson<T>(res)
}

/** 丢弃一个上传（取消、或解析失败后的收尾）。失败不抛：调用方通常已经在错误路径上 */
export async function discardUpload(uploadId: string): Promise<void> {
  try {
    await fetch(`${getApiBaseUrl()}/uploads/${uploadId}`, {
      method: 'DELETE',
      headers: authHeaders(),
    })
  } catch {
    /* 临时文件过期后服务端会自己清；这里失败不值得再打扰用户 */
  }
}

/** 小文件：一次 POST 到齐。不重试——失败就交给调用方决定，别偷偷再传一遍 */
async function uploadDirect(file: Blob, options: UploadOptions): Promise<UploadResult> {
  const { filename, purpose = 'generic', signal } = options
  if (signal?.aborted) throw new ChunkUploadError('canceled', 'upload canceled')

  // 文件名放 query 而不是 header：中文名走 header 要自己编码，徒增一层出错面
  const query = new URLSearchParams({ filename, purpose })
  const res = await fetch(`${getApiBaseUrl()}/uploads/direct?${query.toString()}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/octet-stream', ...authHeaders() },
    body: file,
    signal,
  })
  if (!res.ok) {
    const detail = await readErrorDetail(res)
    // 413 统一归到 too_large：uploadBlob 靠它判断「是不是该退回分片」
    throw new ChunkUploadError(res.status === 413 ? 'too_large' : 'direct_failed', detail)
  }
  const data = await parseJson<UploadDoneResponse>(res)
  if (!data.upload_id) {
    throw new ChunkUploadError('direct_failed', 'upload direct response is incomplete')
  }
  return { uploadId: data.upload_id, size: Number(data.size) || file.size, sha256: data.sha256 || '' }
}

/** 单片 PUT 的返回：状态码与响应文本，供调用方按 2xx 口径判定成败 */
interface ChunkPutResult {
  status: number
  text: string
}

/**
 * 发送一片：使用 XHR。
 *
 * fetch 不提供上传方向的字节进度，片内进度只能由 XHR 的 upload.onprogress 给出；
 * 大文件的分片进度条依赖这份进度。状态判定与错误 detail 的解析规则与其余上传一致。
 */
function putChunk(
  url: string,
  chunk: Blob,
  signal: AbortSignal | undefined,
  onUploaded: (loaded: number) => void,
): Promise<ChunkPutResult> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new ChunkUploadError('canceled', 'upload canceled'))
      return
    }
    const xhr = new XMLHttpRequest()
    xhr.open('PUT', url)
    for (const [key, value] of Object.entries(authHeaders())) xhr.setRequestHeader(key, value)
    xhr.setRequestHeader('Content-Type', 'application/octet-stream')
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onUploaded(event.loaded)
    }
    const onAbort = () => xhr.abort()
    signal?.addEventListener('abort', onAbort, { once: true })
    const settle = (fn: () => void) => {
      signal?.removeEventListener('abort', onAbort)
      fn()
    }
    xhr.onload = () => settle(() => resolve({ status: xhr.status, text: xhr.responseText }))
    xhr.onerror = () => settle(() => reject(new ChunkUploadError('chunk_failed', 'upload chunk request failed')))
    xhr.onabort = () => settle(() => reject(new ChunkUploadError('canceled', 'upload canceled')))
    xhr.send(chunk)
  })
}

/**
 * 分片：init → 逐片 PUT → complete。顺序发片（不并发）：进度单调、失败点明确、
 * 后端按 index 落盘也不会因为乱序出现空洞。
 */
export async function uploadInChunks(file: Blob, options: UploadOptions): Promise<UploadResult> {
  const { filename, purpose = 'generic', onProgress, signal } = options
  // 先比上限再发 init：超限时一个请求都不该发出去。上限来自服务端策略，不是写死的
  const limits = await getUploadLimits()
  if (file.size > limits.channel_max_bytes) {
    throw new ChunkUploadError('too_large', 'file exceeds upload limit', '', limits.channel_max_bytes)
  }
  if (signal?.aborted) throw new ChunkUploadError('canceled', 'upload canceled')

  let uploadId = ''
  try {
    const init = await postJson<UploadInitResponse>(
      '/uploads',
      { filename, size: file.size, purpose },
      signal,
      'init_failed',
    )
    if (!init.upload_id || !(Number(init.chunk_size) > 0)) {
      throw new ChunkUploadError('init_failed', 'upload init response is incomplete')
    }
    uploadId = init.upload_id
    // 服务端上限可能被运维调过，以它为准再挡一次
    if (Number(init.max_bytes) > 0 && file.size > Number(init.max_bytes)) {
      throw new ChunkUploadError('too_large', 'file exceeds server upload limit')
    }

    const chunkSize = Number(init.chunk_size)
    const total = file.size
    // 空文件也发一片（后端需要至少一个 chunk 才能 complete）——正常会话正文不会为空
    const chunkCount = Math.max(1, Math.ceil(total / chunkSize))
    // XHR 的 upload 事件每秒触发数十次，按整数百分比去重后回调；片结束强制回调一次，
    // 让调用方拿到片序号，也不依赖最后一次事件恰好落在片尾字节上
    let lastPercent = -1
    let lastSent = -1
    const reportProgress = (sent: number, chunkIndex: number, force = false) => {
      const clamped = Math.max(0, Math.min(total, sent))
      const percent = total > 0 ? Math.round((clamped / total) * 100) : 100
      // 同一字节位置只回调一次；force 跳过百分比去重，保证片尾字节也回调
      if (clamped === lastSent || (!force && percent === lastPercent)) return
      lastPercent = percent
      lastSent = clamped
      onProgress?.({ sent: clamped, total, chunkIndex, chunkCount })
    }
    for (let index = 0; index < chunkCount; index++) {
      const start = index * chunkSize
      const end = Math.min(total, start + chunkSize)
      const chunkBytes = end - start
      const { status, text } = await putChunk(
        `${getApiBaseUrl()}/uploads/${uploadId}/chunks/${index}`,
        file.slice(start, end),
        signal,
        (loaded) => reportProgress(start + Math.min(loaded, chunkBytes), index + 1),
      )
      if (status < 200 || status >= 300) throw new ChunkUploadError('chunk_failed', errorDetailFromText(text, status))
      reportProgress(end, index + 1, true)
    }

    const done = await postJson<UploadDoneResponse>(
      `/uploads/${uploadId}/complete`,
      undefined,
      signal,
      'complete_failed',
    )
    if (!done.upload_id) {
      throw new ChunkUploadError('complete_failed', 'upload complete response is incomplete')
    }
    return { uploadId: done.upload_id, size: Number(done.size) || total, sha256: done.sha256 || '' }
  } catch (error) {
    // 无论失败、取消还是超限，只要 init 已经建了上传，就把半截临时文件删掉
    if (uploadId) await discardUpload(uploadId)
    if (isAbortError(error)) throw new ChunkUploadError('canceled', 'upload canceled')
    throw error
  }
}

/**
 * 统一入口：按大小选路。业务方只需要这个，不必关心直传还是分片。
 *
 * 直传被 413 拒说明后端配置的阈值比前端常量小——退回分片，这是唯一会多传一次的路径，
 * 正常情况下不该发生（两个常量在文档里约定一致）。
 */
export async function uploadBlob(file: Blob, options: UploadOptions): Promise<UploadResult> {
  const limits = await getUploadLimits()
  // 上限按**用途**取：附件与导入是两个业务口径，不能互相顶替
  const maxBytes = limits.max_bytes_by_purpose[options.purpose ?? 'generic'] ?? limits.channel_max_bytes
  if (file.size > maxBytes) {
    throw new ChunkUploadError('too_large', 'file exceeds upload limit', '', maxBytes)
  }
  if (file.size > limits.direct_max_bytes) return uploadInChunks(file, options)
  try {
    return await uploadDirect(file, options)
  } catch (error) {
    if (error instanceof ChunkUploadError && error.code === 'too_large') {
      return uploadInChunks(file, options)
    }
    throw error
  }
}

/** 哪些业务端点支持「认领」：分片传完后把 upload_id 交给它落盘，避免整块读进内存 */
const CLAIM_ENDPOINTS: Record<string, string> = {
  '/fs/upload': '/fs/claim-upload',
  '/fs/upload-attachment': '/fs/claim-attachment',
}

/**
 * 上传文件给业务端点：小文件走一次 multipart，大文件先走分片通道再认领。
 *
 * 为什么不让 api.upload 自己判断：utils/upload.ts 已经依赖 api/client，反向依赖会成环。
 * 调用方多写一个函数名的代价，换的是依赖方向始终单向。
 *
 * 大小上限仍由业务端点说了算：前端只是「不再把大文件整块塞进一个请求」，
 * 不是绕过限制——后端认领时会按当前配置再校验一次。
 *
 * onProgress 按已发送字节回调，两条路径口径一致：直传的 total 含 multipart 表单开销，
 * 分片的 total 为文件字节数；直传与分片分别由 api.upload 与 uploadBlob 上报。
 */
export async function uploadFileAdaptive(
  path: string,
  file: File,
  fields?: Record<string, string>,
  onProgress?: (sent: number, total: number) => void,
): Promise<any> {
  const claim = CLAIM_ENDPOINTS[path]
  const limits = await getUploadLimits()
  if (!claim || file.size <= limits.direct_max_bytes) {
    return api.upload(path, file, fields, onProgress) as Promise<any>
  }
  const uploaded = await uploadBlob(file, {
    filename: file.name,
    purpose: 'attachment',
    onProgress: onProgress ? ({ sent, total }) => onProgress(sent, total) : undefined,
  })
  try {
    return await postJson<Record<string, unknown>>(
      claim,
      { upload_id: uploaded.uploadId, ...(fields || {}) },
      undefined,
      'claim_failed',
    )
  } catch (error) {
    // 认领失败就别把聚合文件留在服务端：用户重试会再传一份
    await discardUpload(uploaded.uploadId)
    throw error
  }
}
