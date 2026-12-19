/**
 * 外驻纯逻辑：MCP 地址与生效外驻判定。
 *
 * 这两个规则同时被 AI 详情的外驻面板、外驻配置弹窗与访问令牌页使用。抽到这里，
 * 三处不再各自拼接地址或各自判断哪一条算生效。
 */

export interface EndpointActivityLike {
  revoked_at: string | null
}

/** 外驻的 MCP 地址：以站点 origin 为根，去掉末尾斜杠后拼接固定路径。 */
export function mcpEndpointUrl(origin: string): string {
  return origin.replace(/\/+$/, '') + '/agent-endpoint/mcp'
}

/** 第一条未撤销的外驻；没有则返回 null。 */
export function findActiveEndpoint<T extends EndpointActivityLike>(endpoints: readonly T[]): T | null {
  return endpoints.find((endpoint) => !endpoint.revoked_at) ?? null
}
