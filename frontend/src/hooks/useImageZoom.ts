import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'

/** 缩放的上下限，也是按钮禁用与滑块边界的判据 */
export const ZOOM_MIN = 0.25
export const ZOOM_MAX = 10
/** 按钮每挡的倍率：0.25 到 10 倍跨 40 倍，逐挡增减需要点击数十次 */
const ZOOM_STEP = 1.25
/** 滑块刻度取等比：线性刻度会把 100% 挤在轨道左端一小段内 */
const ZOOM_SPAN = Math.log(ZOOM_MAX / ZOOM_MIN)
/** 滚轮一格的倍率：deltaY 为像素量级，取指数缩放以保持每格等速 */
const WHEEL_RATE = 1.0015
/** 双指手势的量化精度：缩放保留三位小数，旋转保留一位小数，避免浮点误差触发重渲染 */
const SCALE_PRECISION = 1000
const ROTATION_PRECISION = 10

const clampZoom = (scale: number) => Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, scale))
const roundTo = (value: number, precision: number) => Math.round(value * precision) / precision
const normalizeRotation = (deg: number) => ((deg % 360) + 360) % 360

/** 倍率 → 滑块位置 0~1。滑块渲染与指针换算必须共用它，否则松手瞬间滑块会跳 */
export const zoomToPct = (scale: number) => Math.log(clampZoom(scale) / ZOOM_MIN) / ZOOM_SPAN
const pctToZoom = (pct: number) => ZOOM_MIN * Math.exp(pct * ZOOM_SPAN)

/** 图片内归一化坐标（左上角为 0,0，右下角为 1,1）与该点在容器视口中的目标位置 */
interface ViewAnchor {
  u: number
  v: number
  x: number
  y: number
}

/** 双指手势的基准。缩放按两指距离相对起点的比例计算，旋转按相邻两帧的角度差累加。 */
interface PinchState {
  ids: [number, number]
  distance: number
  scale0: number
  lastScale: number
  rotationRaw: number
  lastRotation: number
  lastAngle: number
  lastMid: { x: number; y: number }
  anchor: { u: number; v: number } | null
}

/**
 * 图片预览的缩放、旋转与平移。
 *
 * 布局使用真实尺寸：100% 等于等比缩进容器的尺寸（小图保持原样）。
 * 旋转后的图片位于一层按外接矩形定尺寸的容器中，该容器仍是可滚动区域；
 * 放大、旋转与拖动平移共用同一套滚动几何，不依赖 transform 生成可滚动区域。
 *
 * 倍率与旋转角是仅有的视图状态：按钮、滑块、滚轮、单指拖动与双指手势只修改这两项，
 * 百分比、滑块位置、图片尺寸与外接矩形由它们推出。
 */
