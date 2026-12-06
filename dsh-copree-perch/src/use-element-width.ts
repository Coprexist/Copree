// SPDX-License-Identifier: MIT
/**
 * 观测元素实时宽度（0 = 尚未测量），返回 [ref 回调, 宽度]。
 *
 * 与平台 frontend/src/hooks/useElementWidth.ts 同一实现、同一用途：布局要看「这块地方
 * 实际有多宽」，而不是视口宽度 —— 面板挂在右栏或浮层里，外层还有导航与边距，
 * window.innerWidth 会把可用空间算大，据此决定两栏/竖排就会挤出去。
 *
 * 用 ref 回调而非 RefObject：元素随条件渲染挂载/卸载时，ResizeObserver 自动改绑。
 */
import { useCallback, useEffect, useRef, useState } from 'react'

export function useElementWidth(): [(node: HTMLElement | null) => void, number] {
  const [width, setWidth] = useState(0)
  const observerRef = useRef<ResizeObserver | null>(null)

  useEffect(() => () => observerRef.current?.disconnect(), [])

  const ref = useCallback((node: HTMLElement | null) => {
    observerRef.current?.disconnect()
    observerRef.current = null
    if (node === null) return
    const observer = new ResizeObserver((entries) => {
      const entry = entries[0]
      if (entry !== undefined) setWidth(entry.contentRect.width)
    })
    observer.observe(node)
    observerRef.current = observer
    setWidth(node.getBoundingClientRect().width)
  }, [])

  return [ref, width]
}
