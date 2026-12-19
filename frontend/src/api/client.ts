/**
 * API 客户端
 * 封装 fetch，自动添加 JWT 认证头
 * 桌面端从 localStorage 读取实例地址拼 API 路径，Web 端保持 '/api' 相对路径
 */
import { type Result, success, failure } from '../utils/result'
import { emit } from '../utils/events'
import { saveBlob } from '../utils/download'
import { getAccessToken, getApiBaseUrl, isEmbeddedMode } from './baseUrl'
import { resolveRequestTimeoutMs } from './requestPolicy'
import { reportReachable, reportUnavailable } from '../utils/serviceStatus'

export { getApiBaseUrl, fileDownloadUrl, getAccessToken } from './baseUrl'

/**
 * 当前登录态的鉴权头 —— 全站唯一来源。
 *
 * 分片上传、文件上传与下载等直接 fetch 的模块也从这里取，不再各自拼 Bearer：
 * 分片上传曾把模板字符串写进单引号，Authorization 变成字面量「`Bearer ${token}`」，
 * 所有分片请求返回 401，超过直传阈值的文件无法上传。 */
export function authHeaders(): Record<string, string> {
  const token = getAccessToken()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

/** 401 统一处理：嵌入模式通知宿主（不整页跳转，避免 iframe 跳出宿主）；独立模式清 token 跳登录页 */
function handleUnauthorized(path: string) {
  if (path.endsWith('/auth/login') || path.endsWith('/auth/register')) return
  localStorage.removeItem('access_token')
  if (isEmbeddedMode()) {
    try {
      window.parent?.postMessage({ source: 'copree-embed', type: 'unauthorized' }, '*')
    } catch {
      /* 宿主不可达时静默 */
    }
    return
  }
  window.location.href = '/login'
}

/**
 * 后端 detail 有三种形状：一句话、字段校验错误数组（FastAPI 422 过滤后的
 * `{loc, msg, type}`）、以及少数自定义对象。错误文本最终会被塞进 JSX，
 * 直接把数组/对象交出去会让 React 抛 "Objects are not valid as a React child"、
 * 整页白屏——**这类归一化只允许在这里做**，调用方拿到的永远是字符串。
 */
export function errorText(detail: unknown, fallback = 'Request failed'): string {
  const list = Array.isArray(detail) ? detail : [detail]
  const parts = list.map(oneErrorPart).filter(Boolean)
  return parts.length ? parts.join('；') : fallback
}

function oneErrorPart(item: unknown): string {
  if (item === null || item === undefined) return ''
  if (typeof item === 'string') return item.trim()
  if (typeof item === 'number' || typeof item === 'boolean') return String(item)
  if (typeof item !== 'object') return ''
  const row = item as Record<string, unknown>
  // 422 的字段校验行：loc 末段就是字段名（首段固定是 body/query/path，对人没信息）
  const text = [row.msg, row.message, row.detail, row.error].find((v): v is string => typeof v === 'string' && v.trim() !== '')
  if (text) {
    const field = Array.isArray(row.loc)
      ? row.loc.filter((v) => typeof v === 'string' && v !== 'body').pop()
      : undefined
    return field ? `${field}: ${text}` : text
  }
  try { return JSON.stringify(item) } catch { return '' }
}

class ApiError extends Error {
  status: number
  detail: string
  constructor(message: string, status: number) {
    super(message)
    this.status = status
    this.detail = message
  }
}

/** 统一错误文案提取：ApiError 取 detail，其它 Error 取 message，非 Error 值取 String。 */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.detail || error.message
  if (error instanceof Error) return error.message
  return String(error)
}

/** 请求选项：标准 RequestInit 加统一的超时声明 */
export interface RequestOptions extends RequestInit {
  /** 本次请求超时毫秒数；省略时 GET/HEAD 取默认值、其它方法不设上限；0 关闭超时 */
  timeoutMs?: number
}

