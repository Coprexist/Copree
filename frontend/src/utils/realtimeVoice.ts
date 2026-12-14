/**
 * 实时语音的浏览器侧纯逻辑：帧编解码、采样率换算、关闭码映射。
 *
 * 单独一层的原因与后端 bridge.py 相同：协议形状只有一份定义，界面与网络各自折腾
 * 自己的那点事。这里不碰 WebSocket、不碰 AudioContext，所以能用断言表钉住
 * （scripts/check-realtime-voice.mjs）。
 */

/** 上行音频分片上限：与后端 MAX_AUDIO_BYTES 一致（16 kHz / 16-bit 单声道约 0.5 秒） */
export const MAX_UPLINK_AUDIO_BYTES = 32 * 1024

/** 上行采样率：两家实时语音都收 16 kHz PCM16LE */
export const PCM_SAMPLE_RATE = 16000

/** 一个上行分片的样本数：200 ms。太碎会让 WS 帧数量翻几倍，太整会拖慢打断 */
export const PCM_CHUNK_SAMPLES = 3200

/** 后端下行帧。字段都是可选的：按 type 取用，缺字段按空处理 */
export interface ServerFrame {
  type: string
  data?: string
  text?: string
  call_id?: string
  summary?: string
  seconds?: number
  detail?: string
  /** 下行音频采样率（Hz）；缺省按 16000 处理 */
  sample_rate?: number
}

export const FRAME_READY = 'ready'
export const FRAME_AUDIO = 'audio'
export const FRAME_TRANSCRIPT = 'transcript'
export const FRAME_USER_TRANSCRIPT = 'user_transcript'
export const FRAME_DELEGATION = 'delegation'
export const FRAME_USAGE = 'usage'
export const FRAME_CLOSED = 'closed'
export const FRAME_ERROR = 'error'

/** 上行一帧音频（PCM16 → Base64 的 JSON） */
export function audioFrame(pcm: Int16Array): string {
  const bytes = new Uint8Array(pcm.buffer, pcm.byteOffset, pcm.byteLength)
  return JSON.stringify({ type: 'audio', data: bytesToBase64(bytes) })
}

/** 上行一段文字 */
export function textFrame(text: string): string {
  return JSON.stringify({ type: 'text', text })
}

/** 上行挂断 */
export const HANGUP_FRAME = JSON.stringify({ type: 'hangup' })

/** 解析下行帧：脏帧返回 null，不用异常掐断一条正在进行的通话 */
export function parseServerFrame(raw: string): ServerFrame | null {
  let payload: unknown
  try {
    payload = JSON.parse(raw)
  } catch {
    return null
  }
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) return null
  const frame = payload as ServerFrame
  if (typeof frame.type !== 'string' || !frame.type) return null
  return frame
}

/** Float32（[-1, 1]）→ Int16；越界值先夹住，避免溢出成刺耳的噪声 */
export function floatToPcm16(input: Float32Array): Int16Array {
  const out = new Int16Array(input.length)
  for (let i = 0; i < input.length; i += 1) {
    const sample = input[i] < -1 ? -1 : input[i] > 1 ? 1 : input[i]
    out[i] = sample < 0 ? sample * 0x8000 : sample * 0x7fff
  }
  return out
}

/** Int16 → Float32，供播放队列喂 AudioBuffer */
export function pcm16ToFloat(input: Int16Array): Float32Array {
  const out = new Float32Array(input.length)
  for (let i = 0; i < input.length; i += 1) {
    out[i] = input[i] / 0x8000
  }
  return out
}

/**
 * 重采样到 16 kHz。
 *
 * 浏览器不保证按请求的采样率开 AudioContext（Safari 就常给 48 kHz），所以这一层必须有：
 * 直接按 48 kHz 推上去，对面听到的是 3 倍速。
 * 只降不升——输入已经低于 16 kHz 时原样返回，升采样不增加信息，只会让帧变大。
 */
