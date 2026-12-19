/**
 * 外驻组件共用的数据类型。
 *
 * 管理接口、配置弹窗与 AI 详情页的外驻面板共用这一份字段定义，
 * 避免各页各自声明一份同名字段后逐渐对不齐。
 */

export type EndpointToolScope = 'all' | 'minimal' | 'none'

export interface ScopeGroup {
  id: number
  name: string
}

/** 管理接口返回的一条外驻记录，不含令牌明文与哈希。 */
export interface AgentEndpointRow {
  id: number
  name: string
  token_prefix: string
  scope_group_id: number | null
  scope_group_name?: string | null
  tool_scope: EndpointToolScope
  created_at: string | null
  last_seen_at: string | null
  revoked_at: string | null
  /** 响铃长连接是否在线；表示实时通道可用，不表示这只 AI 正在运行。 */
  online?: boolean
}

/** 创建外驻的响应：在记录字段之外只多一次令牌明文。 */
export interface AgentEndpointCreated extends AgentEndpointRow {
  token: string
}
