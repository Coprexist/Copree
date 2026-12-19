import { useState, useCallback, useEffect, useRef, useMemo, forwardRef, useImperativeHandle } from 'react'
import { Paperclip, Send, Smile, Square } from 'lucide-react'
import { MenuPanel, MenuItem, UnderlineTabs } from './ui'
import { useEmojiPacks } from '../hooks/useEmojiPacks'
import { faceAssetUrl, faceMarkup } from '../utils/emojiPacks'
import { isImeComposing, shouldSubmitOnEnter } from '../utils/chatKeys'
import { clearDraft, loadDraft, saveDraft } from '../utils/draftStorage'

/** 输入框表情面板的显示档位（px）：面板是「挑图」的地方，比正文里的行内表情大得多——
 *  细致的大图按 20px 根本看不清。s 保持原样，后两档按 1.15 / 4 / 6 的比例放大。 */
const EMOJI_PANEL_PX: Record<'s' | 'm' | 'l', number> = { s: 20, m: 56, l: 84 }

/** @提及 的终止字符：与后端 app/utils/text.py 的 _MENTION_STOP 同一套口径
 *  （两处必须一致，否则前端提醒的名字和后端认的名字会对不上） */
const MENTION_STOP_CHARS = new Set<string>([
  ' ', '\t', '\n', '@', '\\',
  ...'，。！？、；：\u201c\u201d\u2018\u2019「」『』【】（）()[]{}<>#+*&^%$!~`|/'.split(''),
])

/** 找出文本里所有 @提及 的短名（到终止字符为止） */
function findMentionTokens(text: string): string[] {
  const tokens: string[] = []
  let at = text.indexOf('@')
  while (at !== -1) {
    let end = at + 1
    while (end < text.length && !MENTION_STOP_CHARS.has(text[end])) end++
    if (end > at + 1) tokens.push(text.slice(at + 1, end))
    at = text.indexOf('@', at + 1)
  }
  return tokens
}

// 输入框高度：MIN_H = 单行（与 textarea 的 min-h-[40px] 一致），自动增长最多再给 3 行。
// 导出给拖拽手柄用——两处的最小高度必须是同一个数，否则拖到底会和自动高度差几像素
export const CHAT_INPUT_MIN_H = 40
const LINE_H = 23
const MAX_H = CHAT_INPUT_MIN_H + 3 * LINE_H

/** 打字时落盘的防抖窗口：整页刷新最多丢这么久的输入；上限与读写规则见 utils/draftStorage.ts */
const DRAFT_SAVE_DEBOUNCE_MS = 300

interface ChatInputProps {
  conversationType: string
  conversationId: number | string
  t: (key: string, vars?: Record<string, string | number>) => string
  onSend: (text: string) => void
  onSendFile?: () => void
  connected: boolean
  hasAttachments?: boolean
  groupMembers?: Array<{ type: string; id: number; name: string; state?: string }>
  /** 用户拖出来的最低高度（总高）；null = 只按内容自动长 */
  inputHeight?: number | null
  /** 传入后，输入框顶边显示拖拽调整高度的手柄，回调参数是新高度（像素） */
  onResizeHeight?: (height: number) => void
  /** 覆盖默认占位文案（默认按会话类型取群聊/私信那两句） */
  placeholder?: string
  /** 单次输入字数上限（创建助手这类有字数限制的场景） */
  maxLength?: number
  /** 正在流式输出：发送键换成「停止」 */
  busy?: boolean
  onStop?: () => void
  /** 左下角的附件 / 表情工具行；没有附件与表情的场景（如创建助手）传 false */
  showTools?: boolean
}

/**
 * 独立输入框。管理自身 value 和 @mention 状态，打字不触发父组件重渲染。
 */
