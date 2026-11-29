import { useCallback, useEffect, useState } from 'react'
import { useMediaQuery } from './useMediaQuery'
import type { SidebarExpand, SidebarVisibility } from '../utils/chatSidebarMode'

const VIS_KEY = 'chat_sidebar_visibility'
const EXPAND_KEY = 'chat_sidebar_expand'
const PREFS_EVENT = 'chat-sidebar-prefs'

/** 有没有第二栏的分界：>=768 放得下一条 52px 头像列；更窄只有抽屉 */
export const RESIDENT_QUERY = '(min-width: 768px)'
/** 够不够并排两栏的分界：>=1024。只在 expand=auto 时用来选推挤还是浮层 */
export const ROOMY_QUERY = '(min-width: 1024px)'

export function useResidentSidebar(): boolean {
  return useMediaQuery(RESIDENT_QUERY)
}

export function useRoomySidebar(): boolean {
  return useMediaQuery(ROOMY_QUERY)
}

function read<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const raw = localStorage.getItem(key)
    return allowed.includes(raw as T) ? (raw as T) : fallback
  } catch {
    return fallback
  }
}

/**
 * 会话列表的两个用户偏好（设置页与聊天页共用同一份存法）：
 *   visibility：跟随自动宽度 / 总是显示 / 总是隐藏
 *   expand：    跟随自动宽度 / 浮层覆盖 / 推挤挤压
 *
 * expand 只在「有第二栏」时有意义——窄屏没有第二栏可推，只能抽屉。
 */
export function useChatSidebarPrefs() {
  const [visibility, setVisibilityState] = useState<SidebarVisibility>(
    () => read<SidebarVisibility>(VIS_KEY, ['auto', 'always', 'never'], 'auto'))
  const [expand, setExpandState] = useState<SidebarExpand>(
    () => read<SidebarExpand>(EXPAND_KEY, ['auto', 'overlay', 'push'], 'auto'))

  const setVisibility = useCallback((v: SidebarVisibility) => {
    setVisibilityState(v)
    try { localStorage.setItem(VIS_KEY, v) } catch { /* 隐私模式写不了，内存里生效即可 */ }
    window.dispatchEvent(new Event(PREFS_EVENT))
  }, [])
  const setExpand = useCallback((v: SidebarExpand) => {
    setExpandState(v)
    try { localStorage.setItem(EXPAND_KEY, v) } catch { /* 同上 */ }
    window.dispatchEvent(new Event(PREFS_EVENT))
  }, [])

  // 设置页与聊天页是两个组件实例：同页靠自定义事件，跨标签页靠 storage 事件
  useEffect(() => {
    const sync = () => {
      setVisibilityState(read<SidebarVisibility>(VIS_KEY, ['auto', 'always', 'never'], 'auto'))
      setExpandState(read<SidebarExpand>(EXPAND_KEY, ['auto', 'overlay', 'push'], 'auto'))
    }
    window.addEventListener(PREFS_EVENT, sync)
    window.addEventListener('storage', sync)
    return () => {
      window.removeEventListener(PREFS_EVENT, sync)
      window.removeEventListener('storage', sync)
    }
  }, [])

  return { visibility, expand, setVisibility, setExpand }
}

