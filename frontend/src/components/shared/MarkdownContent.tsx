/**
 * 共享 Markdown 渲染器 — 消息气泡 / 群视界设计页对话 共用（单一实现，勿各自手写）。
 * 从 MessageBubble 抽出：GFM + 数学公式 + 换行 + 代码高亮 + 彩色文字标签 + XSS 过滤。
 */
import { memo } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import remarkBreaks from 'remark-breaks'
import rehypeKatex from 'rehype-katex'
import rehypeRaw from 'rehype-raw'
import rehypeSanitize, { defaultSchema } from 'rehype-sanitize'
import { visit } from 'unist-util-visit'
import CodeRenderer from './CodeRenderer'
import { useEmojiPacks } from '../../hooks/useEmojiPacks'
import { renderEmojiMarkers } from '../../utils/emojiPacks'
import { useBubbleDark } from '../../hooks/useBubbleDark'

// 将行内代码重定向到独立组件，避免和代码块共用同一个 code 组件
function remarkInlineCode() {
  return (tree: any) => { visit(tree, 'inlineCode', (node: any) => {
    node.data = { hName: 'inlinecode' }
  }) }
}

const COLOR_VARS: Record<string, [string, string]> = {
  red: ['255 100 100', '220 50 50'],
  orange: ['255 180 50', '220 130 0'],
  gold: ['255 215 0', '180 140 0'],
  green: ['80 220 120', '20 150 60'],
  blue: ['100 150 255', '50 100 220'],
  purple: ['180 130 255', '130 80 200'],
  pink: ['255 130 200', '220 80 150'],
  gray: ['180 180 180', '100 100 100'],
}

/** 彩色文字标签（<span class="text-red"> / [red]...[/red]）→ 行内颜色；深/浅色底两套，判定见 useBubbleDark */
function colorize(content: string, darkBubble: boolean) {
  const rgb = (k: string) => `rgb(${COLOR_VARS[k][darkBubble ? 0 : 1]})`
  let out = content
  for (const k of Object.keys(COLOR_VARS)) {
    out = out
      .replace(new RegExp(`<span\\s+class=['"]text-${k}['"][^>]*>([\\s\\S]*?)<\\/span>`, 'gi'), `<span style="color:${rgb(k)}">$1</span>`)
      .replace(new RegExp(`\\[${k}\\]([\\s\\S]*?)\\[\\/${k}\\]`, 'g'), `<span style="color:${rgb(k)}">$1</span>`)
  }
  return out
    .replace(/\\\[([\s\S]*?)\\\]/g, '$$$$$1$$$$')
    .replace(/\\\(([\s\S]*?)\\\)/g, '$$$1$$')
}

/** 排版档位：bubble = 窄容器（气泡/日志/侧栏），doc = 宽度够的地方（弹窗正文）。 */
export type MarkdownVariant = 'bubble' | 'doc'

function MarkdownContent({ content, isMine = false, variant = 'bubble' }: {
  content: string
  isMine?: boolean
  variant?: MarkdownVariant
}) {
  // 表情渲染收口于此：正文是字符或 :id: 短码，装了插件才把短码画成图
  const packs = useEmojiPacks()
  const darkBubble = useBubbleDark(isMine)
  return (
    // 排版锚点：列表/引用/标题的样式挂在 .md-body 上（index.css 的「Markdown 正文排版」段），
    // 于是消息气泡、日志正文、世界聊天、创建助手都吃同一份，不必各写一份。配色不走这里——
    // 气泡的 --b-* 变量只对 .bubble-content 生效。
    <div className={variant === 'doc' ? 'md-body md-body--doc' : 'md-body'}>
    <Markdown
      children={colorize(renderEmojiMarkers(content, packs), darkBubble)}
      remarkPlugins={[[remarkGfm, { singleTilde: false }], remarkMath, remarkBreaks, remarkInlineCode]}
      rehypePlugins={[rehypeRaw, [rehypeSanitize, {
        ...defaultSchema,
        tagNames: [...(defaultSchema.tagNames || []), 'inlinecode', 'math', 'math-inline'],
        attributes: {
          ...defaultSchema.attributes,
          a: [...(defaultSchema.attributes?.a || ['href']), 'class', 'target', 'rel'],
          code: [...(defaultSchema.attributes?.code || []), 'class'],
          // 属性名要用 hast 的写法（className 不是 class）：写 class 等于没放行，实测过
          span: [...(defaultSchema.attributes?.span || []), 'style', 'className'],
          img: [...(defaultSchema.attributes?.img || ['src', 'alt']), 'class'],
          div: [...(defaultSchema.attributes?.div || []), 'class'],
        },
      }], rehypeKatex]}
      components={{ 
        code: CodeRenderer,
        inlinecode: ({ children }: any) => (
          <code className="bg-black/5 dark:bg-white/10 rounded px-1 py-0.5 text-[0.85em] inline-block max-w-full break-words">{children}</code>
        ),
        // 表情图按行内尺寸画：renderEmojiMarkers 把 `:id:` 换成插件资源地址，交给
        // react-markdown 就会按源图尺寸铺开（128×128），情绪标记反而抢了正文的重心。
        // 判据是插件资源路径前缀：emoji.json 里 file 写的是 "assets/x.png"，
        // 而 faceAssetUrl 又拼了一层 /assets/，所以实际是 /plugins/<id>/assets/assets/…
        // （看着像双写，但后端白名单按的正是这个相对路径，不能只改一边）。
        img: ({ node, src, alt, ...props }: any) => {
          const isEmoji = typeof src === 'string' && /\/plugins\/[^/]+\/assets\//.test(src)
          if (isEmoji) {
            return (
              <img
                src={src}
                alt={alt || ''}
                title={alt || undefined}
                loading="lazy"
                className="inline-block w-[1.15em] h-[1.15em] align-[-0.2em]"
              />
            )
          }
          return <img src={src} alt={alt || ''} {...props} />
        },
        table: ({ node, ...props }: any) => <div className="markdown-table-wrapper"><table {...props} /></div>,
        th: ({ node, ...props }: any) => <th {...props} />,
        td: ({ node, ...props }: any) => <td {...props} />,
      } as any}
    />
    </div>
  )
}

/**
 * memo 出口：Markdown 是全站最贵的渲染（remark/rehype 每次都要重新解析一遍）。
 * 没有它，页面上任何一个与消息无关的状态变化（最典型：输入框每按一个键）
 * 都会把整页所有气泡重新解析一遍——表现就是输入框"按不动"。
 */
export default memo(MarkdownContent)
