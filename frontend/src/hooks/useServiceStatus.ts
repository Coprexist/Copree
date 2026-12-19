import { useSyncExternalStore } from 'react'
import {
  getServiceStatusSnapshot,
  subscribeServiceStatus,
  type ServiceStatusSnapshot,
} from '../utils/serviceStatus'

/** 订阅全局服务连接状态；快照引用在状态变化前保持不变。 */
export function useServiceStatus(): ServiceStatusSnapshot {
  return useSyncExternalStore(
    subscribeServiceStatus,
    getServiceStatusSnapshot,
    getServiceStatusSnapshot,
  )
}