export function resampleTo16k(input: Float32Array, inputRate: number): Float32Array {
  if (!Number.isFinite(inputRate) || inputRate <= 0 || inputRate === PCM_SAMPLE_RATE) {
    return input
  }
  if (inputRate < PCM_SAMPLE_RATE) return input
  const ratio = inputRate / PCM_SAMPLE_RATE
  const outLength = Math.floor(input.length / ratio)
  const out = new Float32Array(outLength)
  for (let i = 0; i < outLength; i += 1) {
    const start = Math.floor(i * ratio)
    const end = Math.min(input.length, Math.floor((i + 1) * ratio))
    let sum = 0
    for (let j = start; j < end; j += 1) sum += input[j]
    out[i] = end > start ? sum / (end - start) : input[start] || 0
  }
  return out
}

/** 字节 → Base64；分块拼接，避免大数组一次性 apply 把调用栈撑爆 */
export function bytesToBase64(bytes: Uint8Array): string {
  const CHUNK = 0x8000
  let binary = ''
  for (let i = 0; i < bytes.length; i += CHUNK) {
    binary += String.fromCharCode(...bytes.subarray(i, i + CHUNK))
  }
  return btoa(binary)
}

/** Base64 → 字节；脏数据返回空数组（一句话的音频坏了不该让整通电话结束） */
export function base64ToBytes(value: string): Uint8Array {
  if (!value) return new Uint8Array(0)
  try {
    const binary = atob(value)
    const out = new Uint8Array(binary.length)
    for (let i = 0; i < binary.length; i += 1) out[i] = binary.charCodeAt(i)
    return out
  } catch {
    return new Uint8Array(0)
  }
}

/** 下行音频 → Int16 样本 */
export function base64ToPcm16(value: string): Int16Array {
  const bytes = base64ToBytes(value)
  if (bytes.length < 2) return new Int16Array(0)
  // 复制一份保证 2 字节对齐：直接读 subarray 的 buffer 会在偏移为奇数时抛异常
  const aligned = bytes.byteLength % 2 === 0 ? bytes : bytes.slice(0, bytes.byteLength - 1)
  return new Int16Array(aligned.buffer, aligned.byteOffset, aligned.byteLength / 2)
}

/** 关闭码 → i18n key。未知码统一走「连接中断」，不把数字直接甩给用户 */
const CLOSE_CODE_KEYS: Record<number, string> = {
  4001: 'closeUnauthorized',
  4003: 'closeDisabled',
  4004: 'closeAgentMissing',
  4005: 'closeNotConfigured',
  4006: 'closeUpstream',
}

export function closeCodeKey(code: number): string {
  return CLOSE_CODE_KEYS[code] || 'closeUnknown'
}

/**
 * 错误后缀 → 完整的文案路径。
 *
 * 为什么不直接拼 'voiceCall:' + key：拼出来的字符串过不了 i18n 静态核验
 * （脚本只认写死的路径，认不出在运行时才拼出来的 key），而且没法 grep 到「这句文案在哪用」。
 * 这张表是唯一出口：新增错误后缀时，这里、文案字典与断言表三处一起补。
 */
const VOICE_MESSAGE_PATHS: Record<string, string> = {
  closeUnauthorized: 'voiceCall:closeUnauthorized',
  closeDisabled: 'voiceCall:closeDisabled',
  closeAgentMissing: 'voiceCall:closeAgentMissing',
  closeNotConfigured: 'voiceCall:closeNotConfigured',
  closeUpstream: 'voiceCall:closeUpstream',
  closeUnknown: 'voiceCall:closeUnknown',
  microphoneDenied: 'voiceCall:microphoneDenied',
  networkError: 'voiceCall:networkError',
}

export function messagePathForKey(key: string): string {
  return VOICE_MESSAGE_PATHS[key] || VOICE_MESSAGE_PATHS.closeUnknown
}

/** 运行环境能不能通话：安全上下文 + 采集 + 播放，三者缺一都不该给入口 */
export function voiceSupported(env: {
  isSecureContext: boolean
  hasGetUserMedia: boolean
  hasAudioContext: boolean
}): boolean {
  return env.isSecureContext && env.hasGetUserMedia && env.hasAudioContext
}

/** 不轮询底层环境，直接把当前窗口的结论给出来（组件里只调这一个） */
export function currentVoiceSupport(): boolean {
  if (typeof window === 'undefined') return false
  return voiceSupported({
    isSecureContext: Boolean(window.isSecureContext),
    hasGetUserMedia: Boolean(navigator.mediaDevices && navigator.mediaDevices.getUserMedia),
    hasAudioContext: Boolean(window.AudioContext),
  })
}
