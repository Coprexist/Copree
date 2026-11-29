/**
 * 创建助手的事件序状态机（纯函数，不碰 React）。
 *
 * 一轮助手输出 = 一个 turn，里面按**到达顺序**排 part（思考 / 工具 / 文本）。
 * 增量只续写「紧挨着的同种 part」——工具之后再来文本，类型变了就另起一段，
 * 绝不会回头并进工具之前那段。老的 appendToAssistant() 只往最后一条 assistant
 * 气泡追加，工具帧又是独立插的，才会把「文本A → 工具 → 文本B」画成「文本A+B → 工具」。
 *
 * 单独一层的理由：排序规则集中在这，组件只管铺 UI；也方便用 node 直接跑序列验证。
 */
import type { TurnFrame } from './creationApi'

/** 一步之内的事件：思考 / 工具 / 文本，按到达顺序排开 */
export type Part =
  | { kind: 'reasoning'; text: string }
  | { kind: 'text'; text: string }
  | { kind: 'tool'; name: string; label: string; detail?: string; running: boolean; error?: boolean }

/** 一轮助手输出就是一个 turn；用户消息与系统提示各自成条，不混进 turn 里 */
export type Item =
  | { kind: 'user'; text: string }
  | { kind: 'turn'; parts: Part[] }
  | { kind: 'notice'; text: string }

/** 工具结果没有结构化摘要时的单行兜底（历史恢复走这里） */
function firstLine(text: string): string {
  const line = (text || '').trim().split('\n')[0] || ''
  return line.length > 120 ? line.slice(0, 120) + '…' : line
}

/**
 * 把落库的历史消息还原成同一套事件序。
 * 后端 visible_messages 的输出是 user / assistant（正文）/ tool（工具结果）平铺，
 * 工具结果跟它前面那段 assistant 输出是同一轮，所以并进同一个 turn 的末尾，
 * 而不是另起一条气泡。
 */
export function itemsFromTranscript(messages: { role: 'user' | 'assistant' | 'tool'; content: string }[]): Item[] {
  const out: Item[] = []
  for (const m of messages) {
    const text = m.content || ''
    if (m.role === 'user') {
      out.push({ kind: 'user', text })
      continue
    }
    if (m.role === 'tool') {
      const part: Part = { kind: 'tool', name: '', label: firstLine(text), detail: text, running: false }
      const last = out[out.length - 1]
      if (last?.kind === 'turn') out[out.length - 1] = { ...last, parts: [...last.parts, part] }
      else out.push({ kind: 'turn', parts: [part] })
      continue
    }
    // assistant 正文：每段开自己的 turn（历史里每条 assistant 消息本来就是一段独立输出）
    if (text.trim()) out.push({ kind: 'turn', parts: [{ kind: 'text', text }] })
  }
  return out
}

/**
 * 文本 / 思考增量：只接在**最后一个 turn 的最后一个 part** 上，且只续写同种 part。
 * 中间隔了工具（或用户消息、提示）就不续写——这正是「文本一开新气泡」的落点。
 */
export function appendDelta(prev: Item[], kind: 'text' | 'reasoning', delta: string): Item[] {
  if (!delta) return prev
  const next = [...prev]
  const last = next[next.length - 1]
  if (!last || last.kind !== 'turn') {
    next.push({ kind: 'turn', parts: [{ kind, text: delta }] })
    return next
  }
  const parts = [...last.parts]
  const tail = parts[parts.length - 1]
  if (tail?.kind === kind) parts[parts.length - 1] = { ...tail, text: tail.text + delta }
  else parts.push({ kind, text: delta })
  next[next.length - 1] = { ...last, parts }
  return next
}

/** 工具帧：独立卡片，接在当前这一步的末尾（工具之后再有文本会另起 part） */
export function pushTool(prev: Item[], frame: TurnFrame): Item[] {
  const part: Part = { kind: 'tool', name: frame.name || '', label: frame.label || '', running: true }
  const next = [...prev]
  const last = next[next.length - 1]
  if (last?.kind === 'turn') next[next.length - 1] = { ...last, parts: [...last.parts, part] }
  else next.push({ kind: 'turn', parts: [part] })
  return next
}

/** 工具结果：回填最近一个还在跑的工具卡片（轮内可以并发，所以从后往前找） */
export function settleTool(prev: Item[], frame: TurnFrame): Item[] {
  const next = [...prev]
  for (let i = next.length - 1; i >= 0; i -= 1) {
    const item = next[i]
    if (item.kind !== 'turn') continue
    const parts = [...item.parts]
    for (let j = parts.length - 1; j >= 0; j -= 1) {
      const p = parts[j]
      if (p.kind === 'tool' && p.running) {
        parts[j] = { ...p, running: false, detail: frame.summary, error: !frame.ok }
        next[i] = { ...item, parts }
        return next
      }
    }
  }
  return prev
}

/**
 * 一轮结束收尾：空壳 turn 不能一直挂着。
 *   · 有正文 / 思考 / 工具 —— 正常保留
 *   · 空且后面还有提示帧（notice）—— 那帧才是解释，空壳直接删
 *   · 空且是最后一条 —— 只有传了 noReply 才算断线，给一句「再发一次试试」
 * 用户中止时传 null：只删空壳，不谎报断线。
 */
export function finalizeTurn(prev: Item[], noReply: string | null): Item[] {
  const next = [...prev]
  let i = -1
  for (let k = next.length - 1; k >= 0; k -= 1) if (next[k].kind === 'turn') { i = k; break }
  if (i < 0) return prev
  const item = next[i]
  if (item.kind !== 'turn') return prev
  const hasContent = item.parts.some((p) => p.kind === 'tool' || !!p.text.trim())
  if (hasContent) return prev
  if (noReply === null || i < next.length - 1) {
    next.splice(i, 1)
    return next
  }
  next[i] = { kind: 'turn', parts: [{ kind: 'text', text: noReply }] }
  return next
}
