/**
 * 布局级跳转判定：谁该被送去哪个页面。
 *
 * 写成纯函数放在这里，而不是散在 ProtectedLayout 的分支里：这类规则最容易在加页面时悄悄错，
 * 错了的表现是用户被弹回向导、且看不出为什么。组件只负责取值与渲染 <Navigate>，
 * 判定由 scripts/check-route-guard.mjs 的断言表钉住。
 */

/** 安装向导内部：用户还没完成初始化，也允许停在这几个页面 */
export const WIZARD_PATHS = ['/setup', '/agents/create'] as const

/**
 * 路径按「段」比较，尾斜杠不算差别。
 * 不用 startsWith：'/agents/create-other' 会被 '/agents/create' 前缀误命中。
 */
export function isWithinPath(pathname: string, base: string): boolean {
  const strip = (p: string) => p.replace(/\/+$/, '') || '/'
  const path = strip(pathname)
  const root = strip(base)
  return path === root || path.startsWith(root + '/')
}

export interface LayoutRedirectInput {
  /** 当前路径（location.pathname） */
  pathname: string
  /** 当前用户；null 表示未登录或仍在加载——加载态由调用方先挡住 */
  user: { setup_completed?: boolean } | null
  /** 是否运行在桌面外壳里 */
  isTauri: boolean
  /** 桌面端已配置的实例地址；null 表示没配过 */
  instanceUrl: string | null
}

/** 返回该跳去的路径；null 表示就地渲染 Layout */
export function resolveLayoutRedirect(input: LayoutRedirectInput): string | null {
  const { pathname, user, isTauri, instanceUrl } = input
  if (!user) return '/login'
  // 未完成初始化的新用户只能待在向导内部。创建 AI 那一步要能进：
  // 它跳的是平台的整页创建流程，被弹回向导首页的话「创建 AI」就点不动
  if (!user.setup_completed && !WIZARD_PATHS.some((p) => isWithinPath(pathname, p))) return '/setup'
  // 桌面端首次启动：没配实例地址先去配置页
  if (isTauri && !instanceUrl && !isWithinPath(pathname, '/instance-setup')) return '/instance-setup'
  return null
}

/**
 * 读桌面端存下来的实例地址。
 *
 * 隐私模式或被策略禁用存储时，getItem 会直接抛 SecurityError。读不到就当他没配过、
 * 走一次配置页，而不是让 Layout 在渲染期抛异常（那会落到根路由的 errorElement 上）。
 */
export function readInstanceUrl(storage?: Pick<Storage, 'getItem'> | null): string | null {
  try {
    const box = storage === undefined ? window.localStorage : storage
    return box ? box.getItem('instance_url') : null
  } catch {
    return null
  }
}
