/**
 * 聊天会话列表「该长什么样」的唯一判定。
 *
 * 三个判断分开，各管各的：
 *
 *   0. **这一页是列表页还是对话页**——/chat 没有选中会话 = 列表页：放不下两栏时
 *      整页铺满（full）。它先于下面两条，因为列表页压根没有「收起」这回事。
 *   1. **有没有第二栏**——看宽度，门槛 768（平板竖屏放得下一条 52px 头像列）。
 *      更窄就是抽屉：开/关，没有「收起成头像列」这回事。
 *   2. **有第二栏时怎么展开**——看用户偏好。推挤、浮层，或者「跟随自动宽度」
 *      （跟随的意思就是按宽度：>=1024 推挤，更窄放不下、自动浮层）。
 *
 * 以前第二层被写死过 `breakpoint === 'medium' → overlay`，结果平板一展开就变全屏、
 * 再也回不到两栏。现在「按宽度」只存在于 expand=auto 这一条分支里，写在一处。
 */

/** 用户偏好：列表显不显示 */
export type SidebarVisibility = 'auto' | 'always' | 'never'

/** 用户偏好：有第二栏时怎么展开 */
export type SidebarExpand =
  /** 跟随自动宽度：>=1024 推挤，更窄用浮层 */
  | 'auto'
  /** 浮层覆盖，不占布局 */
  | 'overlay'
  /** 总是推挤（窄屏会很挤，用户自选的） */
  | 'push'

/** 形态，互斥且穷尽 */
export type SidebarMode =
  /** 不显示（抽屉关着），靠返回按钮唤出 */
  | 'hidden'
  /** 常驻但收成 52px 头像列 */
  | 'rail'
  /** 浮层覆盖，不占布局 */
  | 'overlay'
  /** 推挤两栏，占布局、可拖宽 */
  | 'push'
  /**
   * 列表页整页铺满（只是列表，没有对话区）。
   * 它是**页面形态**而不是"展开方式"：/chat 没有选中会话时，列表就是这一页的主体，
   * 收起、浮层、偏好统统不该生效——否则会得到「铺满的容器里一条居中的头像列」。
   */
  | 'full'

export interface SidebarInputs {
  /** 有没有第二栏：宽度 >= 768。窄于此只有抽屉 */
  resident: boolean
  /** 够不够并排两栏：宽度 >= 1024。只在 expand=auto 时用来选形态 */
  roomy: boolean
  visibility: SidebarVisibility
  expand: SidebarExpand
  /** 用户此刻是否把列表展开着（有第二栏时 = 没收起；抽屉 = 打开） */
  open: boolean
  /** 这一页是不是「列表页」：/chat 且没有选中会话 */
  listPage?: boolean
}

export function resolveSidebarMode({ resident, roomy, visibility, expand, open, listPage = false }: SidebarInputs): SidebarMode {
  // 列表页 = 整页只有列表。放不下两栏时可用的宽度全部给它，收不收起、浮不浮层都不适用。
  // 桌面（>=1024）的列表页仍是「列表 320 + 右侧空态」两栏，走过去的老路，一动没动。
  if (listPage && !roomy) return 'full'

  if (visibility === 'never') return 'hidden'

  if (!resident) {
    // 窄屏没有第二栏：只有抽屉开着和关着
    return open || visibility === 'always' ? 'overlay' : 'hidden'
  }

  // 有第二栏：收起就是头像列；展开按偏好——「按宽度」只出现在 auto 这一支
  if (!open) return 'rail'
  if (expand === 'overlay') return 'overlay'
  if (expand === 'push') return 'push'
  return roomy ? 'push' : 'overlay'
}

