import { useEffect, useState, type CSSProperties, type ReactNode } from 'react'
import { Pencil } from 'lucide-react'
import { useT } from '../../i18n/I18nContext'
import Button from './Button'
import SaveButton from './SaveButton'

interface EditableTextProps {
  /** 当前值：由调用方持有，组件内部只维护草稿 */
  value: string
  /** 保存：返回 false 表示没成功（此时保持展开，让用户接着改） */
  onSave?: (next: string) => Promise<boolean> | boolean
  /**
   * 受控编辑：给了它就只负责「展开输入」，不自己保存——值由调用方的表单持有，
   * 保存走表单底部那颗总保存按钮（编辑资料这类整页提交的弹窗用这个模式）。
   */
  onChange?: (next: string) => void
  /** 多行用 textarea，单行用 input */
  multiline?: boolean
  rows?: number
  maxLength?: number
  placeholder?: string
  /** 空值时收起态显示的灰字 */
  emptyText?: string
  /** 只读（非管理员）：连铅笔都不出现 */
  readOnly?: boolean
  /** 收起态最多显示几行（多行字段用，超出省略） */
  clampLines?: number
  /** 只读时也显示的一句口径（编辑态显示在输入框下方） */
  hint?: string
  /** 编辑态输入框下方的补充内容：同一块里还带开关/勾选的情况 */
  extraContent?: ReactNode
  /** 删除这份内容：给了就在编辑态左下角出现危险按钮 */
  onDelete?: () => Promise<boolean> | boolean
}

/**
 * 「显示 + 编辑」字段：收起态展示现有文字，一颗铅笔点开才换成输入框与保存/取消。
 *
 * 群设置（群名 / 简介 / 公告 / AI 规矩）与私聊设置里那些"常驻输入框 + 保存"的字段
 * 统一走这一个组件 —— 常驻输入框会把每个没在改的字段也画成表单，一屏里全是框。
 *
 * 收起态给的是"读"，不是"占位"：空值才显示 emptyText，有值就直接把内容摆出来。
 * Enter 保存（多行是 Cmd/Ctrl+Enter）、Esc 取消；两个按键都 stopPropagation ——
 * 抽屉自己也监听 Esc，不拦会连抽屉一起关掉。
 */
export default function EditableText({
  value, onSave, onChange, multiline = false, rows = 3, maxLength, placeholder,
  emptyText, readOnly = false, clampLines, hint, extraContent, onDelete,
}: EditableTextProps) {
  const t = useT()
  // 受控模式：值由外部表单持有，本组件只切「显示 / 编辑」两态
  const controlled = !!onChange
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(value)
  const [busy, setBusy] = useState(false)

  // 别处（另一个面板 / 保存回显）改过这份值时跟上
  useEffect(() => { setDraft(value) }, [value])

  const openEdit = () => { setDraft(value); setEditing(true) }
  const cancel = () => { setDraft(value); setEditing(false) }

  const setValue = (next: string) => {
    if (controlled) onChange?.(next)
    else setDraft(next)
  }
  const shown = controlled ? value : draft

  const save = async () => {
    if (controlled || !onSave || busy) return
    setBusy(true)
    try {
      const ok = await onSave(draft)
      if (ok !== false) setEditing(false)
    } finally {
      setBusy(false)
    }
  }

  const remove = async () => {
    if (!onDelete || busy) return
    setBusy(true)
    try {
      if (await onDelete() !== false) { setDraft(''); setEditing(false) }
    } finally {
      setBusy(false)
    }
  }

  if (!editing) {
    const clampStyle: CSSProperties | undefined = clampLines
      ? { display: '-webkit-box', WebkitLineClamp: clampLines, WebkitBoxOrient: 'vertical', overflow: 'hidden' }
      : undefined
    return (
      <div className="group flex items-start gap-2">
        <div className="min-w-0 flex-1">
          {value
            ? <div className="text-sm text-textPrimary whitespace-pre-wrap break-words" style={clampStyle}>{value}</div>
            : <div className="text-sm text-textMuted">{emptyText ?? '—'}</div>}
        </div>
        {!readOnly && (
          <button
            type="button"
            onClick={openEdit}
            className="icon-btn icon-btn-xs shrink-0"
            title={t('common:edit')}
            aria-label={t('common:edit')}
          >
            <Pencil size={13} />
          </button>
        )}
      </div>
    )
  }

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') { e.stopPropagation(); cancel(); return }
    if (e.key === 'Enter' && (!multiline || e.metaKey || e.ctrlKey)) {
      e.preventDefault(); e.stopPropagation()
      // 受控模式没有「本字段的保存」，回车就是改完了、收起来，交给表单底部那颗保存
      if (controlled) cancel()
      else void save()
    }
  }

  const actions = (
    <div className="flex items-center gap-2 shrink-0">
      {controlled ? (
        <Button size="sm" variant="ghost" onClick={cancel}>{t('common:done')}</Button>
      ) : (
        <>
          <Button size="sm" variant="ghost" disabled={busy} onClick={cancel}>{t('common:cancel')}</Button>
          <SaveButton size="sm" saving={busy} disabled={draft === value} onClick={() => void save()} />
        </>
      )}
    </div>
  )

  // 单行：按钮跟输入框同一行——落到下一行会把容器撑高一行，收起/展开时整块内容跳一下
  if (!multiline) {
    return (
      <div className="space-y-2">
        <div className="flex items-center gap-2">
          <input
            autoFocus
            maxLength={maxLength}
            value={shown}
            onChange={(e) => setValue(e.target.value)}
            placeholder={placeholder}
            onKeyDown={onKeyDown}
            className="field flex-1 min-w-0"
          />
          {actions}
        </div>
        {hint && <div className="text-3xs text-textMuted">{hint}</div>}
        {extraContent}
      </div>
    )
  }

  return (
    <div className="space-y-2">
      <textarea
        autoFocus
        rows={rows}
        maxLength={maxLength}
        value={shown}
        onChange={(e) => setValue(e.target.value)}
        placeholder={placeholder}
        onKeyDown={onKeyDown}
        className="field field-noresize w-full"
      />
      {hint && <div className="text-3xs text-textMuted">{hint}</div>}
      {extraContent}
      <div className="flex items-center justify-between gap-2">
        <div>
          {!controlled && onDelete && (
            <Button size="sm" variant="tinted-danger" disabled={busy} onClick={() => void remove()}>
              {t('common:delete')}
            </Button>
          )}
        </div>
        {actions}
      </div>
    </div>
  )
}
