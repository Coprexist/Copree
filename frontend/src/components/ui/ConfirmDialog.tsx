import { ReactNode, useEffect, useState } from 'react'
import { AlertTriangle } from 'lucide-react'
import Modal from './Modal'
import Button from './Button'
import { useT } from '../../i18n/I18nContext'
import { createConfirmQueue } from '../../utils/confirmQueue'

/**
 * 统一确认弹窗（替换原生 confirm()）
 *
 * 原生 confirm() 是浏览器默认样式，破坏整体观感。
 * 用法：把「是否确认」变成受控状态，返回 Promise<boolean>。
 *
 * 示例：
 *   const confirmed = await confirmAsync({ title: '删除？', message: '不可恢复' })
 */
export interface ConfirmOptions {
  title?: string
  /** 正文：字符串按纯文本渲染；需要富内容（引用卡片、提示行）时传 ReactNode */
  message: ReactNode
  confirmText?: string
  cancelText?: string
  danger?: boolean
  /** 去重键：展示中/排队中的同键请求只保留一个（防重复触发弹出第二个弹窗） */
  key?: string
}

// 全局确认队列：一次展示一个确认，同键请求复用同一个 Promise。
// 队列实现与去重键规则在 utils/confirmQueue.ts。
// 非字符串 message 未显式给 key 时，每个请求使用唯一键，避免只有 title 相同的不同确认被合并。
const confirmQueue = createConfirmQueue<ConfirmOptions>()

/** 在任意处调用：返回 Promise，用户确认后 resolve(true/false) */
export function confirmAsync(options: ConfirmOptions): Promise<boolean> {
  return confirmQueue.request(options)
}

/** 全局确认弹窗组件（在 App 根部挂一次） */
export function ConfirmDialogHost() {
  const t = useT()
  const [, force] = useState(0)
  // 订阅必须放 effect：写在渲染体里会每次渲染都往 Set 塞一个永不摘除的监听（泄漏，StrictMode 下翻倍）
  useEffect(() => {
    const unsubscribe = confirmQueue.subscribe(() => force((n) => n + 1))
    return () => {
      unsubscribe()
      // 宿主卸载时将所有 pending 按取消处理（resolve(false)）并清空，调用方不会等待未完成的 Promise
      confirmQueue.dispose()
    }
  }, [])

  const options = confirmQueue.getCurrent()?.options
  if (!options) return null

  return (
    <Modal
      open
      onClose={() => confirmQueue.resolveCurrent(false)}
      width="max-w-sm"
      title={
        <span className="flex items-center gap-2">
          <AlertTriangle size={18} className={options.danger ? 'text-rose-400' : 'text-accent-400'} />
          {options.title || t('common:confirm')}
        </span>
      }
      footer={
        <>
          <Button variant="secondary" onClick={() => confirmQueue.resolveCurrent(false)}>
            {options.cancelText || t('common:cancel')}
          </Button>
          <Button variant={options.danger ? 'danger' : 'primary'} onClick={() => confirmQueue.resolveCurrent(true)}>
            {options.confirmText || t('common:confirm')}
          </Button>
        </>
      }
    >
      <div className="text-sm text-textSecondary">{options.message}</div>
    </Modal>
  )
}