const ChatInputFunc = ({ conversationType, conversationId, t, onSend, onSendFile, connected, hasAttachments, groupMembers, inputHeight, onResizeHeight, placeholder, maxLength, busy = false, onStop, showTools = true }: ChatInputProps, ref: React.ForwardedRef<HTMLTextAreaElement>) => {
  const [value, setValue] = useState('')
  // 内容自然高度（已按单行下限与 3 行上限裁剪）：输入框高度 = max(它, 用户拖出来的高度)
  const [contentH, setContentH] = useState(CHAT_INPUT_MIN_H)
  const [emojiOpen, setEmojiOpen] = useState(false)
  const emojiPacks = useEmojiPacks()
  // 面板按表情包分页（下划线页签）：换的是「一屏表情」，属于切换视图
  const [emojiPackId, setEmojiPackId] = useState('')
  const activePack = emojiPacks.find((p) => p.id === emojiPackId) || emojiPacks[0]
  const valueRef = useRef('')
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  useImperativeHandle(ref, () => textareaRef.current!, [])

  // @mention 检测
  const [mentionQuery, setMentionQuery] = useState('')
  const [mentionActive, setMentionActive] = useState(false)
  const [mentionIdx, setMentionIdx] = useState(0)
  const mentionFiltered = useMemo(() =>
    mentionQuery ? (groupMembers || []).filter(m => m.name.toLowerCase().includes(mentionQuery.toLowerCase())) : (groupMembers || [])
  , [mentionQuery, groupMembers])

  useEffect(() => { valueRef.current = value }, [value])

  // 拖拽高度或内容高度变化时同步到 textarea DOM
  useEffect(() => {
    const ta = textareaRef.current
    if (!ta) return
    ta.style.height = Math.max(CHAT_INPUT_MIN_H, inputHeight || 0, contentH) + 'px'
  }, [inputHeight, contentH])

  // ── 草稿：恢复 + 页面销毁时落盘 ──
  // 只在卸载时保存不够：整页刷新（发版后 chunk 失效触发的 reload、401 跳登录）时
  // 浏览器直接销毁页面，React 的 cleanup 不会执行。草稿按会话隔离，读写规则见 draftStorage。
  useEffect(() => {
    const saved = loadDraft(conversationType, conversationId)
    if (saved) setValue(saved)

    const saveNow = () => saveDraft(conversationType, conversationId, valueRef.current)
    // pagehide 比 beforeunload 可靠：移动端与 bfcache 场景都会触发，且不弹确认框
    window.addEventListener('pagehide', saveNow)
    return () => {
      window.removeEventListener('pagehide', saveNow)
      saveNow()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conversationType, conversationId])

  // ── 草稿：输入时防抖落盘 ──
  // 即便下一秒整页刷新，最多只丢 DRAFT_SAVE_DEBOUNCE_MS 内的字。
  useEffect(() => {
    const timer = setTimeout(() => {
      saveDraft(conversationType, conversationId, value)
    }, DRAFT_SAVE_DEBOUNCE_MS)
    return () => clearTimeout(timer)
  }, [value, conversationType, conversationId])

  // @ 检测
  const detectMention = useCallback((val: string, cursorPos: number) => {
    const before = val.slice(0, cursorPos)
    const atIdx = before.lastIndexOf('@')
    if (atIdx >= 0) {
      const after = val.slice(atIdx + 1, cursorPos)
      if (/^[\w\u4e00-\u9fff]*$/.test(after)) {
        setMentionQuery(after)
        setMentionActive(true)
        setMentionIdx(0)
        return
      }
    }
    setMentionActive(false)
  }, [])

  // 插入 @ 名字
  const insertMention = useCallback((name: string) => {
    const ta = textareaRef.current
    if (!ta) return
    const cursorPos = ta.selectionStart
    const before = value.slice(0, cursorPos)
    const atIdx = before.lastIndexOf('@')
    if (atIdx === -1) return
    const newBefore = before.slice(0, atIdx) + '@' + name + ' '
    const newValue = newBefore + value.slice(cursorPos)
    setValue(newValue)
    setMentionActive(false)
    requestAnimationFrame(() => {
      ta.focus()
      const newPos = newBefore.length
      ta.setSelectionRange(newPos, newPos)
    })
  }, [value])

  // 有字符的表情插入字符（输入框即为所见），仅图片的插入 :id: 短码
  const insertEmoji = useCallback((markup: string) => {
    const ta = textareaRef.current
    if (!ta) return
    const cursorPos = ta.selectionStart
    const before = value.slice(0, cursorPos)
    const token = markup
    setValue(before + token + value.slice(cursorPos))
    requestAnimationFrame(() => {
      ta.focus()
      const next = before.length + token.length
      ta.setSelectionRange(next, next)
    })
  }, [value])

  // 手打 @短名（漏了括号后缀）时提醒一句：@ 是全字匹配，少一个字都喊不醒对方
  const mentionFix = useMemo(() => {
    if (mentionActive || !groupMembers?.length) return null
    const names = groupMembers.map((m) => m.name)
    for (const token of findMentionTokens(value)) {
      if (names.includes(token)) continue
      const candidates = names.filter((n) => n.startsWith(token))
      // 已经打全了就别提醒（提取在括号处截断，"@浮生（人物志1）" 的 token 仍是"浮生"）
      if (candidates.length === 1 && !value.includes(`@${candidates[0]}`)) {
        return { token, name: candidates[0] }
      }
    }
    return null
  }, [value, groupMembers, mentionActive])

  // 一键补全：把 @短名 换成 @完整名字，光标落到名字后面
  const applyMentionFix = useCallback(() => {
    if (!mentionFix) return
    const next = value.split(`@${mentionFix.token}`).join(`@${mentionFix.name} `)
    setValue(next)
    requestAnimationFrame(() => {
      const ta = textareaRef.current
      if (!ta) return
      ta.focus()
      ta.setSelectionRange(next.length, next.length)
    })
  }, [mentionFix, value])

  // 发送：草稿与输入值一起清掉，发送后不再等防抖回落
  const doSend = useCallback(() => {
    onSend(value.trim())
    setValue('')
    clearDraft(conversationType, conversationId)
    // 发完把「内容撑出来的高度」清掉：高度 = max(单行, 用户拖出来的, contentH)，
    // 只清 contentH —— 用户自己拉高的那一截要留着，那是用户的选择，不是内容的。
    setContentH(CHAT_INPUT_MIN_H)
  }, [value, onSend, conversationType, conversationId])

  const handleChange = useCallback((e: React.ChangeEvent<HTMLTextAreaElement>) => {
    const ta = e.target
    setValue(ta.value)
    detectMention(ta.value, ta.selectionStart)
    // 自动缩放：量内容高度再夹到 [单行, 3 行上限]。
    // textarea 的 auto 高度只认 rows，不认折行后的内容，所以必须读 scrollHeight；
    // 而 scrollHeight 不含上下边框，不补这 2px 就会永远差一点——多行时底部挂着一条细滚动条
    const borderY = ta.offsetHeight - ta.clientHeight
    ta.style.height = 'auto'
    const next = Math.min(Math.max(ta.scrollHeight + borderY, CHAT_INPUT_MIN_H), MAX_H)
    setContentH(next)
    ta.style.height = Math.max(CHAT_INPUT_MIN_H, inputHeight || 0, next) + 'px'
  }, [detectMention, inputHeight])

  const handleKeyDown = useCallback((e: React.KeyboardEvent) => {
    // @mention 导航。输入法组合态的 Enter/Tab 属于候选词确认，不选人。
    if (mentionActive && mentionFiltered.length > 0) {
      if (e.key === 'ArrowDown') { e.preventDefault(); setMentionIdx(i => (i + 1) % mentionFiltered.length); return }
      if (e.key === 'ArrowUp') { e.preventDefault(); setMentionIdx(i => (i - 1 + mentionFiltered.length) % mentionFiltered.length); return }
      if ((e.key === 'Enter' || e.key === 'Tab') && !isImeComposing(e.nativeEvent)) {
        e.preventDefault()
        insertMention(mentionFiltered[mentionIdx].name)
        return
      }
      if (e.key === 'Escape') { e.preventDefault(); setMentionActive(false); return }
    }
    // Enter 发送：Shift+Enter 换行，组合态 Enter 不发送
    if (shouldSubmitOnEnter({
      key: e.key, shiftKey: e.shiftKey, ctrlKey: e.ctrlKey, metaKey: e.metaKey,
      isComposing: e.nativeEvent.isComposing, keyCode: e.nativeEvent.keyCode,
    })) {
      e.preventDefault()
      doSend()
    }
  }, [mentionActive, mentionFiltered, mentionIdx, insertMention, doSend])

  return (
    // 一张卡片装下输入与工具栏（照 DSH 主输入框）：输入在上，工具在左下、发送在右下；
    // 整块用 focus-within 出焦点环，内部各元素不再各带一圈边
    <div className="relative shrink-0">
      {/* 拖拽调整输入框高度：手柄贴在输入框顶边，调用方把活动状态栏、附件预览与引用条排在其上方。
          仅在桌面端显示：手机上拖动手柄与消息列表的滚动手势冲突。平时是一条 8px 的透明带，
          悬停时显示细把手 */}
      {onResizeHeight && (
        <div
          className="group/handle hidden md:flex absolute inset-x-0 -top-1 h-2 items-center justify-center cursor-row-resize"
          title={t('chat:dragToResize')}
          onMouseDown={(e) => {
            const startY = e.clientY
            // 从当前视觉高度起拖：inputHeight 保存总高的下限，内容自动增长的部分已包含在内
            const startTotalH = Math.max(CHAT_INPUT_MIN_H, textareaRef.current?.offsetHeight || 0)
            const onMove = (ev: MouseEvent) => {
              onResizeHeight(Math.max(CHAT_INPUT_MIN_H, startTotalH + startY - ev.clientY))
            }
            const onUp = () => {
              window.removeEventListener('mousemove', onMove)
              window.removeEventListener('mouseup', onUp)
            }
            window.addEventListener('mousemove', onMove)
            window.addEventListener('mouseup', onUp)
          }}
        >
          <span className="h-[3px] w-10 rounded-full bg-textMuted/0 transition-colors group-hover/handle:bg-textMuted/45" />
        </div>
      )}

      {/* 没 @ 到人的提醒：@ 是全字匹配，漏了括号后缀对方根本收不到；给一键补全 */}
      {mentionFix && (
        <div className="absolute bottom-full left-4 mb-1 flex items-center gap-2 rounded-control border border-border bg-elevated px-3 py-1.5 text-2xs text-textSecondary elev-lg z-modal">
          <span>{t('chat:mentionHint', { token: mentionFix.token, name: mentionFix.name })}</span>
          <button
            type="button"
            className="btn btn-xs btn-outline"
            onMouseDown={(e) => { e.preventDefault(); applyMentionFix() }}
          >
            {t('chat:mentionHintFix')}
          </button>
        </div>
      )}

      {/* @mention 弹出列表：没有匹配也留一个空态。
          整块消失会让用户分不清「没人叫这个名字」和「@ 功能坏了、按键没反应」——
          同一个位置给出同一句话，是这两种情况唯一的区分手段。 */}
      {mentionActive && (
        <MenuPanel className="absolute bottom-full left-4 mb-1 w-56 max-h-40 overflow-y-auto py-1 z-modal">
          {mentionFiltered.length === 0 ? (
            <div className="px-3 py-2 text-2xs text-textMuted">{t('chat:mentionEmpty')}</div>
          ) : mentionFiltered.map((m, i) => (
            <MenuItem
              key={`${m.type}:${m.id}`}
              active={i === mentionIdx}
              className="py-2 text-xs"
              onMouseDown={(e) => { e.preventDefault(); insertMention(m.name) }}
            >
              {m.name}
            </MenuItem>
          ))}
        </MenuPanel>
      )}

      {/* 悬浮玻璃胶囊：与手机端底部菜单同一份 .glass-float（圆角/半透明/模糊/投影都在那儿） */}
      <div className="glass-float glass-float--input px-1.5 py-1.5 focus-within:border-primary-500/40 focus-within:ring-2 focus-within:ring-primary-500/20">
        {/* ui-standard-ignore: glass-float 内的透明输入（无边框/底色、随内容增高），换 .field 会破坏玻璃输入区 */}
        <textarea
          ref={textareaRef}
          value={value}
          onChange={handleChange}
          onKeyDown={handleKeyDown}
          placeholder={placeholder ?? (conversationType === 'dm' ? t('chat:dmInputPlaceholder') : t('chat:groupInputPlaceholder'))}
          maxLength={maxLength}
          rows={1}
          className="w-full resize-none bg-transparent px-2.5 pt-2 pb-1 text-sm leading-6 text-textPrimary outline-none placeholder:text-textMuted"
        />
        <div className={`flex items-end gap-2 ${showTools ? 'justify-between' : 'justify-end'}`}>
          <div className={`flex items-center gap-0.5 ${showTools ? '' : 'hidden'}`}>
            <button
              onClick={() => onSendFile?.()}
              className="icon-btn"
              title={t('chat:addAttachment')}
            >
              <Paperclip size={17} />
            </button>

            {/* 装表情包插件才有这个入口：没装就不显示，输入框保持原样 */}
            {emojiPacks.length > 0 && (
              <div className="relative shrink-0">
                <button
                  onClick={() => setEmojiOpen((open) => !open)}
                  className={`icon-btn ${emojiOpen ? 'is-active' : ''}`}
                  title={t('chat:addEmoji')}
                >
                  <Smile size={17} />
                </button>
                {emojiOpen && (
                  <MenuPanel className="absolute bottom-full left-0 mb-1 w-80 max-h-72 overflow-y-auto z-modal">
                    {/* 表情包用下划线页签分页：换的是「一屏表情」，属于切换视图 */}
                    <div className="px-2 pt-1">
                      <UnderlineTabs
                        grow
                        size="sm"
                        items={emojiPacks.map((p) => ({ key: p.id, label: p.name }))}
                        value={activePack?.id || ''}
                        onChange={setEmojiPackId}
                      />
                    </div>
                    <div className="flex flex-wrap gap-1 p-2">
                      {(activePack?.faces || []).map((face) => {
                        const px = EMOJI_PANEL_PX[face.size || 'm']
                        return (
                          <button
                            key={face.id}
                            type="button"
                            title={face.name}
                            onMouseDown={(e) => { e.preventDefault(); insertEmoji(faceMarkup(face)) }}
                            className="flex items-center justify-center rounded-control hover:bg-elevated transition-colors"
                            style={{ width: px + 8, height: px + 8 }}
                          >
                            {face.emoji || (face.file
                              ? <img src={faceAssetUrl(activePack!, face)} alt={face.name} style={{ width: px, height: px, objectFit: 'contain' }} loading="lazy" />
                              : face.name.slice(0, 1))}
                          </button>
                        )
                      })}
                      {(activePack?.faces || []).length === 0 && (
                        <div className="px-1 py-2 text-3xs text-textMuted">{t('chat:emojiPacks')}</div>
                      )}
                    </div>
                  </MenuPanel>
                )}
              </div>
            )}

          </div>
          {/* 流式输出时同一位置换成「停止」——形状不变，只换动作 */}
          {busy && onStop ? (
            <button onClick={onStop} className="btn btn-sm btn-secondary gap-1.5" title={t('chat:stop')}>
              {t('chat:stop')}
              <Square size={13} />
            </button>
          ) : (
            /* 发送：文字 + 纸飞机，与 DSH 主输入框同形；空内容时整块压暗但保持形状 */
            <button
              onClick={doSend}
              disabled={(!value.trim() && !hasAttachments) || !connected || busy}
              className="btn btn-sm btn-primary gap-1.5"
              title={t('chat:send')}
            >
              {t('chat:send')}
              <Send size={14} />
            </button>
          )}
        </div>
      </div>
    </div>
  )
}

const ChatInput = forwardRef(ChatInputFunc)
export default ChatInput
