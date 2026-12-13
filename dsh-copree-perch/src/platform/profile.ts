// SPDX-License-Identifier: MIT
/**
 * 「我在跑谁」：从平台取这个外驻对应的 AI 资料。
 *
 * 运行时手里只有 `agent_id` 与 `endpoint_id` 两个数字。光靠它们，面板只能显示
 * `copree-perch-dafeiyu` 这种自己配的 key——用户看不出在跟哪个 AI 打交道，也看不出
 * 它在哪些群。平台本来就知道这些，问一嘴比让用户手填更靠谱。
 *
 * 与工具面同一把令牌；平台只回展示字段（名字、简介、状态、头像、所在群），人设与
 * 模型配置一概不出门（见后端 `services/agent_endpoint/profile.py`）。
 *
 * 响应按四组给：identity / avatar / groups / endpoint。分组是给「只要一屏」的调用方
 * 留的余地（`?fields=avatar`），这里一次取全。
 */

const REQUEST_TIMEOUT_MS = 5_000

const UPLOAD_TIMEOUT_MS = 60_000

/** 直传上限与平台一致（8MB）：更大的图走分片；头像平台另算（默认 10MB）。 */
const DIRECT_MAX_BYTES = 8 * 1024 * 1024

/** 平台错误体有两种形状：FastAPI 的 { detail } 与运行时的 { reason }。 */
async function readJson(response: globalThis.Response): Promise<Record<string, unknown>> {
  try {
    const body = await response.json() as unknown
    return body !== null && typeof body === 'object' ? body as Record<string, unknown> : {}
  } catch {
    return {}
  }
}

function detailOf(body: Record<string, unknown>): string | undefined {
  const detail = body.detail ?? body.reason
  return typeof detail === 'string' && detail !== '' ? detail : undefined
}

/**
 * 平台头像路径 → 外驻能直接取图的绝对地址。
 *
 * 平台回的是站内相对路径（`/api/fs/download-avatar/xxx.png`）：`/api` 是前端 nginx 的
 * 前缀，外驻连的是后端根，同一份文件在 `/fs/download-avatar/xxx.png`。以前把「拼地址」
 * 这一步留给消费方，浏览器侧拼错过一次（落到了 DSH 自己的 /api 上），整排头像全军覆没。
 * 现在在这一层落成绝对地址：拿到它的任何地方都能直接当 <img src>。
 */
