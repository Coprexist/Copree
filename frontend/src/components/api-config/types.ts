/** 用户 API 配置的三种数据：协议（怎么请求）、厂商（发给谁）与配置档（这套叫什么、用哪把 Key） */

export type ApiKind = 'llm' | 'voice' | 'realtime'

export interface ModelOption {
  value: string
  label: string
}

/** 接入协议分支：请求怎么发（端点、鉴权、消息形状）。由后端注册表提供，前端只读。
 *  结构分两层：协议族（family）写接口形状与请求策略的共性，协议分支（branch）只写差异。 */
export interface ApiProtocol {
  key: string
  label: string
  summary: string
  family: string
  family_label: string
  family_summary: string
  branch: string
  branch_label: string
}

export interface ApiProfile {
  id: number
  name: string
  has_key: boolean
  key_last4: string
  primary_model: string | null
  secondary_model: string | null
  is_default: boolean
  sort_order: number
  /** 绑着这条配置的 AI（反向索引；语义是「绑定」不是「正在生效」） */
  used_by?: { id: number; name: string }[]
  used_by_count?: number
}

export interface ApiProvider {
  id: number
  kind: ApiKind
  name: string
  preset_key: string | null
  /** 接入协议（protocols 注册表的 key）；老数据可能为空，保存时后端补该类别默认值 */
  protocol: string
  protocol_label: string
  protocol_family: string
  protocol_family_label: string
  protocol_branch: string
  protocol_branch_label: string
  base_url: string
  /** 通话端点（wss），仅实时语音 */
  ws_url: string
  /** 语音合成模型，仅语音条（openai-speech 的 model / Groq 的 Orpheus） */
  tts_model: string
  has_key: boolean
  key_last4: string
  options: ModelOption[]
  default_primary: string | null
  default_secondary: string | null
  thinking_supported: boolean
  system_layout: string
  /** 这一档是怎么来的：user|detected|preset|host；空 = 从未判定（界面显示「自动识别」） */
  system_layout_source?: string
  profiles: ApiProfile[]
}

/** 内置预设（接入时用的清单，不含任何 Key） */
export interface BuiltinPreset {
  key: string
  label: string
  protocol: string
  base_url: string
  ws_url?: string
  api_key_url: string
  kind: ApiKind
  chat_model?: string
  work_model?: string
  voice_id?: string
  tts_model?: string
  models?: ModelOption[]
  voices?: ModelOption[]
  thinking_supported: boolean
  system_layout: string
}

export const EMPTY_PROVIDER: Omit<ApiProvider, 'id'> = {
  kind: 'llm',
  name: '',
  preset_key: null,
  protocol: '',
  protocol_label: '',
  protocol_family: '',
  protocol_family_label: '',
  protocol_branch: '',
  protocol_branch_label: '',
  base_url: '',
  ws_url: '',
  tts_model: '',
  has_key: false,
  key_last4: '',
  options: [],
  default_primary: null,
  default_secondary: null,
  thinking_supported: false,
  system_layout: 'anywhere',
  profiles: [],
}
