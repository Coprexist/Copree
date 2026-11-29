import { useCallback, useEffect, useState, type RefObject } from 'react'

export interface ScrollEdges {
  /** 已经滚到顶（含没溢出） */
  atTop: boolean
  /** 已经滚到底（含没溢出） */
  atBottom: boolean
}

/** 判定「到边」的容差：1px 取整误差不该让渐隐忽隐忽现 */
const DEFAULT_LOCK = 8

/**
 * 滚动区两端的「还有内容」状态。
 *
 * 为什么不是纯 CSS：渐隐只该出现在「确实还有内容」的那一端。常驻的底部渐隐在滚到底时
 * 会骗人（看起来像下面还有东西），而顶部常驻渐隐会吃掉停在顶时的第一行。所以两端都得
 * 跟着滚动位置走，CSS 读不到 scrollTop，只能在这里算。
 *
 * 三个信号缺一不可：
 * - scroll：滚动本身
 * - ResizeObserver：容器被拉高/压矮（窗口缩放、抽屉展开）
 * - MutationObserver：内容增减（菜单项显隐、页签切换）——容器尺寸没变，但它变了
 *
 * @param deps 元素可能被重新挂载的条件（例如折叠/展开切换了节点）。元素换了，监听要重绑。
 */
export function useScrollEdges(
  ref: RefObject<HTMLElement | null>,
  deps: unknown[] = [],
  lock = DEFAULT_LOCK,
): ScrollEdges {
  const [edges, setEdges] = useState<ScrollEdges>({ atTop: true, atBottom: true })

  const update = useCallback(() => {
    const el = ref.current
    if (!el) return
    const atTop = el.scrollTop <= lock
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight <= lock
    // 状态没变就别 setState：滚动是高频事件，白渲染一次就掉一帧
    setEdges((prev) => (prev.atTop === atTop && prev.atBottom === atBottom ? prev : { atTop, atBottom }))
  }, [ref, lock])

  useEffect(() => {
    const el = ref.current
    if (!el) return
    update()

    el.addEventListener('scroll', update, { passive: true })
    const resize = new ResizeObserver(update)
    resize.observe(el)
    const mutate = new MutationObserver(update)
    mutate.observe(el, { childList: true, subtree: true })

    return () => {
      el.removeEventListener('scroll', update)
      resize.disconnect()
      mutate.disconnect()
    }
    // 展开 deps：调用方传的通常是原始值（collapsed / view），元素换了就重绑
  }, [ref, update, ...deps])

  return edges
}

/**
 * 两端渐隐的类名，三选一。
 *
 * 不能各挂一个类：mask-image 是单条属性，后写的覆盖先写的，结果只剩一端。
 */
export function scrollFadeClass({ atTop, atBottom }: ScrollEdges): string {
  if (!atTop && !atBottom) return 'scroll-fade-both'
  if (!atTop) return 'scroll-fade-top'
  if (!atBottom) return 'scroll-fade-bottom'
  return ''
}
