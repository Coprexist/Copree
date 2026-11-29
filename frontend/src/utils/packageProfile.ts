/**
 * 导出包的包型描述 —— 前端**不硬编码任何平台结构**，只按后端下发的 profile 办事。
 *
 * 唯一来源是后端 services/chat_import/packages.py。每种导出包的结构都不一样
 *（DeepSeek 是「索引 + 每篇一个文件」，ChatGPT / Claude 是「一个大文件装全部会话」），
 * 而且会随平台改版变化。把这份知识放在前端，就等于每接一家、每次改版都改一次组件并
 * 发一次版；放在后端，则由 GET /chat-import/packages 自动带给所有前端。
 *
 * 这个文件只有类型和纯函数，不碰网络——拉取在 packageProfileApi.ts，
 * 分开是为了让「按判据认包」这件事能离线验证。
 */

/** per_session = 索引 + 每篇一个文件；single_file = 一个大文件装全部会话 */
export type PackageLayout = 'per_session' | 'single_file'

/** 列表可显示的列；profile 里没有给的列前端自动不显示 */
export type PackageColumn = 'title' | 'count' | 'time' | 'pinned'

export interface PackageProfile {
  id: string
  platform: string
  label: string
  /** 对应的后端解析器 name；前端不用它，留作排障 */
  parser: string
  layout: PackageLayout
  detect: { files: string[]; prefixes: string[] }
  /** per_session 才有：索引文件路径与字段映射（统一叫法 → 包里的实际字段名） */
  index: { path: string; fields: Record<string, string> } | null
  /** per_session 才有：正文路径模板，用 {id} 占位 */
  sessionPath: string | null
  columns: PackageColumn[]
}

/**
 * 条目名清单 → 命中的包型。
 *
 * 判据与后端 packages.match_profile() 是同一套：profile 要求的文件必须都在，
 * 目录前缀至少出现一次（zip 里目录通常没有独立条目）。都不命中返回 null，
 * 界面据此说「这个包不认识」。
 */
export function matchPackageProfile(
  entryNames: string[],
  profiles: PackageProfile[],
): PackageProfile | null {
  if (!entryNames.length) return null
  for (const profile of profiles) {
    const filesOk = (profile.detect?.files || []).every((name) => entryNames.includes(name))
    if (!filesOk) continue
    const prefixes = profile.detect?.prefixes || []
    const prefixesOk = prefixes.every((prefix) =>
      entryNames.some((name) => name.startsWith(prefix)),
    )
    if (prefixesOk) return profile
  }
  return null
}

/** 把会话 id 填进 profile 的路径模板；模板缺失返回 null（界面据此说包型描述不完整）。 */
export function sessionPathFor(profile: PackageProfile, sessionId: string): string | null {
  if (!profile.sessionPath) return null
  return profile.sessionPath.replace('{id}', sessionId)
}
