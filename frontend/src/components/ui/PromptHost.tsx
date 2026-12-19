import { KeyboardEvent, useEffect, useRef, useState, type FocusEvent } from 'react'
import Modal from './Modal'
import Input from './Input'
import Button from './Button'
import { useT } from '../../i18n/I18nContext'
import { promptQueue, type PromptOptions } from '../../utils/promptQueue'

/**
 * 全局输入弹窗宿主（在 Layout 根部挂一次）
 *
 * 一次展示一个输入请求。输入框自动聚焦并选中默认文本，Enter 提交，Esc 或取消按钮返回 null。
 * 队列、去重键与卸载清理在 utils/promptQueue.ts。
 */
interface PromptBodyProps {
  options: PromptOptions
  onCancel: () => void
  onConfirm: (value: string) => void
}

function PromptBody({ options, onCancel, onConfirm }: PromptBodyProps) {
  const t = useT()
  const [value, setValue] = useState(options.defaultValue ?? '')
  const didAutoSelect = useRef(false)

  const handleFocus = (e: FocusEvent<HTMLInputElement>) => {
    if (didAutoSelect.current) return
    didAutoSelect.current = true
    e.currentTarget.select()
  }

  const handleKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key !== 'Enter' || e.nativeEvent.isComposing) return
    e.preventDefault()
    onConfirm(value)
  }

  return (
    <Modal
      open
      onClose={onCancel}
      width="max-w-sm"
      title={options.title}
      footer={
        <>
          <Button variant="secondary" onClick={onCancel}>
            {options.cancelLabel || t('common:cancel')}
          </Button>
          <Button variant="primary" onClick={() => onConfirm(value)}>
            {options.confirmLabel || t('common:confirm')}
          </Button>
        </>
      }
    >
      {options.message && (
        <div className="text-sm text-textSecondary mb-3 whitespace-pre-line">{options.message}</div>
      )}
      <Input
        autoFocus
        value={value}
        placeholder={options.placeholder}
        onChange={(e) => setValue(e.target.value)}
        onFocus={handleFocus}
        onKeyDown={handleKeyDown}
      />
    </Modal>
  )
}

export default function PromptHost() {
  const [, force] = useState(0)
  useEffect(() => {
    const unsubscribe = promptQueue.subscribe(() => force((n) => n + 1))
    return () => {
      unsubscribe()
      promptQueue.dispose()
    }
  }, [])

  const entry = promptQueue.getCurrent()
  if (!entry) return null

  return (
    <PromptBody
      key={entry.id}
      options={entry.options}
      onCancel={() => promptQueue.resolveCurrent(null)}
      onConfirm={(value) => promptQueue.resolveCurrent(value)}
    />
  )
}
