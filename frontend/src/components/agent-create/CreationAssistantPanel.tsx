/**
 * 创建助手的对话列 —— 与群视界对话共用零件（ToolBubble / MarkdownContent），
 * 数据源小而不同：一个 POST + 一条 SSE 流，没有会话切换、附件、重连。
 *
 * 表单不在这个组件里：它只把 form 帧交给 CreateAgentPanel，
 * 那一份 AgentForm 仍是全站唯一的表单状态。
 *
 * 渲染顺序严格跟着事件走（2026-11-29 修）：
 * 以前文本帧走 appendToAssistant()，只往后找**最后一条 assistant item** 追加，
 * 工具帧却是独立 push 的。于是「文本A → 工具 → 文本B」被画成「文本A+B → 工具」，
 * 一轮里所有工具调用全堆到轮尾。现在一轮助手输出是一个 turn，里面按到达顺序排
 * part（思考 / 工具 / 文本）——排序规则在 creationEvents.ts，组件只负责铺 UI。
 */
import { useEffect, useRef, useState } from 'react'
import { Brain, ChevronDown, ClipboardList, Globe, Sparkles, Wrench } from 'lucide-react'
import MarkdownContent from '../shared/MarkdownContent'
import { ToolBubble } from '../shared/ChatPanelAtoms'
import ChatInput from '../ChatInput'
import { useT } from '../../i18n/I18nContext'
import { getDraft, runCreatorTurn, MAX_TURN_CHARS, type CreationDraft, type TurnFrame } from './creationApi'
import { appendDelta, finalizeTurn, itemsFromTranscript, pushTool, settleTool, type Item } from './creationEvents'
import type { AgentForm } from './types'

/** 思考块：默认折三行、点开看全文。reasoning 留在它所属的那一步里，
 *  所以工具之后的新思考是新的块，而不是被并到轮首 */
function ReasoningBlock({ text }: { text: string }) {
  const t = useT()
  const [open, setOpen] = useState(false)
  return (
    <button
      type="button"
      onClick={() => setOpen((v) => !v)}
      aria-expanded={open}
      title={t(open ? 'modal:creatorThinkingCollapse' : 'modal:creatorThinkingExpand')}
      className={`flex w-full items-start gap-1.5 text-left rounded-control transition-colors ${open ? 'bg-elevated/50' : 'hover:bg-elevated/30'}`}
    >
      <Brain size={11} className="shrink-0 mt-1 text-textMuted/80" />
      <div className={`flex-1 min-w-0 text-2xs text-textMuted whitespace-pre-wrap break-words ${open ? 'max-h-64 overflow-y-auto' : 'line-clamp-3'}`}>
        {text}
      </div>
      <ChevronDown size={11} className={`shrink-0 mt-1 text-textMuted/80 transition-transform ${open ? 'rotate-180' : ''}`} />
    </button>
  )
}

