/**
 * 桌面通知：标签页标题未读计数 + 任务栏闪烁
 *
 * - 标签页失焦时，标题显示 "(N) Copree"
 * - 有新未读消息时自动交替标题，触发 Edge/Chrome 任务栏闪烁
 * - 标签页聚焦后立即清除闪烁，恢复原标题
 * - localStorage "notifications_enabled" 控制开关（默认开启）
 * - 免打扰（DND）群/私信不计入未读
 *
 * 未读数取自会话列表那一份（唯一来源），不再自己去拉 /groups + /dm/sessions：
 * 一条消息会同时惊动侧栏、这里、弹窗缓存三家，各自去拉就是三倍的请求
 * （实测这两个接口 146 条 SQL、1.35 秒）。
 *
 * 标题的写入口只有 utils/docTitle 一处：useWebSocket 收到消息时也要闪烁，
 * 两边各自 setInterval 会以 800ms/1000ms 互相覆盖（详见该模块注释）。
 */
import { useState, useEffect, useCallback, useRef, useMemo } from 'react'
import { on } from '../utils/events'
import { useT } from '../i18n/I18nContext'
import { refreshChatLists, useChatLists } from './useChatLists'
import { setCountVisible, setUnreadCount, startTitleFlash, stopTitleFlash } from '../utils/docTitle'
import { totalUnread } from '../utils/dnd'

const STORAGE_KEY = 'notifications_enabled'

/** 会话列表 → 总未读数：与侧栏同一口径，免打扰会话只亮红点，不计入合计 */
function countUnread(groups: any[], sessions: any[]): number {
  return totalUnread(groups) + totalUnread(sessions)
}

export function useDesktopNotification() {
  const [enabled, setEnabledState] = useState<boolean>(() => {
    const stored = localStorage.getItem(STORAGE_KEY)
    // 默认开启
    return stored === null ? true : stored === 'true'
  })
  const t = useT()
  const { groups, sessions } = useChatLists()
  const total = useMemo(() => countUnread(groups, sessions), [groups, sessions])
  const prevRef = useRef(0)

  const setEnabled = useCallback((value: boolean) => {
    setEnabledState(value)
    localStorage.setItem(STORAGE_KEY, value ? 'true' : 'false')
    if (!value) {
      // 关闭通知时立即恢复标题
      setUnreadCount(0)
      stopTitleFlash()
    }
  }, [])

  // 未读数变了 → 写标题；失焦且有新增 = 启动闪烁（闪烁那一面由 docTitle 按当前 unread 画）
  useEffect(() => {
    const prev = prevRef.current
    prevRef.current = total
    // 关掉桌面通知时计数不进标题（unread 归零即回到原标题）
    setUnreadCount(enabled ? total : 0)
    if (enabled && total > 0 && total > prev && document.hidden) {
      startTitleFlash(t('chat:newMessages'))
    } else if (total === 0) {
      stopTitleFlash()
    }
  }, [total, enabled, t])

  // 窗口聚焦/失焦：计数该露就露、该收就收；顺带重拉一次列表，
  // 别的标签页/设备读过的未读靠这一次自愈
  useEffect(() => {
    const onFocus = () => {
      setCountVisible(false)
      stopTitleFlash()
      refreshChatLists()
    }
    const onBlur = () => {
      // 失焦时立即把计数亮出来（数字来自会话列表那一份）
      setCountVisible(true)
      refreshChatLists()
    }

    window.addEventListener('focus', onFocus)
    window.addEventListener('blur', onBlur)

    return () => {
      window.removeEventListener('focus', onFocus)
      window.removeEventListener('blur', onBlur)
      setCountVisible(false)
      stopTitleFlash()
    }
  }, [])

  // 会话列表本身可能变了（自己发过消息、建了新会话）→ 重拉一次
  useEffect(() => on('chat:refresh', (payload) => {
    const type = payload?.type
    if (type === 'dm_notification' || type === 'unread_update' || type === 'message_sent') {
      refreshChatLists()
    }
  }), [])

  // enabled 变化时刷新标题
  useEffect(() => {
    if (!enabled) {
      setUnreadCount(0)
      stopTitleFlash()
    }
  }, [enabled])

  return { enabled, setEnabled }
}
