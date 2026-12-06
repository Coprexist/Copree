/**
 * 高级卡（tinted card）—— 视觉本身是平台标准类 .card-tinted（见 index.css），
 * 这里只是它的 React 外壳：给个 tone / 浓度、可选 onClick，别处不要再手写那两个 div。
 *
 * 内部结构与 AI 详情页角色卡当年手写的一模一样（AI 卡面已改为复用它）：
 *   .card-tint-line  流内 4px 顶线，把内容压下 4px
 *   .card-tint-wash  绝对定位、从线的下沿开始，**盖在内容之上** —— "透"就是这么来的
 * 所以换用它之后，角色卡的观感与手写版逐像素一致（2026-11-29 用 compare 验过）。
 *
 * 用法边界：高级卡只给「页面上的焦点块」。列表 tile、表格行这类批量元素不要戴——
 * 二十多条彩线同时亮就是噪声，它们的强调用 hover 时的一点底色差。
 */
import { ReactNode, Ref } from 'react'

type Tone = 'primary' | 'mint' | 'accent' | 'rose'

const TONE_CLASS: Record<Tone, string> = {
  primary: '',
  mint: 'tint-mint',
  accent: 'tint-accent',
  rose: 'tint-rose',
}

interface TintedCardProps {
  /** 色相：primary 品牌紫（默认）/ mint 正常 / accent 待处理 / rose 风险 */
  tone?: Tone
  /**
   * 浓度：默认淡档，给宽卡；deep 用浓档，给窄小的焦点卡（AI 详情页角色卡）。
   * 形状统一，浓度不统一——同一个 50% 铺到 900px 宽的卡上会整片压过内容。
   */
  deep?: boolean
  /** 抬一档投影（页面焦点卡用）。角色卡不用——它改造前后要保持一模一样 */
  elevated?: boolean
  /** 整块可点时传它（渲染成 button + .card-interactive） */
  onClick?: () => void
  /** 卡片本体（投影、圆角、hover 里想加的都可以写这里；不要往这里加 padding，会被 4px 顶线吃掉） */
  className?: string
  /** 内容壳：padding / space-y / flex 这些写这里 */
  bodyClassName?: string
  /** 需要量卡片尺寸（如角色卡算宽度决定两栏）时拿 dom */
  rootRef?: Ref<HTMLDivElement>
  children: ReactNode
}

export default function TintedCard({
  tone = 'primary',
  deep = false,
  elevated = false,
  onClick,
  className = '',
  bodyClassName = '',
  rootRef,
  children,
}: TintedCardProps) {
  const cls = `card card-tinted ${TONE_CLASS[tone]} ${deep ? 'tint-deep' : ''} ${elevated ? 'card-elevated' : ''} ${onClick ? 'card-interactive w-full text-left' : ''} ${className}`
  // 内容壳带 card-tint-body：index.css 里用它把内容壳抬到 wash 之上（z-index 1），
  // 这样「卡面只在缝隙透色」是写死的契约，不靠每个区块自己带 position: relative。
  const inner = (
    <>
      <div className="card-tint-line" aria-hidden />
      <div className="card-tint-wash" aria-hidden />
      <div className={`card-tint-body ${bodyClassName}`}>{children}</div>
    </>
  )
  // 内容里有按钮的卡不能套 button：那种地方不传 onClick
  return onClick
    ? <button type="button" onClick={onClick} className={cls}>{inner}</button>
    : <div ref={rootRef} className={cls}>{inner}</div>
}

export type { TintedCardProps }
