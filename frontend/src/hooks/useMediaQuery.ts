import { useEffect, useState } from 'react'

/**
 * 订阅一个 media query（例如 (min-width: 768px)）。
 *
 * 为什么不用 window.innerWidth：那是在渲染里读一次窗口值，不会因为跨越断点而重渲，
 * 于是出现「CSS 已按新断点排版、JS 还按旧断点判断」的错位（返回按钮消失就是这么来的）。
 * matchMedia 只在跨断点那一刻触发一次 setState，比监听 resize 每帧算便宜。
 */
export function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState(() =>
    typeof window !== 'undefined' && window.matchMedia(query).matches)

  useEffect(() => {
    const mql = window.matchMedia(query)
    const onChange = (e: MediaQueryListEvent) => setMatches(e.matches)
    // 首次同步一次：初始化到 effect 之间窗口可能已经变过
    setMatches(mql.matches)
    mql.addEventListener('change', onChange)
    return () => mql.removeEventListener('change', onChange)
  }, [query])

  return matches
}