export default function CreationAssistantPanel({ draft, onForm, className = '' }: {
  draft: CreationDraft
  onForm: (patch: Partial<AgentForm>, preset: string | null, sub: string | null) => void
  className?: string
}) {
  const t = useT()
  const [items, setItems] = useState<Item[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const abortRef = useRef<AbortController | null>(null)
  const listRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    let alive = true
    getDraft(draft.id)
      .then((d) => { if (alive) setItems(itemsFromTranscript(d.messages || [])) })
      .catch(() => {})
    return () => { alive = false }
  }, [draft.id])

  // 直接滚动列表本身：scrollIntoView 会连带滚动外层页面（窄屏整页可滚），
  // 每来一帧就把页面拽走一次，用户刚点完的输入框会跑到屏幕外
  useEffect(() => {
    const list = listRef.current
    if (list) list.scrollTop = list.scrollHeight
  }, [items])

  const send = async (raw: string) => {
    const text = raw.trim()
    if (!text || busy) return
    setError('')
    setBusy(true)
    setItems((prev) => [...prev, { kind: 'user', text }, { kind: 'turn', parts: [] }])
    const controller = new AbortController()
    abortRef.current = controller
    const onFrame = (frame: TurnFrame) => {
      if (frame.type === 'text') {
        setItems((prev) => appendDelta(prev, 'text', frame.delta || ''))
      } else if (frame.type === 'reasoning') {
        setItems((prev) => appendDelta(prev, 'reasoning', frame.delta || ''))
      } else if (frame.type === 'tool') {
        setItems((prev) => pushTool(prev, frame))
      } else if (frame.type === 'tool_result') {
        setItems((prev) => settleTool(prev, frame))
      } else if (frame.type === 'form') {
        onForm(frame.patch || {}, frame.preset ?? null, frame.sub ?? null)
      } else if (frame.type === 'notice') {
        setItems((prev) => [...prev, { kind: 'notice', text: frame.message || '' }])
      } else if (frame.type === 'error') {
        setError(String(frame.message || t('modal:creatorFailed')))
      }
    }
    try {
      await runCreatorTurn(draft.id, text, onFrame, controller.signal)
    } catch (e: any) {
      if (!controller.signal.aborted) setError(String(e?.message || e))
    } finally {
      setBusy(false)
      abortRef.current = null
      // 空壳 turn 的收尾也在状态机里：有内容保留；空且后面有提示帧删掉；
      // 空且是最后一条才说「再发一次试试」（用户中止时传 null，不谎报断线）
      setItems((prev) => finalizeTurn(prev, controller.signal.aborted ? null : t('modal:creatorNoReply')))
    }
  }

  const stop = () => abortRef.current?.abort()

  return (
    <div className={`flex flex-col min-h-0 ${className}`}>
      <div className="flex items-center gap-1.5 text-xs font-medium text-textSecondary mb-2 shrink-0">
        <Sparkles size={13} /> {t('modal:creatorTitle')}
      </div>

      {/* 列表吃掉面板剩下的高度（自己滚）：窄屏上「创建助手」本来就是一整屏，
          以前那个 38vh 封顶是用来和下面的表单分高度的，拆屏之后只会把输入框顶到半空 */}
      <div ref={listRef} className="flex-1 min-h-0 overflow-y-auto space-y-2 pr-1">
        {items.length === 0 && (
          <p className="text-xs text-textMuted leading-relaxed">{t('modal:creatorEmpty')}</p>
        )}
        {items.map((item, index) => {
          if (item.kind === 'user') {
            return (
              <div key={index} className="flex justify-end">
                <div className="max-w-[85%] rounded-card bg-primary-500/15 border border-primary-500/25 px-3 py-1.5 text-sm text-textPrimary whitespace-pre-wrap">
                  {item.text}
                </div>
              </div>
            )
          }
          if (item.kind === 'notice') {
            return (
              <p key={index} className="text-xs text-textMuted leading-relaxed">{item.text}</p>
            )
          }
          // turn：严格按 part 的到达顺序铺开——思考 → 工具 → 该步结论，可以交替出现多轮
          const hasContent = item.parts.some((p) => p.kind === 'tool' || !!p.text.trim())
          const isLastItem = index === items.length - 1
          return (
            <div key={index} className="space-y-1.5 min-w-0">
              {item.parts.map((part, pi) => {
                if (part.kind === 'reasoning') {
                  return <ReasoningBlock key={pi} text={part.text} />
                }
                if (part.kind === 'tool') {
                  return (
                    <ToolBubble
                      key={pi}
                      name={part.name}
                      label={part.label || (part.name === 'web_search' ? t('modal:creatorSearching') : t('modal:creatorFilling'))}
                      detail={part.detail}
                      error={part.error}
                      running={part.running}
                      icon={part.name === 'web_search' ? <Globe size={10} /> : part.name ? <ClipboardList size={10} /> : <Wrench size={10} />}
                    />
                  )
                }
                return (
                  <div key={pi} className="text-sm text-textPrimary min-w-0">
                    <MarkdownContent content={part.text} />
                  </div>
                )
              })}
              {!hasContent && busy && isLastItem && (
                <span className="text-textMuted text-xs">{t('modal:creatorThinking')}</span>
              )}
            </div>
          )
        })}
      </div>

      {error && <p className="text-xs text-rose-400 mt-2 shrink-0">{error}</p>}

      {/* 与群聊/私信同一个输入框：外壳、发送键、Enter 发送、草稿保存都走它。
          创建助手没有附件与表情，关掉左下工具行；流式输出时同一位置换成「停止」*/}
      <div className="shrink-0 mt-2">
        <ChatInput
          conversationType="creator"
          conversationId={draft.id}
          t={t}
          onSend={send}
          connected
          busy={busy}
          onStop={stop}
          showTools={false}
          maxLength={MAX_TURN_CHARS}
          placeholder={t('modal:creatorPlaceholder')}
        />
      </div>
    </div>
  )
}
