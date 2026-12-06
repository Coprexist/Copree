// SPDX-License-Identifier: MIT
/**
 * 样式注入 —— 与官方客户端插件同一套约定（DSH 里 62 个官方包都这么写，
 * 见 @deepseek-ai/dsh-client-ui-action-cards/lib/client.js 的注入片段）。
 *
 *   if (document.querySelector('style[data-plugin-css=' + JSON.stringify(tagId) + ']') === null) {
 *     const tag = document.createElement('style')
 *     tag.dataset.plugin = '<包名>'
 *     tag.dataset.pluginCss = tagId
 *     tag.textContent = css
 *     document.head.appendChild(tag)
 *   }
 *
 * 为什么按 data-plugin-css 去重而不是 DOM id：宿主与插件都可能重挂同一个组件，
 * 选择器只认「这份 CSS 是谁的」，与页面里有没有同 id 元素无关；出问题时也能从
 * DevTools 一眼看出这份样式归哪个插件。
 */

const PLUGIN_ID = 'dsh-copree-perch'

export function injectStyles(tagId: string, css: string): void {
  if (typeof document === 'undefined') return
  const selector = 'style[data-plugin-css=' + JSON.stringify(tagId) + ']'
  if (document.querySelector(selector) !== null) return
  const tag = document.createElement('style')
  tag.dataset.plugin = PLUGIN_ID
  tag.dataset.pluginCss = tagId
  tag.textContent = css
  document.head.appendChild(tag)
}