function absoluteUrl(baseUrl: string, path: string): string {
  if (/^https?:\/\//.test(path)) return path
  const normalized = path.replace(/^\/api\//, '/')
  const base = baseUrl.replace(/\/+$/, '')
  return base + (normalized.startsWith('/') ? normalized : '/' + normalized)
}

export interface AvatarUploadResult {
  /** 平台回的新头像路径（站内相对路径） */
  avatarUrl: string
}


export interface AgentProfile {
  /** 整份资料的版本号（平台算的指纹）。事件批次用同名字段带同一个值。 */
  profile_etag?: string
  identity: {
    id: number
    user_id?: number | null
    name: string
    bio?: string | null
    status_text?: string | null
    status_color?: string | null
    state: string
    ai_type?: string | null
  }
  avatar: {
    /** 平台内相对路径（如 /api/fs/download-avatar/xxx.png），拼 baseUrl 才能加载 */
    url: string | null
    thumb_url: string | null
    /** URL 变了它就变：换头像后不必靠时间猜缓存有没有过期 */
    etag: string
  }
  /** 现役人设（只有显式 `fields=persona` 才返回）：驻外靠它知道自己是谁。 */
  persona?: {
    system_prompt: string
    /** 人设变了它就变：免得每轮都重写一遍上下文里的同一段。 */
    etag: string
  }
  endpoint: {
    id: number
    name: string
    tool_scope: string
    scope_group_id?: number | null
  }
  groups: { id: number; name: string }[]
}

export interface ProfileClientOptions {
  baseUrl: string
  token: string
}

export class ProfileClient {
  constructor(private readonly options: ProfileClientOptions) {}

  /** 取一次资料。网络/HTTP 失败抛错，由调用方决定要不要再试。 */
  async fetch(): Promise<AgentProfile> {
    // `fields=all` 不含 persona（它不进默认分组），所以这里显式点名：
    // 宿主必须知道「自己是谁」，否则模型只能从名字猜。
    const fields = 'identity,avatar,groups,endpoint,persona'
    const response = await fetch(`${this.options.baseUrl}/agent-endpoint/profile?fields=${fields}`, {
      headers: {
        accept: 'application/json',
        Authorization: `Bearer ${this.options.token}`,
      },
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    })
    if (!response.ok) {
      throw new Error(`取 AI 资料失败：HTTP ${response.status}`)
    }
    const profile = await response.json() as AgentProfile
    return {
      ...profile,
      avatar: {
        ...profile.avatar,
        url: profile.avatar.url === null ? null : absoluteUrl(this.options.baseUrl, profile.avatar.url),
        thumb_url: profile.avatar.thumb_url === null
          ? null
          : absoluteUrl(this.options.baseUrl, profile.avatar.thumb_url),
      },
    }
  }
  /** 取头像字节（代理端点用：落盘缓存失败时直接回源）。 */
  async fetchAvatarBytes(url: string): Promise<{ bytes: Uint8Array; type: string }> {
    const response = await fetch(absoluteUrl(this.options.baseUrl, url), {
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    })
    if (!response.ok) throw new Error(`取头像失败：HTTP ${response.status}`)
    return {
      bytes: new Uint8Array(await response.arrayBuffer()),
      type: response.headers.get('content-type') ?? 'image/jpeg',
    }
  }

  /**
   * 换头像：走平台给外驻开的分片上传通道，传完再认领成头像。
   *
   * 为什么不直接 PUT 字节：平台那条 `PUT /agent-endpoint/profile/avatar` 只认 upload_id ——
   * 头像与其它文件共用同一条落盘/校验/重编码实现（utils/avatar_upload），上传通道只负责把
   * 字节安全送到，认领那一步才判断「这是不是一张能用的头像」。
   *
   * 小图（≤8MB）走 direct 一次到齐；更大的走 init → 逐片 → complete。
   */
  async uploadAvatar(data: Uint8Array, contentType: string): Promise<AvatarUploadResult> {
    const auth = { Authorization: 'Bearer ' + this.options.token }
    const base = this.options.baseUrl
    const uploadId = data.byteLength <= DIRECT_MAX_BYTES
      ? await this.directUpload(data, contentType, auth)
      : await this.chunkedUpload(data, auth)

    const claim = await fetch(base + '/agent-endpoint/profile/avatar', {
      method: 'PUT',
      headers: { ...auth, 'content-type': 'application/json', accept: 'application/json' },
      body: JSON.stringify({ upload_id: uploadId }),
      signal: AbortSignal.timeout(UPLOAD_TIMEOUT_MS),
    })
    const body = await readJson(claim)
    if (!claim.ok) {
      throw new Error(detailOf(body) ?? ('认领头像失败：HTTP ' + claim.status))
    }
    const avatarUrl = typeof body.avatar_url === 'string' ? body.avatar_url : ''
    if (avatarUrl === '') throw new Error('平台没有回头像地址')
    return { avatarUrl }
  }

  private async directUpload(
    data: Uint8Array, contentType: string, auth: Record<string, string>,
  ): Promise<string> {
    const query = new URLSearchParams({ filename: 'avatar', purpose: 'avatar' })
    const response = await fetch(
      this.options.baseUrl + '/agent-endpoint/uploads/direct?' + query.toString(),
      {
        method: 'POST',
        headers: { ...auth, 'content-type': contentType, accept: 'application/json' },
        body: data,
        signal: AbortSignal.timeout(UPLOAD_TIMEOUT_MS),
      },
    )
    const body = await readJson(response)
    if (!response.ok) throw new Error(detailOf(body) ?? ('上传头像失败：HTTP ' + response.status))
    return String(body.upload_id ?? '')
  }

  private async chunkedUpload(data: Uint8Array, auth: Record<string, string>): Promise<string> {
    const base = this.options.baseUrl
    const created = await fetch(base + '/agent-endpoint/uploads', {
      method: 'POST',
      headers: { ...auth, 'content-type': 'application/json', accept: 'application/json' },
      body: JSON.stringify({ filename: 'avatar', size: data.byteLength, purpose: 'avatar' }),
      signal: AbortSignal.timeout(UPLOAD_TIMEOUT_MS),
    })
    const createBody = await readJson(created)
    if (!created.ok) throw new Error(detailOf(createBody) ?? ('开上传会话失败：HTTP ' + created.status))
    const uploadId = String(createBody.upload_id ?? '')
    if (uploadId === '') throw new Error('平台没有回 upload_id')
    const size = Number(createBody.chunk_size ?? data.byteLength) || data.byteLength

    for (let index = 0; index * size < data.byteLength; index++) {
      const start = index * size
      const slice = data.subarray(start, Math.min(start + size, data.byteLength))
      const response = await fetch(
        base + '/agent-endpoint/uploads/' + uploadId + '/chunks/' + String(index),
        {
          method: 'PUT',
          headers: { ...auth, 'content-type': 'application/octet-stream', accept: 'application/json' },
          body: slice,
          signal: AbortSignal.timeout(UPLOAD_TIMEOUT_MS),
        },
      )
      if (!response.ok) {
        const body = await readJson(response)
        throw new Error(detailOf(body) ?? ('上传第 ' + index + ' 片失败：HTTP ' + response.status))
      }
    }

    const completed = await fetch(
      base + '/agent-endpoint/uploads/' + uploadId + '/complete',
      {
        method: 'POST',
        headers: { ...auth, accept: 'application/json' },
        signal: AbortSignal.timeout(UPLOAD_TIMEOUT_MS),
      },
    )
    const completeBody = await readJson(completed)
    if (!completed.ok) throw new Error(detailOf(completeBody) ?? ('合并上传失败：HTTP ' + completed.status))
    return uploadId
  }
}
