// SPDX-License-Identifier: MIT
/**
 * 面板：一份只读快照，两个出口——JSON（诊断/脚本）与 HTML（人看）。
 *
 * 面板不承担配置：令牌、落点、记忆模式都在插件配置里改，改完重启。
 * 可写动作（撤销、重连）等平台侧接口就绪后再接，这里不造按钮。
 */
import type { PerchSnapshot } from './types.ts'

export interface StatusPayload {
  plugin: string
  tokenConfigured: boolean
  presetId: string
  landing: string
  memory: string
  snapshot: PerchSnapshot
  /** 本次写操作需要用户知道的事项（例如单会话记忆插件不随会话迁移）。 */
  warnings?: string[]
}

/** 诊断端点的 JSON。令牌永不回显：只报「有没有配」。 */
export function statusPayload(
  plugin: string,
  snapshot: PerchSnapshot,
  extras: { tokenConfigured: boolean; presetId: string },
  warnings: readonly string[] = [],
): StatusPayload {
  return {
    plugin,
    tokenConfigured: extras.tokenConfigured,
    presetId: extras.presetId,
    landing: snapshot.landing,
    memory: snapshot.memory,
    snapshot,
    ...(warnings.length === 0 ? {} : { warnings: [...warnings] }),
  }
}

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function escapeOrDash(value: string | undefined): string {
  return value === undefined ? '—' : escapeHtml(value)
}

/** 人看的一页：一只 AI 一张表，下面是它的帧。 */
export function renderPanelHtml(snapshot: PerchSnapshot): string {
  const rows = snapshot.frames.map((frame) => [
    '      <tr>',
    '        <td><code>' + escapeHtml(frame.ref) + '</code></td>',
    '        <td>' + escapeHtml(frame.frameType) + '</td>',
    '        <td>' + escapeHtml(frame.status) + '</td>',
    '        <td>' + (frame.lastSeq ?? '—') + '</td>',
    '        <td>' + escapeOrDash(frame.error) + '</td>',
    '      </tr>',
  ].join('\n')).join('\n')
  const frameRows = rows.length === 0
    ? '      <tr><td colspan="5">还没有帧（等第一条事件）</td></tr>'
    : rows

  const identity = snapshot.endpointId === undefined
    ? '未知（等首条事件）'
    : 'endpoint_id=' + snapshot.endpointId + ' · agent_id=' + (snapshot.agentId ?? '?')

  const status = snapshot.starting ? '启动中' : '运行中'
  const error = snapshot.lastError ?? snapshot.startError

  return [
    '<!doctype html>',
    '<html lang="zh-CN">',
    '<head>',
    '<meta charset="utf-8">',
    '<title>栖木 · Copree 驻外</title>',
    '<style>',
    '  body { font: 14px/1.6 system-ui, sans-serif; margin: 2rem auto; max-width: 960px; padding: 0 1rem; color: #222; }',
    '  h1 { font-size: 1.3rem; margin-bottom: .25rem; }',
    '  h2 { font-size: 1.05rem; margin-top: 2rem; }',
    '  .muted { color: #666; }',
    '  table { border-collapse: collapse; width: 100%; margin: 1rem 0; }',
    '  th, td { text-align: left; padding: .4rem .6rem; border-bottom: 1px solid #e5e5e5; vertical-align: top; }',
    '  th { font-weight: 600; color: #444; }',
    '  .error { color: #b00020; }',
    '  code { background: #f5f5f5; padding: .1rem .3rem; border-radius: 3px; }',
    '</style>',
    '</head>',
    '<body>',
    '<h1>栖木 · Copree 驻外</h1>',
    '<p class="muted">' + escapeHtml(identity) + '</p>',
    '<table>',
    '  <tbody>',
    '    <tr><th>状态</th><td>' + status + '</td></tr>',
    '    <tr><th>落点</th><td>' + escapeHtml(snapshot.landing) + '</td></tr>',
    '    <tr><th>记忆</th><td>' + escapeHtml(snapshot.memory) + '</td></tr>',
    '    <tr><th>游标</th><td>' + snapshot.cursor + '</td></tr>',
    '    <tr><th>工作区</th><td><code>' + escapeOrDash(snapshot.workspacePath) + '</code></td></tr>',
    '    <tr><th>响铃</th><td>' + escapeHtml(snapshot.ring) + '</td></tr>',
    '    <tr><th>已处理</th><td>' + snapshot.eventsProcessed + '</td></tr>',
    '    <tr><th>最近事件</th><td>' + escapeOrDash(snapshot.lastEvent) + '</td></tr>',
    '    <tr><th>错误</th><td class="error">' + escapeOrDash(error) + '</td></tr>',
    '  </tbody>',
    '</table>',
    '<h2>帧</h2>',
    '<table>',
    '  <thead><tr><th>帧</th><th>类型</th><th>状态</th><th>最近事件</th><th>错误</th></tr></thead>',
    '  <tbody>',
    frameRows,
    '  </tbody>',
    '</table>',
    '</body>',
    '</html>',
  ].join('\n')
}