async function request<T = any>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const { timeoutMs, signal: callerSignal, ...init } = options
  const body = init.body
  const isFormData = body instanceof FormData

  const headers: Record<string, string> = {
    ...(init.headers as Record<string, string>),
    ...authHeaders(),
  }
  // FormData 让浏览器自动设置 Content-Type（含 boundary），不要手动盖
  if (!isFormData) {
    headers['Content-Type'] = 'application/json'
  }

  // 显式传入的 signal 优先；否则按方法套统一超时，中止即视为请求超时
  const timeout = resolveRequestTimeoutMs(init.method, timeoutMs)
  let signal: AbortSignal | undefined = callerSignal ?? undefined
  let timeoutTimer: ReturnType<typeof setTimeout> | undefined
  if (!signal && timeout > 0) {
    const controller = new AbortController()
    timeoutTimer = setTimeout(() => controller.abort(), timeout)
    signal = controller.signal
  }

  let res: Response
  try {
    res = await fetch(`${getApiBaseUrl()}${path}`, {
      // 接口数据随会话状态变化，不复用浏览器的 HTTP 缓存
      cache: 'no-store',
      ...init,
      signal,
      headers,
    })
  } catch {
    // 调用方中止或超时中止：记为请求超时，不记作服务不可达
    if (signal?.aborted) throw new ApiError('请求超时', 0)
    // fetch 抛错 = 请求没到达边缘代理（断网，或代理本身也挂了）。
    // 上报连接状态；是否显示由 utils/serviceStatus 的延迟与恢复规则决定。
    reportUnavailable('unreachable')
    throw new ApiError('服务连接中断', 0)
  } finally {
    if (timeoutTimer !== undefined) clearTimeout(timeoutTimer)
  }

  // 收到非 503 的 HTTP 响应说明后端可达：清掉连接中断/降级状态，不必等下一次探测
  if (res.status !== 503) reportReachable()

  // 401 且不是登录请求 → token 过期/无效（嵌入模式通知宿主，独立模式跳登录页）
  if (res.status === 401 && !path.endsWith('/auth/login') && !path.endsWith('/auth/register')) {
    handleUnauthorized(path)
    throw new ApiError('Unauthorized', 401)
  }

  // 软维护提示（API 正常但带维护头）
  if (res.headers.get('X-Maintenance') === 'true') {
    localStorage.setItem('_maint_detected', '1')
    emit('maintenance:soft')
  }

  if (res.status === 503) {
    // 先把 body 解出来再分流。以前「解析 + 抛错」同在一个 try 里，
    // 抛出的 ApiError 会被自己的 catch 吞掉，调用方拿不到 503 的语义。
    let body: any = null
    try { body = await res.clone().json() } catch { /* 非 JSON：交给下面的通用错误分支 */ }
    if (body?.code === 'SERVICE_UNAVAILABLE') {
      // 后端不可达（边缘代理兜底）。与管理员维护是两件事，走独立状态条：
      // 复用维护弹窗会让人以为「有人在维护」，实际是服务自己挂了。
      reportUnavailable('unreachable', body.retry_after)
      throw new ApiError(errorText(body.detail, '服务暂时不可用'), 503)
    }
    if (body?.code === 'DEGRADED') {
      // 后端可达但依赖未就绪（典型：数据库还没回来）。与「连接中断」分开，
      // 让用户知道不是网络问题，重试同样按 Retry-After 节奏进行。
      const retryAfterHeader = Number(res.headers.get('Retry-After'))
      reportUnavailable(
        'degraded',
        Number.isFinite(retryAfterHeader) && retryAfterHeader > 0 ? retryAfterHeader : 10,
      )
      throw new ApiError(errorText(body.detail, '服务降级中'), 503)
    }
    if (body?.maintenance) {
      localStorage.setItem('_maint_detected', '1')
      reportReachable()
      emit('maintenance:hard', body)
      throw new ApiError(errorText(body.detail, '服务器维护中'), 503)
    }
  }

  // 硬维护弹窗清除：仅当之前显示过硬维护弹窗、且本次响应确认非维护时才关闭。
  // 注意：/admin/*、/auth/* 等 bypass 路径永远无维护头，不能据此清除软维护提示；
  // 软维护的关闭统一由 Layout 轮询 /maintenance-msg 权威判定。
  if (res.status !== 503 && res.headers.get('X-Maintenance') !== 'true' && localStorage.getItem('_maint_hard_visible')) {
    localStorage.removeItem('_maint_hard_visible')
    localStorage.removeItem('_maint_detected')
    emit('maintenance:cleared')
  }

  // 安全解析 JSON：处理空 body / 非 JSON 响应
  let data: any
  try {
    const text = await res.text()
    data = text ? JSON.parse(text) : {}
  } catch {
    if (!res.ok) {
      throw new ApiError(`Request failed (${res.status})`, res.status)
    }
    // 200 但 body 不是 JSON：最常见的来由是请求被静态兜底接管了（拿回 index.html）。
    // 以前这里**静默**返回 {}，调用方拿到的"数组"变成对象，报错落在离现场很远的地方
    //（`messages.map is not a function`——2026-10-27 桌面版点开对话就崩，根因就是这条静默）。
    // 空 body 仍然返回 {}：那是正常的 204/无内容语义，不走这里。
    throw new ApiError(
      `服务返回了非 JSON 响应（${res.status}，${res.headers.get('content-type') || '无 content-type'}）：`
      + '接口可能被静态页面兜底接管了，检查反向代理或 /api 前缀。',
      res.status,
    )
  }

  if (!res.ok) {
    throw new ApiError(errorText(data.detail, `Request failed (${res.status})`), res.status)
  }

  return data
}

