// SPDX-License-Identifier: MIT
/**
 * 事件附件的投递前准备。
 *
 * 图片通过 attachment_render 取回原图，存入宿主附件存储，随后以 image 内容块内联到
 * 事件消息。文档与文本附件通过 attachment_read 取回前若干行预览，完整正文仍由模型按需
 * 调用工具读取。权限、抽取与渲染由平台工具负责；本模块只做运行时侧的预取与结果转交。
 */
import type { CopreeAttachment, CopreeEvent } from '../types.ts'
import { attachmentKindOf } from '../types.ts'
import type { CopreeImageAttachment } from '../prompt/message.ts'
import type { AttachmentHint } from '../prompt/render.ts'
import type { McpImage, McpToolResult } from './mcp.ts'

/** 宿主附件存储中本模块用到的最小接口。 */
export interface ImageAdmissionStore {
  saveImage(input: { data: Uint8Array; mediaType: string; name?: string }): Promise<CopreeImageAttachment>
}

/** 从 DSH 的 ctx 或 agent ctx 取附件服务；服务不存在时返回 undefined。 */
export function attachmentStoreOf(target: unknown): ImageAdmissionStore | undefined {
  if (typeof target !== 'object' || target === null) return undefined
  const ctx = target as { get?: (name: string) => unknown; attachments?: unknown }
  let candidate: unknown
  if (typeof ctx.get === 'function') {
    try {
      candidate = ctx.get('attachments')
    } catch {
      candidate = undefined
    }
  }
  if (candidate === undefined) candidate = ctx.attachments
  if (typeof candidate !== 'object' || candidate === null) return undefined
  return typeof (candidate as { saveImage?: unknown }).saveImage === 'function'
    ? candidate as ImageAdmissionStore
    : undefined
}

export interface McpToolCaller {
  callTool(name: string, args: unknown, signal?: AbortSignal): Promise<McpToolResult>
}

export interface PrepareAttachmentOptions {
  caller: McpToolCaller
  /** 宿主附件服务；缺省时图片不内联，事件提示里注明原因。 */
  store?: ImageAdmissionStore
  log?: (message: string) => void
  /** 文档或文本预览的最大行数，默认 30。 */
  previewLines?: number
  /** 正文预览的最大字符数，默认 1200。 */
  previewMaxChars?: number
  /** 单次预取超时，默认 20 秒。 */
  timeoutMs?: number
  signal?: AbortSignal
}

export interface PreparedAttachments {
  /** 按附件顺序排列的已内联图片引用。 */
  images: CopreeImageAttachment[]
  /** 按 file_id 索引的预览、内联标记与失败说明。 */
  hints: Record<number, AttachmentHint>
}

export const ATTACHMENT_PREVIEW_LINES = 30
export const ATTACHMENT_PREVIEW_MAX_CHARS = 1200
export const ATTACHMENT_PREFETCH_TIMEOUT_MS = 20_000

const SUPPORTED_IMAGE_MEDIA_TYPES = new Set(['image/png', 'image/jpeg', 'image/webp', 'image/gif'])

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

function brief(value: string, limit = 300): string {
  const flat = value.replace(/\s+/g, ' ').trim()
  return flat.length <= limit ? flat : flat.slice(0, limit) + '…'
}

/** 把 MCP 声明的图片 MIME 规整为宿主附件服务接受的四类；不支持的返回 undefined。 */
function supportedImageMediaType(value: string): string | undefined {
  const normalized = value.split(';', 1)[0].trim().toLowerCase()
  const mediaType = normalized === 'image/jpg' ? 'image/jpeg' : normalized
  return SUPPORTED_IMAGE_MEDIA_TYPES.has(mediaType) ? mediaType : undefined
}

function decodeBase64(data: string): Uint8Array | undefined {
  try {
    const bytes = Buffer.from(data, 'base64')
    return bytes.length > 0 ? new Uint8Array(bytes) : undefined
  } catch {
    return undefined
  }
}

export interface AdmitImagesResult {
  refs: CopreeImageAttachment[]
  /** 未能保存的图片说明，可直接展示给模型。 */
  notes: string[]
}

