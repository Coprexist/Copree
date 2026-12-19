/**
 * 一次实时语音通话的生命周期：建连、采集、播放、收尾。
 *
 * 边界：这个 hook 只做「浏览器这一侧的事」。帧格式、采样率换算、关闭码文案都在
 * utils/realtimeVoice.ts 里（纯函数、可断言）；后端协议见 docs/dev/realtime_voice.md §11.4。
 *
 * 三件容易做错的事，都写在这里而不是留给调用方：
 * 1. 采集必须先降到 16 kHz：浏览器不保证按请求采样率开 AudioContext（Safari 常给 48 kHz）。
 * 2. 播放要排队：下行音频是一片片到的，每片顺序排在上片之后，否则声音会重叠或断。
 * 3. 收尾必须关掉麦克风轨道与两个 AudioContext：只关 WebSocket 的话，浏览器标签上的
 *    录音指示会一直亮着，用户以为还在通话。
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { getVoiceWsUrl } from '../utils/platform'
import { getAccessToken } from '../api/client'
import {
  FRAME_AUDIO, FRAME_CLOSED, FRAME_ERROR, FRAME_READY, FRAME_TRANSCRIPT,
  FRAME_USER_TRANSCRIPT, FRAME_USAGE, HANGUP_FRAME, PCM_CHUNK_SAMPLES,
  audioFrame, base64ToPcm16, closeCodeKey, floatToPcm16, parseServerFrame,
  pcm16ToFloat, resampleTo16k, textFrame,
} from '../utils/realtimeVoice'

export type VoiceCallStatus = 'idle' | 'connecting' | 'ready' | 'ended' | 'error'

export interface VoiceCallState {
  status: VoiceCallStatus
  /** voiceCall 命名空间里的文案 key；空串表示没有错误 */
  errorKey: string
  /** 后端给的一句话（如「连接语音服务失败」），有就显示，没有就只显示文案 */
  detail: string
  /** 本次通话已时长（秒），来自服务端上报 */
  seconds: number
  /** 模型当前这段话（增量拼接，断开后保留最后一句） */
  assistantText: string
  /** 刚识别出的用户这句话 */
  userText: string
}

const INITIAL_STATE: VoiceCallState = {
  status: 'idle',
  errorKey: '',
  detail: '',
  seconds: 0,
  assistantText: '',
  userText: '',
}

/** 采集用的 worklet：把每一块原始浮点样本原样抛回主线程，换算都在主线程做 */
const CAPTURE_WORKLET = [
  'class PcmCapture extends AudioWorkletProcessor {',
  '  process(inputs) {',
  '    const channel = inputs[0] && inputs[0][0]',
  '    if (channel && channel.length) this.port.postMessage(channel.slice(0))',
  '    return true',
  '  }',
  '}',
  "registerProcessor('pcm-capture', PcmCapture)",
].join('\n')

