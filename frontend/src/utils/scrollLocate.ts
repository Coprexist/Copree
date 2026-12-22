/**
 * 消息定位的滚动位置计算：纯函数，DOM 尺寸与偏移由调用方读取。
 *
 * 可见区从容器顶部的悬浮头部让位（paddingTop）到容器底部扣除悬浮输入区高度之间。
 * 居中模式把目标放在可见区中央；目标高度超过可见区 72% 时改为顶部对齐（留 8px），
 * 防止长消息从中间开始显示。目标位置夹在 [0, scrollHeight - containerHeight]。
 */
export interface LocatePositionInput {
  currentScrollTop: number
  /** 目标顶部相对滚动容器顶部的偏移（当前视口坐标） */
  targetOffsetTop: number
  targetHeight: number
  containerHeight: number
  scrollHeight: number
  /** 容器顶部被悬浮头部（含提示条）让出的高度 */
  paddingTop: number
  /** 底部悬浮输入区高度 */
  composerHeight: number
  mode?: 'center' | 'top'
}

export interface LocatePosition {
  scrollTop: number
  /** 滚动后目标顶部相对容器顶部的偏移 */
  targetTop: number
  /** 是否按居中放置（否则为顶部对齐） */
  centered: boolean
}

/** 顶部对齐时目标距可见区上沿的留白（像素） */
export const LOCATE_TOP_GAP = 8
/** 目标高度超过可见区这一比例时改用顶部对齐 */
export const LOCATE_LONG_RATIO = 0.72

export function resolveLocatePosition(input: LocatePositionInput): LocatePosition {
  const {
    currentScrollTop, targetOffsetTop, targetHeight,
    containerHeight, scrollHeight, paddingTop, composerHeight,
  } = input
  const mode = input.mode ?? 'center'
  const visibleTop = Math.max(0, paddingTop)
  const visibleBottom = Math.max(visibleTop, containerHeight - Math.max(0, composerHeight))
  const visibleHeight = Math.max(0, visibleBottom - visibleTop)
  const maxScroll = Math.max(0, scrollHeight - containerHeight)
  const shouldCenter = mode === 'center'
    && targetHeight > 0
    && targetHeight <= visibleHeight * LOCATE_LONG_RATIO
  const desiredTop = shouldCenter
    ? visibleTop + Math.max(0, (visibleHeight - targetHeight) / 2)
    : visibleTop + LOCATE_TOP_GAP
  const contentTop = currentScrollTop + targetOffsetTop
  const scrollTop = Math.min(maxScroll, Math.max(0, contentTop - desiredTop))
  return { scrollTop, targetTop: contentTop - scrollTop, centered: shouldCenter }
}

/** 定位到达判定的输入：时间与距离，均由调用方按帧读取。 */
export interface LocateArrivalInput {
  /** 从开始等待定位到现在的时长（毫秒） */
  elapsedMs: number
  /** 距上一次滚动位置明显变化以来的时长（毫秒） */
  sinceMoveMs: number
  /** 当前滚动位置与目标滚动位置的距离（像素） */
  distance: number
  /** 距目标不超过该像素数视为到达，默认 2 */
  tolerance?: number
  /** 超过该时长仍未到达视为结束，默认 1500 */
  maxMs?: number
  /** 连续多久没有移动视为滚动已停，默认 180 */
  stallMs?: number
  /** 启动宽限：平滑滚动开始前允许的静默时长，默认 180 */
  startGraceMs?: number
}

/**
 * 判断一次定位是否已经结束：到达目标、超时，或滚动在启动宽限之后停住。
 *
 * 平滑滚动被用户滚轮打断时不会到达目标，停住后仍算结束，让高亮切换到选中结果，
 * 而不是一直停在旧结果上。
 */
export function isLocateSettled(input: LocateArrivalInput): boolean {
  const tolerance = input.tolerance ?? 2
  const maxMs = input.maxMs ?? 1500
  const stallMs = input.stallMs ?? 180
  const startGraceMs = input.startGraceMs ?? 180
  if (input.distance <= tolerance) return true
  if (input.elapsedMs >= maxMs) return true
  return input.elapsedMs >= startGraceMs && input.sinceMoveMs >= stallMs
}
