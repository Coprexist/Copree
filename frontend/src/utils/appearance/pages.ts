/**
 * 页面级主题作用域：页面标识、可覆盖字段与路径解析。
 *
 * Layout 把 pageIdFromPath 的结果写入 [data-page]，并把主题 pages 字段中该页的值写入
 * 同一节点；theme.css 用 [data-page="..."] 选择器命中该节点。页面标识与后端
 * PAGE_KEYS 一致，由 scripts/check-appearance.mjs 校验。
 */
export const PAGE_IDS = [
  'chat', 'contacts', 'agents', 'me', 'settings',
  'worlds', 'world-design', 'market', 'study', 'manual',
  'admin', 'setup', 'world-view',
] as const

export type PageId = (typeof PAGE_IDS)[number]

/** 页面可覆盖的结构色：只接受 #RRGGBB，值以 RGB 三元组写入 --tw-*。 */
export const PAGE_TOKEN_KEYS = [
  'canvas', 'surface', 'elevated', 'border',
  'text_primary', 'text_secondary', 'text_muted',
] as const

/** 页面可覆盖的表面色使用 $颜色键、#RRGGBB 或 transparent；表格表面不参与页面级覆盖。 */
export const PAGE_SURFACE_KEYS = [
  'sidebar', 'chatlist', 'contacts',
  'list_hover', 'list_active', 'list_active_border', 'list_active_ink',
] as const

/**
 * 把路径解析为页面标识；不命中任何受保护页面时返回 null。
 *
 * 通讯录与私信路径归入对应页面；管理员页与控制台内的 DSH 对话归入 admin。
 * 新增页面时与 pageRegistry 一并登记，并同步后端 PAGE_KEYS。
 */
export function pageIdFromPath(pathname: string): PageId | null {
  if (/^\/chat(\/|$)/.test(pathname) || /^\/dm(\/|$)/.test(pathname)) return 'chat'
  if (/^\/list(\/|$)/.test(pathname) || /^\/friends(\/|$)/.test(pathname)) return 'contacts'
  if (/^\/agents(\/|$)/.test(pathname)) return 'agents'
  if (/^\/me(\/|$)/.test(pathname)) return 'me'
  if (/^\/settings(\/|$)/.test(pathname)) return 'settings'
  if (/^\/world-view(\/|$)/.test(pathname)) return 'world-view'
  if (/^\/worlds\/[^/]+\/design(\/|$)/.test(pathname)) return 'world-design'
  if (/^\/worlds(\/|$)/.test(pathname)) return 'worlds'
  if (/^\/market(\/|$)/.test(pathname)) return 'market'
  if (/^\/study(\/|$)/.test(pathname)) return 'study'
  if (/^\/manual(\/|$)/.test(pathname)) return 'manual'
  if (/^\/admin(\/|$)/.test(pathname) || /^\/dsh(\/|$)/.test(pathname)) return 'admin'
  if (/^\/setup(\/|$)/.test(pathname) || /^\/instance-setup(\/|$)/.test(pathname) || /^\/local-models(\/|$)/.test(pathname)) return 'setup'
  return null
}
