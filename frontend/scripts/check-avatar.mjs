#!/usr/bin/env node
/**
 * 头像地址纯逻辑断言表。
 *
 * 钉住以下行为：
 *   1. 下载头像地址追加版本参数，旧的无版本缓存键不再命中；
 *   2. 候选地址顺序为「缩略图 → 带重试参数的缩略图 → 带重试参数的原图」，候选不重复；
 *   3. GIF 保持原图，不追加 thumb 参数；
 *   4. 非下载头像地址与空地址原样返回，不改写外部地址。
 */
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'

const entry = fileURLToPath(new URL('../src/utils/avatarImage.ts', import.meta.url))
const result = await build({
  entryPoints: [entry],
  bundle: true,
  write: false,
  format: 'esm',
  platform: 'node',
  logLevel: 'silent',
})
const mod = await import('data:text/javascript;base64,' + Buffer.from(result.outputFiles[0].text).toString('base64'))

let bad = 0
const check = (label, condition, detail) => {
  if (!condition) {
    console.error('✗ ' + label + (detail ? '：' + detail : ''))
    bad += 1
  }
}

const url = '/api/fs/download-avatar/agent_73_dfb576e9.jpg'
const version = mod.avatarVersion(url)
const candidates = mod.avatarImageCandidates(url, 'n1')
const primary = new URL(candidates[0], 'http://local')
const retry = new URL(candidates[1], 'http://local')
const original = new URL(candidates[2], 'http://local')

check('下载头像追加版本参数', primary.searchParams.get('v') === version, candidates[0])
check('缩略图地址带 thumb=1', primary.searchParams.get('thumb') === '1', candidates[0])
check('新地址与旧缓存键不同', candidates[0] !== url + '?thumb=1', candidates[0])
check('重试候选追加一次性参数', retry.searchParams.get('thumb') === '1' && retry.searchParams.get('r') === 'n1', candidates[1])
check('原图候选不带 thumb', original.searchParams.get('thumb') === null && original.searchParams.get('r') === 'n1', candidates[2])
check('候选数量固定为 3', candidates.length === 3, JSON.stringify(candidates))
check('候选地址互不重复', new Set(candidates).size === candidates.length, JSON.stringify(candidates))
check('版本随文件名变化', mod.avatarVersion('/api/fs/download-avatar/agent_73_other.jpg') !== version)
check('版本对同一地址稳定', mod.avatarVersion(url) === mod.avatarVersion(url + '?thumb=1'))

const gifUrl = '/api/fs/download-avatar/agent_73_anim.gif'
const gifCandidates = mod.avatarImageCandidates(gifUrl, 'n2')
const gifPrimary = new URL(gifCandidates[0], 'http://local')
const gifRetry = new URL(gifCandidates[1], 'http://local')
check('GIF 不带 thumb 参数', gifPrimary.searchParams.get('thumb') === null, gifCandidates[0])
check('GIF 仍带版本参数', gifPrimary.searchParams.get('v') === mod.avatarVersion(gifUrl), gifCandidates[0])
check('GIF 重试保持原图', gifRetry.searchParams.get('r') === 'n2' && gifRetry.pathname.endsWith('.gif'), gifCandidates[1])
check('GIF 候选数量为 2', gifCandidates.length === 2, JSON.stringify(gifCandidates))

const external = 'https://example.com/avatar.png?token=1'
check('外部地址不改写', JSON.stringify(mod.avatarImageCandidates(external, 'n3')) === JSON.stringify([external]))
check('空地址无候选', mod.avatarImageCandidates(null).length === 0 && mod.avatarImageCandidates('').length === 0)
check('已有查询参数保留', mod.avatarImageCandidates('/api/fs/download-avatar/a.jpg?x=1', 'n4')[0].includes('x=1'))
check('路径识别只认下载头像', mod.isAvatarDownloadUrl(url) === true && mod.isAvatarDownloadUrl('https://example.com/a.png') === false)

if (bad) {
  console.error('头像地址断言失败 ' + bad + ' 项')
  process.exitCode = 1
} else {
  console.log('头像地址断言通过：15 项')
}
