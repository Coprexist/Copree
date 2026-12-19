// SPDX-License-Identifier: MIT
/**
 * 人设系统提示段：把平台持有的现役人设注册到 DSH 会话的系统提示。
 *
 * 事件消息会随会话累积。写在每条事件正文里的人设会被重复保留到上下文压缩。
 * 系统提示是会话的稳定前缀，DSH 在每次请求组装时读取；上下文压缩只替换对话历史，
 * 不删除系统提示。新会话、压缩后的会话与人设更新都不需要重新投递人设。
 *
 * 宿主不提供 systemPrompt 注册面时返回失败，由调用方在事件正文中携带人设作为回退。
 */

/** 人设段名。作用域是单个 agent，不与其它会话冲突。 */
export const PERSONA_SECTION_NAME = 'copree:persona'
/** 人设段位置：部署人设前缀（0）之后、工具指导之前。 */
export const PERSONA_SECTION_ORDER = 1
/** 人设变量名。人设原文作为变量值插入，文本里的花括号不会被当作提示词变量解析。 */
export const PERSONA_VARIABLE_NAME = 'copree_persona'

interface PromptSectionInput {
  name: string
  order: number
  text: string
}

interface PromptHost {
  section: (section: PromptSectionInput) => () => void
  variable: (name: string, provider: () => string) => () => void
}

interface AgentCtxLike {
  systemPrompt?: Partial<PromptHost>
}

interface Registered {
  value: { text: string }
  dispose: () => void
}

/**
 * 会话与人设段的对应关系。
 *
 * 每个会话只注册一次；人设变化时更新变量值，DSH 在下一次系统提示组装时读取新值。
 */
export class PersonaSections {
  private readonly sections = new Map<string, Registered>()

  constructor(private readonly log: (message: string) => void = () => undefined) {}

  /**
   * 同步一个会话的人设段。
   *
   * 返回 true 表示人设由系统提示承载。人设为空时同样返回 true，系统提示不输出该段。
   * 返回 false 表示宿主没有 systemPrompt 注册面，调用方应在事件正文中携带人设。
   */
  sync(sessionId: string, ctx: unknown, persona: string): boolean {
    const text = persona.trim()
    const current = this.sections.get(sessionId)
    if (current !== undefined) {
      if (text === '') {
        this.disposeOne(current, sessionId)
        return true
      }
      current.value.text = text
      return true
    }
    if (text === '') return true
    const host = (ctx as AgentCtxLike | undefined)?.systemPrompt
    const registerSection = host?.section
    const registerVariable = host?.variable
    if (registerSection === undefined || registerVariable === undefined) {
      this.log('宿主上下文没有 systemPrompt 注册面，人设在事件正文中携带')
      return false
    }
    const value = { text }
    let disposeVariable: (() => void) | undefined
    try {
      disposeVariable = registerVariable.call(host, PERSONA_VARIABLE_NAME, () => value.text)
      const disposeSection = registerSection.call(host, {
        name: PERSONA_SECTION_NAME,
        order: PERSONA_SECTION_ORDER,
        text: `{{${PERSONA_VARIABLE_NAME}}}`,
      })
      this.sections.set(sessionId, {
        value,
        dispose: () => {
          try {
            disposeSection()
          } catch (error) {
            this.log(`释放人设段失败：${String(error)}`)
          }
          try {
            disposeVariable?.()
          } catch (error) {
            this.log(`释放人设变量失败：${String(error)}`)
          }
        },
      })
      return true
    } catch (error) {
      if (disposeVariable !== undefined) {
        try {
          disposeVariable()
        } catch {
          // 释放清理失败不覆盖注册错误。
        }
      }
      this.log(`注册人设段失败：${String(error)}`)
      return false
    }
  }

  /** 会话失效时移除注册。 */
  forget(sessionId: string): void {
    const current = this.sections.get(sessionId)
    if (current !== undefined) this.disposeOne(current, sessionId)
  }

  /** 停止时释放全部人设段。 */
  clear(): void {
    for (const [sessionId, current] of [...this.sections]) this.disposeOne(current, sessionId)
  }

  private disposeOne(current: Registered, sessionId: string): void {
    this.sections.delete(sessionId)
    try {
      current.dispose()
    } catch (error) {
      this.log(`释放人设段失败：${String(error)}`)
    }
  }
}
