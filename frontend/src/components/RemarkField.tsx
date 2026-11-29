import { useEffect, useRef, useState } from 'react'
import { Pencil } from 'lucide-react'
import { useT } from '../i18n/I18nContext'
import { Button } from './ui'
import { useRemark, type RemarkTarget } from '../hooks/useRemarks'

interface Props {
  targetType: RemarkTarget
  targetId: number
  placeholder: string
  /** 输入框下方那行说明（各处的口径不一样，所以由调用方给） */
  hint?: string
  /** 保存失败时的统一出口：面板把它塞进自己的错误条 */
  onError?: (message: string) => void
  inputClassName?: string
  /** 按钮档位：默认 sm 与 .field（32px）同高；所在容器整排是别的档位时才覆盖 */
  size?: 'sm' | 'md'
}

/** 保存成功提示的停留时间：够看清，又不至于一直占着按钮 */
const SAVED_FEEDBACK_MS = 1800

/**
 * 备注输入：群设置、私信设置、资料卡三处共用
 *
 * 收起态只占一行「设置备注」（已有备注时显示备注本身），点开才换成输入框——
 * 三处都不必常驻一个空输入框，资料卡也就不会一上来就摆一个灰框。
 *
 * 基线与保存状态仍来自 useRemark；保存成功后自动收起，按钮旁短暂提示「已保存」。
 * Esc 退出编辑、Enter 保存，都 stopPropagation：资料卡/抽屉自己也监听 Esc，
 * 不拦下来会连带把它们一起关掉。
 */
export default function RemarkField({
  targetType, targetId, placeholder, hint, onError, inputClassName, size = 'sm',
}: Props) {
  const t = useT()
  const { value, saving, save } = useRemark(targetType, targetId)
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(value)
  const [justSaved, setJustSaved] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)
  const timer = useRef<number | null>(null)

  // 别处（另一个面板）改过这份备注时也跟上
  useEffect(() => { setDraft(value) }, [value])

  // 组件卸载时把提示的定时器收掉，避免在已卸载的组件上 setState
  useEffect(() => () => {
    if (timer.current !== null) window.clearTimeout(timer.current)
  }, [])

  // 展开就聚焦：点「设置备注」之后光标应该在框里，而不是还要再点一下
  useEffect(() => { if (editing) inputRef.current?.focus() }, [editing])

  const openEdit = () => { setDraft(value); setEditing(true) }
  const closeEdit = () => { setDraft(value); setEditing(false) }

  const commit = async () => {
    if (saving) return
    try {
      await save(draft)
      setJustSaved(true)
      setEditing(false)
      if (timer.current !== null) window.clearTimeout(timer.current)
      timer.current = window.setTimeout(() => setJustSaved(false), SAVED_FEEDBACK_MS)
    } catch (e: any) {
      onError?.(e?.detail || t('error:saveFailed'))
    }
  }

  if (!editing) {
    return (
      <button
        type="button"
        onClick={openEdit}
        // 热区高度靠 min-h 给，不写内边距：这是整行可点的文本触发器，不是按钮形态
        className="group flex w-full min-h-6 items-center gap-1.5 rounded-control text-left text-xs transition-colors"
      >
        <Pencil size={12} className="shrink-0 text-textMuted transition-colors group-hover:text-primary-400" />
        {value ? (
          <span className="truncate text-textSecondary transition-colors group-hover:text-textPrimary">{value}</span>
        ) : (
          <span className="truncate text-textMuted transition-colors group-hover:text-primary-400">
            {t('common:setRemark')}
          </span>
        )}
        {justSaved && <span className="ml-1 shrink-0 text-mint-400">{t('common:saved')}</span>}
      </button>
    )
  }

  return (
    <div>
      <div className="flex items-center gap-2">
        <input
          ref={inputRef}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder={placeholder}
          maxLength={32}
          onKeyDown={(e) => {
            if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); void commit() }
            if (e.key === 'Escape') { e.stopPropagation(); closeEdit() }
          }}
          className={inputClassName ? 'field flex-1 ' + inputClassName : 'field flex-1'}
        />
        <Button
          size={size}
          className="shrink-0"
          disabled={saving || draft.trim() === value}
          onClick={() => void commit()}
        >
          {t('common:save')}
        </Button>
      </div>
      {hint && <div className="text-3xs text-textMuted mt-1">{hint}</div>}
    </div>
  )
}
