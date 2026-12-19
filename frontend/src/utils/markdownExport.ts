/**
 * Markdown 下载为 Word 的共享工具。
 *
 * 文件名以服务端 Content-Disposition 为准，这里生成兜底文件名；下载与鉴权统一走
 * `api.download`，失败时把后端可读错误交给调用方展示。
 */
import { api, fileDownloadUrl } from '../api/client'

/** 把 Markdown 文件名或标题转为 Word 文件名：去掉 .md / .markdown / .docx 后加 .docx。 */
export function wordFileName(name: string, fallback = 'document'): string {
  const base = (name || '').replace(/\\/g, '/').split('/').pop()?.trim() || ''
  const stem = base.replace(/\.(md|markdown|docx)$/i, '').trim() || fallback
  return `${stem}.docx`
}

/** 下载失败时展示的文案：优先用后端返回的可读原因，缺失时用调用方兜底文案。 */
export function wordDownloadErrorText(error: unknown, fallback: string): string {
  const message = (error as { message?: unknown } | null)?.message
  return typeof message === 'string' && message.trim() ? message : fallback
}

/** 文件空间 Markdown 的 Word 下载地址（用于 <a> 直链；鉴权 token 由 fileDownloadUrl 带入）。 */
export function markdownWordUrl(fileId: number): string {
  return `${fileDownloadUrl(fileId)}&format=docx`
}

/** 下载文件空间里的 Markdown 为 Word。 */
export async function downloadMarkdownAsWord(fileId: number, name: string): Promise<void> {
  await api.download(`/fs/download/${fileId}?format=docx`, wordFileName(name))
}

/** 下载知识库 Markdown 条目为 Word。 */
export async function downloadKnowledgeAsWord(
  agentId: number, knowledgeId: number, title: string,
): Promise<void> {
  await api.download(
    `/agents/${agentId}/knowledge/${knowledgeId}/download?format=docx`,
    wordFileName(title),
  )
}
