/**
 * 主题插件 theme.css 的按需加载。
 *
 * 只保留生效主题的一个 <link>；停用、切换或没有哈希时移除。
 * 浏览器负责 HTTP 缓存与解析，前端不做额外请求或监听。
 */
import { getApiBaseUrl } from '../../api/baseUrl'

const THEME_CSS_ATTR = 'data-theme-css'

/** 生成主题 CSS 地址；插件 id 与哈希都做 URL 编码，哈希为空时返回空字符串。 */
export function themeCssHref(pluginId: string, hash: string, base = getApiBaseUrl()): string {
  if (!pluginId || !hash) return ''
  return base + '/plugins/' + encodeURIComponent(pluginId) + '/theme.css?v=' + encodeURIComponent(hash)
}

/** 同步当前生效主题的 theme.css 链接；active 为空或不含哈希时移除已有链接。 */
export function syncThemeCss(active: { id: string; hash: string } | null): void {
  if (typeof document === 'undefined') return
  const href = active ? themeCssHref(active.id, active.hash) : ''
  let link = document.head.querySelector('link[' + THEME_CSS_ATTR + ']') as HTMLLinkElement | null
  if (!href) {
    link?.remove()
    return
  }
  if (!link) {
    link = document.createElement('link')
    link.rel = 'stylesheet'
    link.setAttribute(THEME_CSS_ATTR, active!.id)
    document.head.appendChild(link)
  } else if (link.getAttribute(THEME_CSS_ATTR) !== active!.id) {
    link.setAttribute(THEME_CSS_ATTR, active!.id)
  }
  if (link.getAttribute('href') !== href) link.href = href
}

/** 移除主题 CSS 链接；退出登录或卸载时调用。 */
export function clearThemeCss(): void {
  if (typeof document === 'undefined') return
  document.head.querySelectorAll('link[' + THEME_CSS_ATTR + ']').forEach((node) => node.remove())
}
