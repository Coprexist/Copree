/**
 * 全屏（浏览器 Fullscreen API）的唯一封装。
 *
 * 为什么单独一个文件：沉浸页顶栏、设计页预览以后都可能加全屏入口；
 * vendor 判断、fullscreenEnabled、事件订阅各写一遍，早晚只改到一处。
 * 调用方只做两件事：按钮 → toggleFullscreen() 或 enter/exit；状态 → onFullscreenChange。
 */

/** 当前环境是否允许全屏（嵌入式 iframe 未授权时为 false——此时不要渲染按钮） */
export function fullscreenSupported(): boolean {
  return typeof document !== 'undefined' && document.fullscreenEnabled
}

/** 当前是否处于全屏 */
export function isFullscreen(): boolean {
  return typeof document !== 'undefined' && document.fullscreenElement != null
}

/** 请求一个元素进入全屏。浏览器可能拒绝（没有用户手势、iframe 未授权），返回是否成功。 */
export async function enterFullscreen(target: HTMLElement = document.documentElement): Promise<boolean> {
  try {
    await target.requestFullscreen()
    return true
  } catch {
    return false
  }
}

/** 退出当前全屏；没有全屏时返回 true。 */
export async function exitFullscreen(): Promise<boolean> {
  if (typeof document === 'undefined' || !document.fullscreenElement) return true
  try {
    await document.exitFullscreen()
    return true
  } catch {
    return false
  }
}

/** 切换全屏：已有全屏元素时退出，否则让目标元素进入全屏。 */
export async function toggleFullscreen(target: HTMLElement = document.documentElement): Promise<boolean> {
  return document.fullscreenElement ? exitFullscreen() : enterFullscreen(target)
}

/** 订阅全屏状态变化，返回取消订阅函数 */
export function onFullscreenChange(handler: (on: boolean) => void): () => void {
  const listener = () => handler(isFullscreen())
  document.addEventListener('fullscreenchange', listener)
  return () => document.removeEventListener('fullscreenchange', listener)
}
