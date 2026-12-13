/**
 * 实时语音浏览器侧纯逻辑的自测（与 check-voice-bars.mjs 同一套做法：esbuild 转译 + 断言表）。
 *
 * 钉五件事，每一条都对应一个真出过或必然出现的坑：
 *   1. 采样率：48 kHz 的采集必须降到 16 kHz 再推——不降就是 3 倍速；8 kHz 不升采样。
 *   2. PCM16 换算：越界样本要夹住（溢出会变成刺耳噪声），正负极值不能被写成 0。
 *   3. 帧编码：音频帧是 Base64 的 JSON，解回来要与原样本一致；脏 Base64 不抛异常。
 *   4. 下行帧：脏 JSON / 数组 / 缺 type 一律 null——一条脏帧不该掐断通话。
 *   5. 关闭码：每个码有自己的文案 key，未知码走兜底。
 */
import { readFileSync } from 'node:fs'
import { transformSync } from 'esbuild'

const src = readFileSync(new URL('../src/utils/realtimeVoice.ts', import.meta.url), 'utf8')
const js = transformSync(src, { loader: 'ts', format: 'esm' }).code
const mod = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
const {
  MAX_UPLINK_AUDIO_BYTES, PCM_CHUNK_SAMPLES, PCM_SAMPLE_RATE,
  audioFrame, base64ToBytes, base64ToPcm16, bytesToBase64, closeCodeKey,
  floatToPcm16, messagePathForKey, parseServerFrame, pcm16ToFloat, resampleTo16k, voiceSupported,
} = mod

let bad = 0
function check(label, condition, detail) {
  if (!condition) {
    console.error('✗ ' + label + (detail ? '：' + detail : ''))
    bad += 1
  }
}

// 1. 重采样
const at48k = new Float32Array(480).fill(0.5)
const to16k = resampleTo16k(at48k, 48000)
check('48k→16k 样本数', to16k.length === 160, '得到 ' + to16k.length)
check('48k→16k 波形', Math.abs(to16k[0] - 0.5) < 1e-6, '得到 ' + to16k[0])
check('16k 原样返回', resampleTo16k(at48k, 16000) === at48k)
const at8k = new Float32Array(160).fill(0.25)
check('8k 不升采样', resampleTo16k(at8k, 8000) === at8k)
check('未知采样率原样返回', resampleTo16k(at8k, 0) === at8k)

// 2. PCM16 换算
const pcm = floatToPcm16(new Float32Array([0, 1, -1, 2, -2, 0.5]))
check('0 → 0', pcm[0] === 0)
check('1 → 32767', pcm[1] === 32767, '得到 ' + pcm[1])
check('-1 → -32768', pcm[2] === -32768, '得到 ' + pcm[2])
check('2 被夹到 32767', pcm[3] === 32767, '得到 ' + pcm[3])
check('-2 被夹到 -32768', pcm[4] === -32768, '得到 ' + pcm[4])
const back = pcm16ToFloat(pcm)
check('往返一致（0.5 精度内）', Math.abs(back[5] - 0.5) < 0.001, '得到 ' + back[5])

// 3. 帧编码
const samples = new Int16Array([1, -1, 32767, -32768])
const frame = JSON.parse(audioFrame(samples))
check('音频帧类型', frame.type === 'audio')
const decoded = base64ToPcm16(frame.data)
check('音频帧往返', decoded.length === 4 && decoded[2] === 32767 && decoded[3] === -32768,
  '得到 ' + Array.from(decoded).join(','))
check('Base64 往返', bytesToBase64(new Uint8Array([0, 1, 255])) === 'AAH/')
check('脏 Base64 返回空', base64ToBytes('@@@').length === 0)
check('奇数长度不抛', base64ToPcm16(bytesToBase64(new Uint8Array([1, 2, 3]))).length === 1)
check('分片字节数小于上限',
  PCM_CHUNK_SAMPLES * 2 < MAX_UPLINK_AUDIO_BYTES,
  PCM_CHUNK_SAMPLES * 2 + ' vs ' + MAX_UPLINK_AUDIO_BYTES)
check('分片时长 200ms', (PCM_CHUNK_SAMPLES / PCM_SAMPLE_RATE).toFixed(1) === '0.2')

// 4. 下行帧
check('正常帧', parseServerFrame('{"type":"ready"}').type === 'ready')
check('脏 JSON → null', parseServerFrame('not json') === null)
check('数组 → null', parseServerFrame('[1,2]') === null)
check('缺 type → null', parseServerFrame('{"data":"x"}') === null)
check('空字符串 → null', parseServerFrame('') === null)

// 5. 关闭码
for (const code of [4001, 4003, 4004, 4005, 4006]) {
  check('关闭码 ' + code + ' 有专属文案', closeCodeKey(code) !== 'closeUnknown')
}
check('未知码兜底', closeCodeKey(4999) === 'closeUnknown')
check('正常关闭兜底', closeCodeKey(1000) === 'closeUnknown')

// 5b. 文案路径必须是写死的完整路径：拼出来的 key 过不了 i18n 静态核验
for (const code of [4001, 4003, 4004, 4005, 4006, 4999]) {
  const path = messagePathForKey(closeCodeKey(code))
  check('关闭码 ' + code + ' 的文案路径', path.startsWith('voiceCall:'), '得到 ' + path)
}
check('未知错误兜底到 closeUnknown', messagePathForKey('nope') === 'voiceCall:closeUnknown')

// 6. 环境支持
const ok = { isSecureContext: true, hasGetUserMedia: true, hasAudioContext: true }
check('全都具备才支持', voiceSupported(ok))
check('非安全上下文不支持', !voiceSupported({ ...ok, isSecureContext: false }))
check('没有采集不支持', !voiceSupported({ ...ok, hasGetUserMedia: false }))
check('没有 AudioContext 不支持', !voiceSupported({ ...ok, hasAudioContext: false }))

if (bad) {
  console.error('\n实时语音纯逻辑：' + bad + ' 处不对')
  process.exit(1)
}
console.log('实时语音纯逻辑通过（重采样、PCM16、帧编解码、关闭码、环境判定）')
