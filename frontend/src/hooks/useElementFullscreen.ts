import { useCallback, useEffect, useState, type RefObject } from 'react'
import { enterFullscreen, exitFullscreen, fullscreenSupported, onFullscreenChange } from '../utils/fullscreen'

/**
 * 让一个元素进入或退出全屏，并处理浏览器拒绝、ESC 与卸载清理。
 *
 * 浏览器 Fullscreen API 成功时状态以 document.fullscreenElement 为准；请求被拒绝或环境
 * 不支持时进入 fallback 全屏，调用方用 isFullscreen 切换铺满视口的样式。全屏下的 ESC 只
 * 退出全屏，不冒泡给弹窗栈关闭弹窗。卸载时只退出本 hook 进入的全屏，不动其他元素的全屏。
 */
export function useElementFullscreen(targetRef: RefObject<HTMLElement | null>) {
  const [browserFullscreen, setBrowserFullscreen] = useState(false)
  const [fallbackFullscreen, setFallbackFullscreen] = useState(false)
  const isFullscreen = browserFullscreen || fallbackFullscreen

  useEffect(() => onFullscreenChange((on) => {
    setBrowserFullscreen(on && document.fullscreenElement === targetRef.current)
  }), [targetRef])

  useEffect(() => {
    const el = targetRef.current
    return () => {
      if (el && document.fullscreenElement === el) void exitFullscreen()
    }
  }, [targetRef])

  useEffect(() => {
    if (!isFullscreen) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.preventDefault()
      e.stopImmediatePropagation()
      if (targetRef.current && document.fullscreenElement === targetRef.current) void exitFullscreen()
      setFallbackFullscreen(false)
    }
    window.addEventListener('keydown', onKeyDown, true)
    return () => window.removeEventListener('keydown', onKeyDown, true)
  }, [isFullscreen, targetRef])

  const leave = useCallback(async () => {
    if (targetRef.current && document.fullscreenElement === targetRef.current) {
      await exitFullscreen()
    }
    setFallbackFullscreen(false)
  }, [targetRef])

  const toggle = useCallback(async () => {
    if (isFullscreen) {
      await leave()
      return
    }
    const target = targetRef.current
    if (target && fullscreenSupported()) {
      const entered = await enterFullscreen(target)
      if (entered) return
    }
    // 嵌入式 iframe 未授权全屏或浏览器拒绝时，至少让目标元素铺满整个视口。
    setFallbackFullscreen(true)
  }, [isFullscreen, leave, targetRef])

  return { isFullscreen, toggle, leave }
}
