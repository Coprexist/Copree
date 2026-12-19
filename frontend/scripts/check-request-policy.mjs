/**
 * 请求超时策略自测（纯函数 + 断言表，与 check-upload-progress.mjs 同一套做法）。
 *
 * 钉四件事：
 *   1. GET/HEAD 未指定时统一 15 秒超时；
 *   2. 写请求默认不设上限，避免误伤导入、生成、导出等长耗时操作；
 *   3. 显式 timeoutMs 优先，0 或负数表示关闭超时；
 *   4. 方法大小写与缺省方法都按同一规则解析。
 */
import { readFileSync } from 'node:fs'
import { transformSync } from 'esbuild'

const src = readFileSync(new URL('../src/api/requestPolicy.ts', import.meta.url), 'utf8')
const js = transformSync(src, { loader: 'ts', format: 'esm' }).code
const mod = await import('data:text/javascript;base64,' + Buffer.from(js).toString('base64'))
const { DEFAULT_READ_TIMEOUT_MS, resolveRequestTimeoutMs } = mod

let bad = 0
const check = (label, got, want) => {
  if (got !== want) {
    console.error(`✗ ${label}：得到 ${got}，期望 ${want}`)
    bad += 1
  }
}

check('默认读超时为 15 秒', DEFAULT_READ_TIMEOUT_MS, 15000)
check('GET 默认使用读超时', resolveRequestTimeoutMs('GET', undefined), 15000)
check('HEAD 默认使用读超时', resolveRequestTimeoutMs('HEAD', undefined), 15000)
check('方法大小写不敏感', resolveRequestTimeoutMs('get', undefined), 15000)
check('缺省方法按 GET 处理', resolveRequestTimeoutMs(undefined, undefined), 15000)
check('POST 默认不设上限', resolveRequestTimeoutMs('POST', undefined), 0)
check('PUT 默认不设上限', resolveRequestTimeoutMs('PUT', undefined), 0)
check('POST 可显式指定超时', resolveRequestTimeoutMs('POST', 30000), 30000)
check('显式超时覆盖默认值', resolveRequestTimeoutMs('GET', 5000), 5000)
check('0 表示关闭超时', resolveRequestTimeoutMs('GET', 0), 0)
check('负数按关闭处理', resolveRequestTimeoutMs('POST', -1), 0)
check('非有限值按关闭处理', resolveRequestTimeoutMs('GET', NaN), 0)

if (bad > 0) {
  console.error(`\n${bad} 项不符`)
  process.exit(1)
}
console.log('请求超时策略断言全部通过')