/** 把 MCP 图片块逐张存入宿主附件存储；一张失败不影响其余图片。 */
export async function admitMcpImages(
  images: readonly McpImage[],
  store: ImageAdmissionStore,
  options: { name?: string; log?: (message: string) => void } = {},
): Promise<AdmitImagesResult> {
  const refs: CopreeImageAttachment[] = []
  const notes: string[] = []
  for (let index = 0; index < images.length; index += 1) {
    const image = images[index]!
    const mediaType = supportedImageMediaType(image.mediaType)
    if (mediaType === undefined) {
      const note = '第 ' + String(index + 1) + ' 张图片格式不支持（' + image.mediaType + '）'
      notes.push(note)
      options.log?.('附件图片未能保存：' + note)
      continue
    }
    const data = decodeBase64(image.data)
    if (data === undefined) {
      const note = '第 ' + String(index + 1) + ' 张图片数据为空或不是有效 base64'
      notes.push(note)
      options.log?.('附件图片未能保存：' + note)
      continue
    }
    try {
      const ref = await store.saveImage({
        data,
        mediaType,
        ...(options.name === undefined || options.name === '' ? {} : { name: options.name }),
      })
      refs.push(ref)
    } catch (error) {
      const note = '第 ' + String(index + 1) + ' 张图片保存失败：' + brief(errorText(error), 200)
      notes.push(note)
      options.log?.('附件图片未能保存：' + note)
    }
  }
  return { refs, notes }
}

function timeoutSignal(options: PrepareAttachmentOptions): AbortSignal {
  const timeout = AbortSignal.timeout(Math.max(1, options.timeoutMs ?? ATTACHMENT_PREFETCH_TIMEOUT_MS))
  return options.signal === undefined ? timeout : AbortSignal.any([options.signal, timeout])
}

type PreparedOne = { index: number; fileId?: number; hint?: AttachmentHint; image?: CopreeImageAttachment }

async function prepareImage(
  item: CopreeAttachment, fileId: number, index: number, options: PrepareAttachmentOptions,
): Promise<PreparedOne> {
  const name = typeof item.name === 'string' && item.name.length > 0 ? item.name : undefined
  const toolName = 'copree_attachment_render(file_id=' + String(fileId) + ')'
  if (options.store === undefined) {
    return {
      index,
      fileId,
      hint: { note: '图片未内联：当前宿主没有附件存储，可用 ' + toolName + ' 查看原图。' },
    }
  }
  let result: McpToolResult
  try {
    result = await options.caller.callTool('attachment_render', { file_id: fileId }, timeoutSignal(options))
  } catch (error) {
    const reason = brief(errorText(error))
    options.log?.('附件 ' + String(fileId) + ' 图片预取失败：' + reason)
    return { index, fileId, hint: { note: '图片未内联：' + reason + '；可用 ' + toolName + ' 查看原图。' } }
  }
  if (result.isError) {
    const reason = brief(result.text)
    options.log?.('附件 ' + String(fileId) + ' 图片预取失败：' + reason)
    return { index, fileId, hint: { note: '图片未内联：' + reason + '；可用 ' + toolName + ' 查看原图。' } }
  }
  if (result.images.length === 0) {
    options.log?.('附件 ' + String(fileId) + ' 图片预取未返回图片内容')
    return { index, fileId, hint: { note: '图片未内联：平台未返回图片内容；可用 ' + toolName + ' 查看原图。' } }
  }
  const admitted = await admitMcpImages(result.images.slice(0, 1), options.store, {
    ...(name === undefined ? {} : { name }),
    ...(options.log === undefined ? {} : { log: options.log }),
  })
  const ref = admitted.refs[0]
  if (ref === undefined) {
    const reason = admitted.notes[0] ?? '图片保存失败'
    return { index, fileId, hint: { note: '图片未内联：' + reason + '；可用 ' + toolName + ' 查看原图。' } }
  }
  return { index, fileId, hint: { inline: true }, image: ref }
}

