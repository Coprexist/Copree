/**
 * voiceCall 命名空间：实时语音通话（私聊页的通话入口与通话面板）。
 *
 * 关闭码文案与前端 utils/realtimeVoice.ts 的 closeCodeKey 一一对应：
 * 后端每个关闭码都有自己的含义，界面只按码取这一份文案，不去解析 reason 字符串。
 */

import type { TranslationDict } from '../types'

export const voiceCallZh: TranslationDict = {
  'entry': '语音通话',
  'entryHint': '与这个 AI 直接说话',
  'title': '语音通话',
  'connecting': '正在接通…',
  'listening': '正在听你说…',
  'hangUp': '挂断',
  'hint': '直接说话即可，说完稍等对方回应；点「挂断」结束通话。',
  'ended': '通话已结束（{seconds} 秒）',
  'you': '你',
  'assistant': '对方',
  'unsupported': '当前环境不能使用麦克风：需要 HTTPS 或 localhost，并允许麦克风权限。',
  'notReady': '这个 AI 暂时不能通话',
  'closeUnauthorized': '登录已失效，请重新登录后再试。',
  'closeDisabled': '这个部署没有开启实时语音。',
  'closeAgentMissing': '这个 AI 不存在或已被删除。',
  'closeNotConfigured': '这个 AI 还没有可用的实时语音配置。',
  'closeUpstream': '连不上语音服务，请稍后再试。',
  'closeUnknown': '连接中断了，请重试。',
  'microphoneDenied': '没有拿到麦克风权限。请在浏览器地址栏允许麦克风后重试。',
  'networkError': '网络中断了，请重试。',
}

export const voiceCallEn: TranslationDict = {
  'entry': 'Voice call',
  'entryHint': 'Talk to this AI directly',
  'title': 'Voice call',
  'connecting': 'Connecting…',
  'listening': 'Listening…',
  'hangUp': 'Hang up',
  'hint': 'Just speak; pause when you finish. Select Hang up to end the call.',
  'ended': 'Call ended ({seconds}s)',
  'you': 'You',
  'assistant': 'Them',
  'unsupported': 'This environment cannot use the microphone: HTTPS or localhost is required, along with microphone permission.',
  'notReady': 'This AI cannot take calls right now',
  'closeUnauthorized': 'Your session has expired. Sign in again and retry.',
  'closeDisabled': 'Realtime voice is not enabled on this deployment.',
  'closeAgentMissing': 'This AI does not exist or has been deleted.',
  'closeNotConfigured': 'This AI has no usable realtime voice configuration yet.',
  'closeUpstream': 'Could not reach the voice service. Try again later.',
  'closeUnknown': 'The connection was interrupted. Try again.',
  'microphoneDenied': 'Microphone permission was not granted. Allow it in your browser and retry.',
  'networkError': 'The network was interrupted. Try again.',
}

export const voiceCallJa: TranslationDict = {
  'entry': '音声通話',
  'entryHint': 'この AI と音声で話す',
  'title': '音声通話',
  'connecting': '接続中…',
  'listening': '聞き取り中…',
  'hangUp': '切断',
  'hint': 'そのまま話してください。話し終えたら少し待つと相手が応答します。終えるときは「切断」を選びます。',
  'ended': '通話を終了しました（{seconds} 秒）',
  'you': 'あなた',
  'assistant': '相手',
  'unsupported': 'この環境ではマイクを使えません：HTTPS または localhost と、マイクの許可が必要です。',
  'notReady': 'この AI は現在通話できません',
  'closeUnauthorized': 'ログインの有効期限が切れました。再ログインしてからやり直してください。',
  'closeDisabled': 'この配備では音声通話が有効になっていません。',
  'closeAgentMissing': 'この AI は存在しないか、削除されています。',
  'closeNotConfigured': 'この AI には利用できる音声通話の設定がまだありません。',
  'closeUpstream': '音声サービスに接続できませんでした。しばらくしてからやり直してください。',
  'closeUnknown': '接続が中断されました。やり直してください。',
  'microphoneDenied': 'マイクの許可が得られませんでした。ブラウザで許可してからやり直してください。',
  'networkError': 'ネットワークが中断されました。やり直してください。',
}
