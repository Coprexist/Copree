/**
 * 头像图片地址：版本参数与失败重试候选。
 *
 * 头像下载地址按上传生成唯一文件名；浏览器可能长期缓存失败的重定向。
 * 版本参数改变缓存键；加载失败时依次使用带重试参数的缩略图地址与不带缩略图的原图地址。
 * 候选数量固定，调用方不会无限重试。
 */

const AVATAR_PATH_RE = /\/download-avatar\//i

function splitUrl(url: string): { base: string; query: string; hash: string } {
  const hashIndex = url.indexOf('#')
  const hash = hashIndex >= 0 ? url.slice(hashIndex) : ''
  const withoutHash = hashIndex >= 0 ? url.slice(0, hashIndex) : url
  const queryIndex = withoutHash.indexOf('?')
  return queryIndex >= 0
    ? { base: withoutHash.slice(0, queryIndex), query: withoutHash.slice(queryIndex + 1), hash }
    : { base: withoutHash, query: '', hash }
}

function withParams(url: string, params: Record<string, string | number | null | undefined>): string {
  const { base, query, hash } = splitUrl(url)
  const search = new URLSearchParams(query)
  for (const [key, value] of Object.entries(params)) {
    if (value === null || value === undefined || value === '') search.delete(key)
    else search.set(key, String(value))
  }
  const next = search.toString()
  return base + (next ? '?' + next : '') + hash
}

/** 下载头像地址才追加缩略图与版本参数；其它地址原样使用。 */
export function isAvatarDownloadUrl(url: string): boolean {
  return AVATAR_PATH_RE.test(url)
}

/** 路径的稳定短版本：不依赖响应头，换头像后文件名变化即得到新版本。 */
export function avatarVersion(url: string): string {
  const { base } = splitUrl(url)
  let hash = 2166136261
  for (let i = 0; i < base.length; i += 1) {
    hash ^= base.charCodeAt(i)
    hash = Math.imul(hash, 16777619)
  }
  return (hash >>> 0).toString(36)
}

function isGif(url: string): boolean {
  return /\.gif$/i.test(splitUrl(url).base)
}

/**
 * 生成头像加载候选：
 * 1. 带版本参数的缩略图；GIF 保持原图；
 * 2. 追加一次性重试参数的同地址；
 * 3. 追加重试参数的原图地址。
 * 非下载头像只返回原地址。
 */
export function avatarImageCandidates(src: string | null | undefined, nonce = ''): string[] {
  if (!src) return []
  if (!isAvatarDownloadUrl(src)) return [src]
  const version = avatarVersion(src)
  const gif = isGif(src)
  const primary = withParams(src, gif ? { thumb: null, v: version } : { thumb: 1, v: version })
  const retry = nonce ? withParams(primary, { r: nonce }) : null
  const original = gif ? null : withParams(src, { thumb: null, v: version, r: nonce || null })
  const candidates: string[] = []
  for (const candidate of [primary, retry, original]) {
    if (candidate && !candidates.includes(candidate)) candidates.push(candidate)
  }
  return candidates
}