async function prepareText(
  item: CopreeAttachment, fileId: number, index: number, options: PrepareAttachmentOptions,
): Promise<PreparedOne> {
  const lines = Math.max(1, options.previewLines ?? ATTACHMENT_PREVIEW_LINES)
  const maxChars = Math.max(1, options.previewMaxChars ?? ATTACHMENT_PREVIEW_MAX_CHARS)
  let result: McpToolResult
  try {
    result = await options.caller.callTool(
      'attachment_read',
      { file_id: fileId, start_line: 1, end_line: lines },
      timeoutSignal(options),
    )
  } catch (error) {
    const reason = brief(errorText(error))
    options.log?.('附件 ' + String(fileId) + ' 正文预取失败：' + reason)
    return { index, fileId, hint: { note: '正文预取失败：' + reason } }
  }
  if (result.isError) {
    const reason = brief(result.text)
    options.log?.('附件 ' + String(fileId) + ' 正文预取失败：' + reason)
    return { index, fileId, hint: { note: '正文预取失败：' + reason } }
  }
  const structured = typeof result.structured === 'object' && result.structured !== null
    ? result.structured as Record<string, unknown>
    : undefined
  const content = structured !== undefined && typeof structured.content === 'string'
    ? structured.content
    : undefined
  if (content === undefined) {
    options.log?.('附件 ' + String(fileId) + ' 正文预取未返回结构化正文')
    return { index, fileId, hint: { note: '正文预取失败：平台返回缺少正文内容' } }
  }
  if (content.trim() === '') {
    return { index, fileId, hint: { note: '正文为空。' } }
  }
  const clipped = content.length > maxChars
  const preview = clipped ? content.slice(0, maxChars) + '…' : content
  const totalLines = typeof structured?.total_lines === 'number' ? structured.total_lines : undefined
  const endLine = typeof structured?.end_line === 'number' ? structured.end_line : undefined
  const lineTruncated = endLine !== undefined && totalLines !== undefined && endLine < totalLines
  const truncated = structured?.truncated === true || clipped || lineTruncated
  const previewNote = clipped
    ? '预览已截断（最多 ' + String(maxChars) + ' 字）；完整正文用 copree_attachment_read(file_id='
      + String(fileId) + ') 读取。'
    : truncated
      ? '已显示前 ' + String(endLine ?? lines) + ' 行预览；完整正文用 copree_attachment_read(file_id='
        + String(fileId) + ') 读取。'
      : undefined
  return {
    index,
    fileId,
    hint: {
      preview,
      ...(previewNote === undefined ? {} : { previewNote }),
    },
  }
}

async function prepareOne(
  item: CopreeAttachment, index: number, options: PrepareAttachmentOptions,
): Promise<PreparedOne> {
  const fileId = typeof item.file_id === 'number' && Number.isFinite(item.file_id) ? item.file_id : undefined
  if (fileId === undefined) return { index }
  const kind = attachmentKindOf(item)
  if (kind === 'image') return prepareImage(item, fileId, index, options)
  if (kind === 'document' || kind === 'text') return prepareText(item, fileId, index, options)
  return { index, fileId }
}

/** 预取一条事件上的图片与文档预览；单条失败只记录说明，不阻断事件投递。 */
export async function prepareEventAttachments(
  event: CopreeEvent,
  options: PrepareAttachmentOptions,
): Promise<PreparedAttachments> {
  const raw = Array.isArray(event.attachments) ? event.attachments : []
  const items = raw.filter((item): item is CopreeAttachment =>
    typeof item === 'object' && item !== null)
  const prepared = await Promise.all(items.map((item, index) => prepareOne(item, index, options)))
  prepared.sort((a, b) => a.index - b.index)
  const hints: Record<number, AttachmentHint> = {}
  const images: CopreeImageAttachment[] = []
  for (const entry of prepared) {
    if (entry.fileId !== undefined && entry.hint !== undefined) hints[entry.fileId] = entry.hint
    if (entry.image !== undefined) images.push(entry.image)
  }
  return { images, hints }
}