export function useRealtimeVoice(agentId: number | null) {
  const [state, setState] = useState<VoiceCallState>(INITIAL_STATE)

  const wsRef = useRef<WebSocket | null>(null)
  const captureCtxRef = useRef<AudioContext | null>(null)
  const playCtxRef = useRef<AudioContext | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const nodeRef = useRef<AudioWorkletNode | null>(null)
  const pendingRef = useRef<Int16Array>(new Int16Array(0))
  const nextStartRef = useRef(0)
  const sourcesRef = useRef<Set<AudioBufferSourceNode>>(new Set())
  const manualStopRef = useRef(false)
  const activeRef = useRef(false)

  const releaseAudio = useCallback(async () => {
    nodeRef.current?.disconnect()
    nodeRef.current = null
    streamRef.current?.getTracks().forEach((track) => track.stop())
    streamRef.current = null
    for (const source of sourcesRef.current) {
      try { source.stop() } catch { /* 已经停过：忽略 */ }
    }
    sourcesRef.current.clear()
    nextStartRef.current = 0
    pendingRef.current = new Int16Array(0)
    const captureCtx = captureCtxRef.current
    const playCtx = playCtxRef.current
    captureCtxRef.current = null
    playCtxRef.current = null
    if (captureCtx && captureCtx.state !== 'closed') await captureCtx.close()
    if (playCtx && playCtx.state !== 'closed') await playCtx.close()
  }, [])

  /** 收尾：只走一次。errorKey 为空表示正常结束 */
  const finish = useCallback((errorKey: string, detail = '') => {
    if (!activeRef.current) return
    activeRef.current = false
    manualStopRef.current = true
    const ws = wsRef.current
    wsRef.current = null
    if (ws && ws.readyState === WebSocket.OPEN) {
      try { ws.close() } catch { /* 对端可能已经先关 */ }
    }
    void releaseAudio()
    setState((prev) => ({
      ...prev,
      status: errorKey ? 'error' : 'ended',
      errorKey,
      detail,
    }))
  }, [releaseAudio])

  const sendChunk = useCallback((ws: WebSocket) => {
    while (pendingRef.current.length >= PCM_CHUNK_SAMPLES) {
      const chunk = pendingRef.current.slice(0, PCM_CHUNK_SAMPLES)
      pendingRef.current = pendingRef.current.slice(PCM_CHUNK_SAMPLES)
      if (ws.readyState === WebSocket.OPEN) ws.send(audioFrame(chunk))
    }
  }, [])

  /** 把一片下行 PCM 排进播放队列：每片接在上片之后，留 20 ms 余量避免爆音 */
  const enqueuePlayback = useCallback((base64: string, sampleRate?: number) => {
    const ctx = playCtxRef.current
    if (!ctx || !base64) return
    const pcm = base64ToPcm16(base64)
    if (!pcm.length) return
    // 下行采样率由协议事件声明；浏览器按 AudioBuffer 的采样率自动重采样到设备输出
    const rate = Number(sampleRate) > 0 ? Number(sampleRate) : 16000
    const buffer = ctx.createBuffer(1, pcm.length, rate)
    buffer.copyToChannel(pcm16ToFloat(pcm), 0)
    const source = ctx.createBufferSource()
    source.buffer = buffer
    source.connect(ctx.destination)
    const startAt = Math.max(ctx.currentTime + 0.02, nextStartRef.current)
    source.start(startAt)
    nextStartRef.current = startAt + buffer.duration
    sourcesRef.current.add(source)
    source.onended = () => { sourcesRef.current.delete(source) }
  }, [])

  /** 用户开口时清空还没播完的助手音频：否则会盖住对方刚说的那一句 */
  const interruptPlayback = useCallback(() => {
    for (const source of sourcesRef.current) {
      try { source.stop() } catch { /* 已结束 */ }
    }
    sourcesRef.current.clear()
    nextStartRef.current = 0
  }, [])

  const startCapture = useCallback(async (ws: WebSocket) => {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
    })
    streamRef.current = stream
    // 请求 16 kHz；浏览器若给别的采样率，下面按实际采样率重采样
    const ctx = new AudioContext({ sampleRate: 16000 })
    captureCtxRef.current = ctx
    const blob = new Blob([CAPTURE_WORKLET], { type: 'application/javascript' })
    const url = URL.createObjectURL(blob)
    try {
      await ctx.audioWorklet.addModule(url)
    } finally {
      URL.revokeObjectURL(url)
    }
    const node = new AudioWorkletNode(ctx, 'pcm-capture')
    nodeRef.current = node
    node.port.onmessage = (event: MessageEvent<Float32Array>) => {
      const block = resampleTo16k(event.data, ctx.sampleRate)
      const pcm = floatToPcm16(block)
      const merged = new Int16Array(pendingRef.current.length + pcm.length)
      merged.set(pendingRef.current, 0)
      merged.set(pcm, pendingRef.current.length)
      pendingRef.current = merged
      sendChunk(ws)
    }
    ctx.createMediaStreamSource(stream).connect(node)
    void ctx.resume()
  }, [sendChunk])

  /** ready 之后才开麦：先拿到会话，再对着它推流 */
  const beginCapture = useCallback(async () => {
    const ws = wsRef.current
    if (!ws || manualStopRef.current) return
    if (!playCtxRef.current) playCtxRef.current = new AudioContext()
    try {
      await startCapture(ws)
    } catch {
      finish('microphoneDenied')
    }
  }, [finish, startCapture])

  const handleFrame = useCallback((raw: string) => {
    const frame = parseServerFrame(raw)
    if (!frame) return
    if (frame.type === FRAME_READY) {
      setState((prev) => ({ ...prev, status: 'ready' }))
      void beginCapture()
      return
    }
    if (frame.type === FRAME_AUDIO) {
      enqueuePlayback(frame.data || '', frame.sample_rate)
      return
    }
    if (frame.type === FRAME_TRANSCRIPT) {
      setState((prev) => ({ ...prev, assistantText: prev.assistantText + (frame.text || '') }))
      return
    }
    if (frame.type === FRAME_USER_TRANSCRIPT) {
      setState((prev) => ({ ...prev, userText: prev.userText + (frame.text || '') }))
      interruptPlayback()
      return
    }
    if (frame.type === FRAME_USAGE) {
      setState((prev) => ({ ...prev, seconds: Number(frame.seconds) || prev.seconds }))
      return
    }
    if (frame.type === FRAME_CLOSED) {
      setState((prev) => ({ ...prev, seconds: Number(frame.seconds) || prev.seconds }))
      finish('')
      return
    }
    if (frame.type === FRAME_ERROR) {
      // 会话内错误（例如一帧音频非法）只提示，不结束通话
      setState((prev) => ({ ...prev, detail: frame.detail || '' }))
    }
  }, [beginCapture, enqueuePlayback, finish, interruptPlayback])

  const start = useCallback(() => {
    if (agentId === null || activeRef.current) return
    const token = getAccessToken()
    if (!token) {
      setState({ ...INITIAL_STATE, status: 'error', errorKey: 'closeUnauthorized' })
      return
    }
    manualStopRef.current = false
    activeRef.current = true
    setState({ ...INITIAL_STATE, status: 'connecting' })

    let ws: WebSocket
    try {
      ws = new WebSocket(getVoiceWsUrl(agentId, token))
    } catch {
      activeRef.current = false
      setState({ ...INITIAL_STATE, status: 'error', errorKey: 'networkError' })
      return
    }
    wsRef.current = ws
    ws.onmessage = (event: MessageEvent<string>) => {
      if (typeof event.data === 'string') handleFrame(event.data)
    }
    ws.onerror = () => {
      if (manualStopRef.current) return
      finish('networkError')
    }
    ws.onclose = (event: CloseEvent) => {
      if (manualStopRef.current) return
      // 4001/4003/4004/4005/4006 各有文案；1000 是正常收尾
      finish(event.code === 1000 ? '' : closeCodeKey(event.code))
    }
  }, [agentId, finish, handleFrame])

  const stop = useCallback(() => {
    const ws = wsRef.current
    if (ws && ws.readyState === WebSocket.OPEN) {
      try { ws.send(HANGUP_FRAME) } catch { /* 已经断开 */ }
    }
    finish('')
  }, [finish])

  const sendText = useCallback((text: string) => {
    const ws = wsRef.current
    const trimmed = text.trim()
    if (!ws || ws.readyState !== WebSocket.OPEN || !trimmed) return
    ws.send(textFrame(trimmed))
  }, [])

  useEffect(() => () => {
    manualStopRef.current = true
    activeRef.current = false
    const ws = wsRef.current
    if (ws && ws.readyState === WebSocket.OPEN) {
      try { ws.close() } catch { /* 忽略 */ }
    }
    wsRef.current = null
    void releaseAudio()
  }, [releaseAudio])

  return { ...state, start, stop, sendText }
}