export function useImageZoom() {
  const boxRef = useRef<HTMLDivElement | null>(null)
  const imgRef = useRef<HTMLImageElement | null>(null)
  const trackRef = useRef<HTMLDivElement | null>(null)
  const observerRef = useRef<ResizeObserver | null>(null)
  const [scale, setScale] = useState(1)
  const [rotation, setRotation] = useState(0)
  const [fit, setFit] = useState({ w: 0, h: 0 })

  // 事件回调读取最近一次渲染的值；渲染提交后 DOM 与这些值一致
  const latest = useRef({ scale, rotation, fit })
  latest.current = { scale, rotation, fit }

  // 没有固有尺寸的图片（SVG 只有 viewBox）没有 naturalWidth，只量一次渲染尺寸作为基准。
  // 之后会写入显式宽高，再次测量得到的是缩放后的尺寸。
  const baseSize = useRef({ w: 0, h: 0 })

  /** 缩放或旋转前记下指针位置的图像点，状态提交后在 layout effect 中把该点放回目标位置 */
  const anchorRef = useRef<ViewAnchor | null>(null)

  /** 量 100% 时的布局尺寸：原图等比缩进容器，小图不放大 */
  const measure = useCallback(() => {
    const box = boxRef.current
    const img = imgRef.current
    if (!box || !img) return
    let w = img.naturalWidth
    let h = img.naturalHeight
    if (!w || !h) {
      if (!baseSize.current.w || !baseSize.current.h) {
        baseSize.current = { w: img.offsetWidth, h: img.offsetHeight }
      }
      w = baseSize.current.w
      h = baseSize.current.h
    }
    if (!w || !h) return
    // 用 offsetWidth/offsetHeight 而不是 clientWidth/clientHeight：滚动条出现时 client 尺寸变小，
    // 以它为准会在「放大 → 出现滚动条 → 基准缩水 → 图片缩小」之间循环。
    const ratio = Math.min(1, box.offsetWidth / w, box.offsetHeight / h)
    anchorRef.current = null
    setFit((prev) => {
      const next = { w: w * ratio, h: h * ratio }
      return prev.w === next.w && prev.h === next.h ? prev : next
    })
  }, [])

  /** 客户端坐标 → 图片内归一化坐标；fit 未量出时返回 null */
  const imagePointFromClient = useCallback((clientX: number, clientY: number): ViewAnchor | null => {
    const box = boxRef.current
    const img = imgRef.current
    const { scale: s, rotation: r, fit: f } = latest.current
    if (!box || !img || !f.w || !f.h || s <= 0) return null
    const imgRect = img.getBoundingClientRect()
    const centerX = imgRect.left + imgRect.width / 2
    const centerY = imgRect.top + imgRect.height / 2
    const rad = (r * Math.PI) / 180
    const dx = clientX - centerX
    const dy = clientY - centerY
    const lx = dx * Math.cos(rad) + dy * Math.sin(rad)
    const ly = -dx * Math.sin(rad) + dy * Math.cos(rad)
    const boxRect = box.getBoundingClientRect()
    return {
      u: lx / (f.w * s) + 0.5,
      v: ly / (f.h * s) + 0.5,
      x: clientX - boxRect.left,
      y: clientY - boxRect.top,
    }
  }, [])

  // 滚轮直接缩放，无需按 Ctrl。React 的 wheel 监听为 passive，无法通过 preventDefault 阻止默认行为，
  // 因此改为原生绑定；绑定依赖容器挂载，放在 ref 回调中而不是 effect 中。
  const onWheel = useCallback((e: WheelEvent) => {
    e.preventDefault()
    const dy = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY
    anchorRef.current = imagePointFromClient(e.clientX, e.clientY)
    setScale((s) => clampZoom(s * Math.pow(WHEEL_RATE, -dy)))
  }, [imagePointFromClient])

  // 手势状态：pointers 记录当前按下的指针；单指拖动滚动容器，双指缩放与旋转
  const pointersRef = useRef(new Map<number, { x: number; y: number }>())
  const panRef = useRef<{ x: number; y: number; left: number; top: number } | null>(null)
  const pinchRef = useRef<PinchState | null>(null)
  const [panning, setPanning] = useState(false)

  const startPinch = useCallback(() => {
    const box = boxRef.current
    const entries = Array.from(pointersRef.current.entries())
    const first = entries[0]
    const second = entries[1]
    if (!box || !first || !second) return
    const [idA, a] = first
    const [idB, b] = second
    const mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }
    const anchor = imagePointFromClient(mid.x, mid.y)
    const scaleNow = latest.current.scale
    const rotationNow = normalizeRotation(roundTo(latest.current.rotation, ROTATION_PRECISION))
    pinchRef.current = {
      ids: [idA, idB],
      distance: Math.max(Math.hypot(b.x - a.x, b.y - a.y), 1),
      scale0: scaleNow,
      lastScale: roundTo(scaleNow, SCALE_PRECISION),
      rotationRaw: normalizeRotation(latest.current.rotation),
      lastRotation: rotationNow,
      lastAngle: Math.atan2(b.y - a.y, b.x - a.x),
      lastMid: mid,
      anchor: anchor ? { u: anchor.u, v: anchor.v } : null,
    }
    panRef.current = null
  }, [imagePointFromClient])

  // 使用 ref 回调而非 RefObject：容器随 loading 与图片分支条件渲染，观察者与滚轮监听需要随容器重新绑定
  const containerRef = useCallback((node: HTMLDivElement | null) => {
    observerRef.current?.disconnect()
    observerRef.current = null
    boxRef.current?.removeEventListener('wheel', onWheel)
    boxRef.current = node
    pointersRef.current.clear()
    panRef.current = null
    pinchRef.current = null
    setPanning(false)
    if (!node) return
    const observer = new ResizeObserver(measure)
    observer.observe(node)
    observerRef.current = observer
    node.addEventListener('wheel', onWheel, { passive: false })
    measure()
  }, [measure, onWheel])

  useEffect(() => () => {
    observerRef.current?.disconnect()
    boxRef.current?.removeEventListener('wheel', onWheel)
  }, [onWheel])

  /** 以容器视口中心为锚点缩放：中心处的图像点保持不动 */
  const zoomBy = useCallback((factor: number) => {
    const box = boxRef.current
    if (box) {
      const rect = box.getBoundingClientRect()
      anchorRef.current = imagePointFromClient(rect.left + rect.width / 2, rect.top + rect.height / 2)
    }
    setScale((s) => clampZoom(s * factor))
  }, [imagePointFromClient])
  const zoomIn = useCallback(() => zoomBy(ZOOM_STEP), [zoomBy])
  const zoomOut = useCallback(() => zoomBy(1 / ZOOM_STEP), [zoomBy])

  /** 按给定角度旋转（按钮步进为 90°）：以容器视口中心为锚点，旋转后该点仍在视口中心 */
  const rotateBy = useCallback((delta: number) => {
    const box = boxRef.current
    if (box) {
      const rect = box.getBoundingClientRect()
      anchorRef.current = imagePointFromClient(rect.left + rect.width / 2, rect.top + rect.height / 2)
    }
    setRotation((r) => normalizeRotation(roundTo(r + delta, ROTATION_PRECISION)))
  }, [imagePointFromClient])

  const reset = useCallback(() => {
    anchorRef.current = null
    const box = boxRef.current
    setScale(1)
    setRotation(0)
    // 复位后图片恢复 100% 且不旋转，滚动位置归零；等布局提交后再设置滚动位置
    requestAnimationFrame(() => {
      if (!box) return
      box.scrollLeft = 0
      box.scrollTop = 0
    })
  }, [])

  // 单指拖动：鼠标、触摸与触控笔共用一条指针路径；双指按下时交给捏合与旋转手势
  const onPanDown = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    const box = boxRef.current
    if (!box) return
    if (e.pointerType === 'mouse' && e.button !== 0) return
    e.preventDefault()
    pointersRef.current.set(e.pointerId, { x: e.clientX, y: e.clientY })
    try {
      e.currentTarget.setPointerCapture(e.pointerId)
    } catch {
      // 浏览器不支持指针捕获时仍可接收容器内的移动事件
    }
    const count = pointersRef.current.size
    if (count === 1) {
      panRef.current = { x: e.clientX, y: e.clientY, left: box.scrollLeft, top: box.scrollTop }
    } else if (count === 2) {
      startPinch()
    }
    setPanning(true)
  }, [startPinch])

  const onPanMove = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    const box = boxRef.current
    const pointers = pointersRef.current
    const pt = pointers.get(e.pointerId)
    if (!box || !pt) return
    pt.x = e.clientX
    pt.y = e.clientY

    const pinch = pinchRef.current
    if (pinch) {
      if (e.pointerId !== pinch.ids[0] && e.pointerId !== pinch.ids[1]) return
      const a = pointers.get(pinch.ids[0])
      const b = pointers.get(pinch.ids[1])
      if (!a || !b) return
      const dx = b.x - a.x
      const dy = b.y - a.y
      const distance = Math.max(Math.hypot(dx, dy), 1)
      const angle = Math.atan2(dy, dx)
      let deltaAngle = angle - pinch.lastAngle
      while (deltaAngle > Math.PI) deltaAngle -= Math.PI * 2
      while (deltaAngle < -Math.PI) deltaAngle += Math.PI * 2
      pinch.lastAngle = angle
      pinch.rotationRaw = normalizeRotation(pinch.rotationRaw + (deltaAngle * 180) / Math.PI)

      const nextScale = roundTo(clampZoom(pinch.scale0 * (distance / pinch.distance)), SCALE_PRECISION)
      const nextRotation = normalizeRotation(roundTo(pinch.rotationRaw, ROTATION_PRECISION))
      const mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }
      const changed = nextScale !== pinch.lastScale || nextRotation !== pinch.lastRotation
      if (changed) {
        pinch.lastScale = nextScale
        pinch.lastRotation = nextRotation
        if (pinch.anchor) {
          const boxRect = box.getBoundingClientRect()
          anchorRef.current = {
            u: pinch.anchor.u,
            v: pinch.anchor.v,
            x: mid.x - boxRect.left,
            y: mid.y - boxRect.top,
          }
        } else {
          anchorRef.current = null
        }
        setScale(nextScale)
        setRotation(nextRotation)
      } else {
        // 视图未变时，两指中点移动等价于容器滚动
        box.scrollLeft -= mid.x - pinch.lastMid.x
        box.scrollTop -= mid.y - pinch.lastMid.y
      }
      pinch.lastMid = mid
      return
    }

    const pan = panRef.current
    if (!pan || pointers.size !== 1) return
    box.scrollLeft = pan.left - (e.clientX - pan.x)
    box.scrollTop = pan.top - (e.clientY - pan.y)
  }, [])

  const onPanUp = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    const pointers = pointersRef.current
    if (!pointers.has(e.pointerId)) return
    pointers.delete(e.pointerId)
    try {
      if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId)
    } catch {
      // 捕获已由浏览器释放
    }
    const box = boxRef.current
    const pinch = pinchRef.current
    if (pinch && (pinch.ids[0] === e.pointerId || pinch.ids[1] === e.pointerId)) {
      pinchRef.current = null
    }
    if (pointers.size >= 2) {
      if (!pinchRef.current) startPinch()
      panRef.current = null
      setPanning(true)
    } else if (pointers.size === 1 && box) {
      pinchRef.current = null
      const remaining = Array.from(pointers.values())[0]
      if (remaining) {
        panRef.current = { x: remaining.x, y: remaining.y, left: box.scrollLeft, top: box.scrollTop }
      }
      setPanning(true)
    } else {
      pinchRef.current = null
      panRef.current = null
      setPanning(false)
    }
  }, [startPinch])

  // 尺寸与旋转提交后再设置滚动位置：外接矩形变化后，可滚动范围随之变化
  useLayoutEffect(() => {
    const a = anchorRef.current
    anchorRef.current = null
    const box = boxRef.current
    const img = imgRef.current
    if (!a || !box || !img || !fit.w || !fit.h) return
    const imgRect = img.getBoundingClientRect()
    const centerX = imgRect.left + imgRect.width / 2
    const centerY = imgRect.top + imgRect.height / 2
    const rad = (rotation * Math.PI) / 180
    const lx = (a.u - 0.5) * fit.w * scale
    const ly = (a.v - 0.5) * fit.h * scale
    const dx = lx * Math.cos(rad) - ly * Math.sin(rad)
    const dy = lx * Math.sin(rad) + ly * Math.cos(rad)
    const boxRect = box.getBoundingClientRect()
    box.scrollLeft += centerX + dx - (boxRect.left + a.x)
    box.scrollTop += centerY + dy - (boxRect.top + a.y)
  }, [scale, rotation, fit])

  /** 指针横坐标 → 倍率 */
  const zoomAt = useCallback((clientX: number) => {
    const track = trackRef.current
    if (!track) return null
    const rect = track.getBoundingClientRect()
    return pctToZoom(Math.max(0, Math.min(1, (clientX - rect.left) / rect.width)))
  }, [])

  // 指针捕获：鼠标、手指与触控笔共用一条路径；指针滑出轨道后仍持续响应，松手不会漏到 document
  const sliderRef = useCallback((node: HTMLDivElement | null) => { trackRef.current = node }, [])
  const onSliderDown = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    const next = zoomAt(e.clientX)
    if (next === null) return
    e.preventDefault()
    e.currentTarget.setPointerCapture(e.pointerId)
    setScale(next)
  }, [zoomAt])
  const onSliderMove = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    if (!e.currentTarget.hasPointerCapture(e.pointerId)) return
    const next = zoomAt(e.clientX)
    if (next !== null) setScale(next)
  }, [zoomAt])
  const onSliderUp = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId)
  }, [])

  // 旋转后的外接矩形尺寸：图片按自身宽高绕中心旋转，外接矩形决定滚动区域
  const absCos = Math.abs(Math.cos((rotation * Math.PI) / 180))
  const absSin = Math.abs(Math.sin((rotation * Math.PI) / 180))
  const scaledW = fit.w * scale
  const scaledH = fit.h * scale
  const frameStyle: React.CSSProperties | undefined = fit.w
    ? {
        width: `${roundTo(scaledW * absCos + scaledH * absSin, 100)}px`,
        height: `${roundTo(scaledW * absSin + scaledH * absCos, 100)}px`,
      }
    : undefined

  // 图片绝对定位在占位容器中心并绕中心旋转；max-width/height 必须显式写 none：
  // Tailwind 为 img 预置 max-width:100%，不覆盖时放大只在垂直方向生效
  const imgStyle: React.CSSProperties = fit.w
    ? {
        width: `${scaledW}px`,
        height: `${scaledH}px`,
        maxWidth: 'none',
        maxHeight: 'none',
        position: 'absolute',
        left: '50%',
        top: '50%',
        transform: `translate(-50%, -50%) rotate(${rotation}deg)`,
        transformOrigin: 'center',
      }
    : {
        maxWidth: 'none',
        maxHeight: 'none',
        position: 'absolute',
        left: '50%',
        top: '50%',
        transform: `translate(-50%, -50%) rotate(${rotation}deg)`,
        transformOrigin: 'center',
      }

  return {
    scale,
    rotation,
    pct: zoomToPct(scale),
    zoomIn,
    zoomOut,
    rotateBy,
    reset,
    containerRef,
    imgRef,
    onImgLoad: measure,
    frameStyle,
    imgStyle,
    sliderRef,
    onSliderDown,
    onSliderMove,
    onSliderUp,
    panning,
    onPanDown,
    onPanMove,
    onPanUp,
  }
}