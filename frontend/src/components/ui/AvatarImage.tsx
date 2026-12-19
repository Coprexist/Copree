/**
 * 头像图片：按 utils/avatarImage 生成的候选地址加载。
 * 加载失败时依次切换候选地址；候选耗尽或没有地址时渲染 fallback，不显示浏览器默认的图片加载失败图标。
 * 重试次数由候选数量固定，不依赖定时器；同一地址的多个实例共享重试参数。
 */
import { useEffect, useMemo, useState, type ImgHTMLAttributes, type ReactNode } from 'react'
import { avatarImageCandidates } from '../../utils/avatarImage'

export interface AvatarImageProps extends Omit<ImgHTMLAttributes<HTMLImageElement>, 'src' | 'onError'> {
  src: string | null | undefined
  alt: string
  fallback?: ReactNode
}

/** 同一地址在同一次页面生命周期内共用一个重试参数，多个头像实例的失败重试会合并成一次请求。 */
const retryNonces = new Map<string, string>()
function sharedNonce(src: string | null | undefined): string {
  if (!src) return ''
  const existing = retryNonces.get(src)
  if (existing) return existing
  const created = Date.now().toString(36)
  retryNonces.set(src, created)
  if (retryNonces.size > 200) {
    const oldest = retryNonces.keys().next().value
    if (oldest !== undefined) retryNonces.delete(oldest)
  }
  return created
}

export default function AvatarImage({ src, alt, fallback = null, loading = 'lazy', decoding = 'async', ...rest }: AvatarImageProps) {
  const nonce = useMemo(() => sharedNonce(src), [src])
  const candidates = useMemo(() => avatarImageCandidates(src, nonce), [src, nonce])
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    setAttempt(0)
  }, [src])

  const current = candidates[attempt]
  if (!current) return <>{fallback}</>

  return (
    <img
      {...rest}
      src={current}
      alt={alt}
      loading={loading}
      decoding={decoding}
      onError={() => setAttempt((value) => value + 1)}
    />
  )
}
