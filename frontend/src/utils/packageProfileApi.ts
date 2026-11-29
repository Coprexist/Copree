/**
 * 包型清单的拉取与缓存（唯一碰网络的地方；纯判据在 packageProfile.ts）。
 *
 * 清单是静态资源，同一页面会话内没必要反复拉：缓存的是 **Promise 而不是结果**，
 * 连点两次也只发一个请求。带 TTL 是因为桌面端可能长期不刷新页面，后端加了新包型后
 * 不该一直拿旧清单；失败时清掉缓存——一次网络抖动不该变成「这个会话再也认不出包」。
 */
import { api } from '../api/client'
import type { PackageProfile } from './packageProfile'

const PROFILES_TTL_MS = 5 * 60 * 1000

let profilesCache: { at: number; promise: Promise<PackageProfile[]> } | null = null

export function fetchPackageProfiles(): Promise<PackageProfile[]> {
  const now = Date.now()
  if (!profilesCache || now - profilesCache.at > PROFILES_TTL_MS) {
    const promise = api
      .get<{ packages: PackageProfile[] }>('/chat-import/packages')
      .then((res) => (Array.isArray(res?.packages) ? res.packages : []))
      .catch((error) => {
        profilesCache = null   // 失败不缓存，下次打开重试
        throw error
      })
    profilesCache = { at: now, promise }
  }
  return profilesCache.promise
}