/** 上传进度的观察者：loaded 为已发送字节，total 为请求体总字节（multipart 含表单开销） */
export type UploadProgressListener = (loaded: number, total: number) => void

/** 上传文件（multipart/form-data），返回 {file_id, name, path, size, mime_type}
 *
 *  fields 是同一张表单里的文本字段（如表情包的 name / caption）：
 *  这些字段与文件是**同一次写入**的语义，分成两个请求就会出现"图传了、说明没传"的半截数据。
 *
 *  上传通道使用 XMLHttpRequest：fetch 不提供上传方向的字节进度。进度条按已发送字节推进，
 *  下载、普通请求仍使用 fetch。状态码、401 跳转、413 文案、JSON 解析与错误 detail 的
 *  处理规则与原 fetch 版本一致。 */
async function uploadFile(
  path: string,
  file: File,
  fields?: Record<string, string>,
  onProgress?: UploadProgressListener,
): Promise<any> {
  const formData = new FormData()
  formData.append('file', file)
  for (const [key, value] of Object.entries(fields || {})) formData.append(key, value)

  const { status, text } = await new Promise<{ status: number; text: string }>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${getApiBaseUrl()}${path}`)
    for (const [key, value] of Object.entries(authHeaders())) xhr.setRequestHeader(key, value)
    if (onProgress) {
      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && event.total > 0) onProgress(event.loaded, event.total)
      }
    }
    xhr.onload = () => {
      if (xhr.status !== 503) reportReachable()
      resolve({ status: xhr.status, text: xhr.responseText })
    }
    xhr.onerror = () => {
      reportUnavailable('unreachable')
      reject(new ApiError('服务连接中断', 0))
    }
    xhr.onabort = () => reject(new ApiError('上传已取消', 0))
    xhr.send(formData)
  })

  // 401 且不是登录请求 → token 过期/无效（嵌入模式通知宿主，独立模式跳登录页）
  if (status === 401 && !path.endsWith('/auth/login') && !path.endsWith('/auth/register')) {
    handleUnauthorized(path)
    throw new ApiError('Unauthorized', 401)
  }

  // 友好提示：413 文件过大（代理/后端任意层拦截）
  if (status === 413) {
    throw new ApiError('文件过大，请检查文件大小限制', 413)
  }

  // 安全解析 JSON：处理空 body / 非 JSON 响应
  let data: any
  try {
    data = text ? JSON.parse(text) : {}
  } catch {
    if (status < 200 || status >= 300) {
      throw new ApiError(`上传失败 (${status})`, status)
    }
    return {}
  }

  if (status < 200 || status >= 300) {
    throw new ApiError(errorText(data.detail, `上传失败 (${status})`), status)
  }
  return data
}

/** Result 风格的请求封装（不抛异常，返回 Result<T, ApiError>） */
async function safeRequest<T = any>(
  path: string,
  options: RequestOptions = {},
): Promise<Result<T, ApiError>> {
  try {
    const data = await request<T>(path, options)
    return success(data)
  } catch (e) {
    if (e instanceof ApiError) return failure(e)
    return failure(new ApiError(String(e), 0))
  }
}

const jsonBody = (body?: any) => body instanceof FormData ? body : JSON.stringify(body)

/** 从 Content-Disposition 取文件名（RFC 5987 优先，中文名也能还原） */
function filenameFromDisposition(header: string | null): string {
  if (!header) return ''
  const star = /filename\*=UTF-8''([^;]+)/i.exec(header)
  if (star) { try { return decodeURIComponent(star[1].trim()) } catch { return star[1].trim() } }
  const plain = /filename="?([^";]+)"?/i.exec(header)
  return plain ? plain[1].trim() : ''
}

/** 带鉴权下载文件（**全站"另存为"唯一入口**：会话/群聊/私信导出、备份、世界包、docx 转换…）
 *
 *  复用同一套 base + token（嵌入模式走宿主代理 /copree-base，桌面端走实例地址——
 *  以前各处自己写 `/api/...`，嵌进 DSH 面板就 404）；
 *  文件名以服务端 Content-Disposition 为准（RFC 5987，中文名也正确），拿不到才用兜底名；
 *  init 支持 POST（如 docx：先 POST 拿二进制）。落盘交给 utils/download.saveBlob。 */
async function downloadFile(path: string, fallbackName: string,
                            init: { method?: string; body?: any } = {}): Promise<void> {
  const headers: Record<string, string> = authHeaders()
  if (init.body !== undefined) headers['Content-Type'] = 'application/json'
  let res: Response
  try {
    res = await fetch(`${getApiBaseUrl()}${path}`, {
      method: init.method || 'GET',
      headers,
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
    })
  } catch {
    reportUnavailable('unreachable')
    throw new ApiError('服务连接中断', 0)
  }
  if (res.status !== 503) reportReachable()
  if (res.status === 401) { handleUnauthorized(path); throw new ApiError('Unauthorized', 401) }
  if (!res.ok) {
    let detail: unknown
    try { detail = (await res.json())?.detail } catch { /* 非 JSON 就用状态码 */ }
    throw new ApiError(errorText(detail, `HTTP ${res.status}`), res.status)
  }
  saveBlob(await res.blob(), filenameFromDisposition(res.headers.get('Content-Disposition')) || fallbackName)
}

export const api = {
  get: <T = any>(path: string, init?: RequestOptions) => request<T>(path, init),
  post: <T = any>(path: string, body?: any) =>
    request<T>(path, { method: 'POST', body: jsonBody(body) }),
  put: <T = any>(path: string, body?: any) =>
    request<T>(path, { method: 'PUT', body: jsonBody(body) }),
  patch: <T = any>(path: string, body?: any) =>
    request<T>(path, { method: 'PATCH', body: jsonBody(body) }),
  // headers 用于带确认票据（X-Confirm-Ticket）这类一次性头；仍由 request 统一补 Authorization
  delete: <T = any>(path: string, headers?: Record<string, string>) =>
    request<T>(path, { method: 'DELETE', headers }),
  upload: uploadFile,
  download: downloadFile,
  // Result 风格 API（不抛异常）
  safe: {
    get: <T = any>(path: string, init?: RequestOptions) => safeRequest<T>(path, init),
    post: <T = any>(path: string, body?: any) =>
      safeRequest<T>(path, { method: 'POST', body: jsonBody(body) }),
    put: <T = any>(path: string, body?: any) =>
      safeRequest<T>(path, { method: 'PUT', body: jsonBody(body) }),
    patch: <T = any>(path: string, body?: any) =>
      safeRequest<T>(path, { method: 'PATCH', body: jsonBody(body) }),
    delete: <T = any>(path: string) =>
      safeRequest<T>(path, { method: 'DELETE' }),
  },
}

export { ApiError }
