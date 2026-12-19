// SPDX-License-Identifier: MIT
/**
 * 头像代理：把平台头像字节转成同源地址，供面板在 DSH 页面内显示与更换。
 *
 * 浏览器不持有令牌；GET 优先读本地缓存，未命中时由宿主携带令牌回源；
 * POST 经分片上传通道转发到平台，成功后交给运行时刷新资料。
 */
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import type { ServerResponse } from 'node:http'
import { ProfileClient } from './platform/profile.ts'
import { readRawBody, writeJson } from './http.ts'

const AVATAR_MAX_BYTES = 10 * 1024 * 1024

/** 按扩展名给缓存文件定 content-type；只信任落盘后的文件名。 */
function typeOfFilename(filename: string): string {
  const ext = filename.slice(filename.lastIndexOf('.') + 1).toLowerCase()
  if (ext === 'png') return 'image/png'
  if (ext === 'webp') return 'image/webp'
  if (ext === 'gif') return 'image/gif'
  return 'image/jpeg'
}

export interface AvatarProxyOptions {
  baseUrl: string
  token: string
  dataDir: string
  log: { warn: (message: string) => void }
}

export class AvatarProxy {
  private readonly client: ProfileClient
  private readonly cacheDir: string
  private readonly log: { warn: (message: string) => void }

  constructor(options: AvatarProxyOptions) {
    this.client = new ProfileClient({ baseUrl: options.baseUrl, token: options.token })
    this.cacheDir = join(options.dataDir, 'avatars')
    this.log = options.log
  }

  /** 同一个端点同时处理 GET（代理取图）与 POST（上传头像并认领）。 */
  async handle(req: unknown, res: ServerResponse, refreshProfile: () => Promise<unknown>): Promise<void> {
    const request = req as {
      headers?: Record<string, string | string[] | undefined>
      method?: string
      url?: string
    }
    if (request.method === 'GET') {
      await this.handleGet(request, res)
      return
    }
    await this.handlePost(request, res, refreshProfile)
  }

  private async handleGet(
    request: { url?: string },
    res: ServerResponse,
  ): Promise<void> {
    let filename = ''
    try {
      filename = new URL(request.url ?? '', 'http://localhost').searchParams.get('file') ?? ''
    } catch {
      filename = ''
    }
    if (!/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(filename)) {
      writeJson(res, 400, { ok: false, reason: '文件名不合法' })
      return
    }
    const cachePath = join(this.cacheDir, filename)
    try {
      const cached = await readFile(cachePath)
      res.writeHead(200, {
        'content-type': typeOfFilename(filename),
        'cache-control': 'public, max-age=604800, immutable',
      })
      res.end(cached)
      return
    } catch { /* 缓存未命中时回源平台 */ }
    try {
      const fetched = await this.client.fetchAvatarBytes(`/api/fs/download-avatar/${filename}`)
      const bytes = Buffer.from(fetched.bytes)
      await mkdir(this.cacheDir, { recursive: true })
      await writeFile(cachePath, bytes)
      res.writeHead(200, {
        'content-type': fetched.type,
        'cache-control': 'public, max-age=604800, immutable',
      })
      res.end(bytes)
    } catch (error) {
      writeJson(res, 502, {
        ok: false,
        reason: error instanceof Error ? error.message : String(error),
      })
    }
  }

  private async handlePost(
    request: { headers?: Record<string, string | string[] | undefined> },
    res: ServerResponse,
    refreshProfile: () => Promise<unknown>,
  ): Promise<void> {
    const rawType = request.headers?.['content-type']
    const contentType = String(rawType ?? '').split(';')[0]?.trim() ?? ''
    if (!contentType.startsWith('image/')) {
      writeJson(res, 415, { ok: false, reason: '只接受图片（PNG / JPEG / WebP / GIF）' })
      return
    }
    let bytes: Buffer
    try {
      bytes = await readRawBody(request, AVATAR_MAX_BYTES)
    } catch {
      writeJson(res, 413, { ok: false, reason: '图片太大（上限 10MB）' })
      return
    }
    if (bytes.byteLength === 0) {
      writeJson(res, 400, { ok: false, reason: '空文件' })
      return
    }
    try {
      await this.client.uploadAvatar(bytes, contentType)
      await refreshProfile().catch((error: unknown) => {
        this.log.warn('换头像后刷新资料失败：' + String(error))
      })
      writeJson(res, 200, { ok: true })
    } catch (error) {
      writeJson(res, 400, {
        ok: false,
        reason: error instanceof Error ? error.message : String(error),
      })
    }
  }
}
