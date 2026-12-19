import { createContext, useContext, useState, useEffect, useCallback, useMemo } from 'react'
import { api, ApiError, getAccessToken } from '../api/client'
import { cacheLangForUnauth } from '../i18n/I18nContext'
import type { Lang } from '../i18n/languages'
import { resetChatLists } from '../hooks/useChatLists'
import { resetReadingConversation } from '../hooks/useReadingConversation'

interface User {
  id: number
  username: string
  role: string
  is_active: boolean
  ai_quota: number
  api_credit: number
  agent_bundle_credit: number
  file_quota_mb: number
  platform_gifted_credit: number
  total_effective: number
  has_api_key: boolean
  api_key_last4: string
  timezone: string
  language: string
  ui_prefs: Record<string, any>
  avatar_url: string | null
  bio: string | null
  status_text: string | null
  status_color: string | null
  setup_completed: boolean
  created_at: string | null
  assigned_pool_key_name: string | null  // v0.1.5: 绑定的池 Key 名
  email: string | null  // v0.2.0 邮箱
  email_verified: boolean  // v0.2.0 邮箱是否已验证
}

interface LoginOptions {
  method?: string
  code?: string
}

interface RegisterOptions {
  email?: string
  code?: string
}

interface AuthContextType {
  user: User | null
  loading: boolean
  login: (loginId: string, password: string, options?: LoginOptions) => Promise<void>
  register: (username: string, password: string, options?: RegisterOptions) => Promise<void>
  logout: () => void
  refreshUser: () => Promise<void>
  rebindEmail: (email: string, code: string) => Promise<void>
  removeEmail: () => Promise<void>
}

const AuthContext = createContext<AuthContextType | null>(null)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)

  // 同步一份到 localStorage（user_info）：世界块/沉浸界面等非 React 环境读取当前用户
  useEffect(() => {
    try {
      if (user) {
        localStorage.setItem('user_info', JSON.stringify(user))
      } else {
        localStorage.removeItem('user_info')
      }
    } catch { /* 存储不可用时忽略 */ }
  }, [user])

  const refreshUser = useCallback(async () => {
    try {
      const data = await api.get('/auth/me')
      setUser(data)
    } catch (e) {
      // 仅在明确 401 时清除登录态。网络错误、超时、5xx 与维护响应保留现有 user 与 token。
      if (e instanceof ApiError && e.status === 401) {
        setUser(null)
        localStorage.removeItem('access_token')
        resetChatLists()
        resetReadingConversation()
      }
      throw e
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    const token = getAccessToken()
    if (token) {
      // 挂载刷新失败时吞掉拒绝；401 已在 refreshUser 内清除登录态，其它失败保留登录态。
      refreshUser().catch(() => {})
    } else {
      setLoading(false)
    }
  }, [refreshUser])

  const login = useCallback(async (loginId: string, password: string, options?: LoginOptions) => {
    const body: any = {
      login_id: loginId,
      password: password || '',
      method: options?.method || 'direct',
    }
    if (options?.method === 'email_code' && options?.code) {
      body.verification_code = options.code
    }
    const data = await api.post('/auth/login', body)
    localStorage.setItem('access_token', data.access_token)
    cacheLangForUnauth(data.language as Lang)
    // 登录响应只有令牌与账号基本字段；头像、上线时间等资料从 /auth/me 取完整一份，
    // 否则登录后的会话里「我的」页头像与上线天数是空的
    await refreshUser()
  }, [refreshUser])

  const register = useCallback(async (username: string, password: string, options?: RegisterOptions) => {
    const body: any = { username, password }
    if (options?.email) body.email = options.email
    if (options?.code) body.verification_code = options.code
    const data = await api.post('/auth/register', body)
    localStorage.setItem('access_token', data.access_token)
    cacheLangForUnauth(data.language as Lang)
    // 与登录同一口径：注册响应不含头像等资料，统一由 /auth/me 补齐
    await refreshUser()
  }, [refreshUser])

  const rebindEmail = useCallback(async (email: string, code: string) => {
    const data = await api.put('/auth/email', { email, code })
    setUser(prev => prev ? { ...prev, email: data.email, email_verified: data.email_verified } : prev)
  }, [])

  const removeEmail = useCallback(async () => {
    const data = await api.delete('/auth/email')
    setUser(prev => prev ? { ...prev, email: data.email, email_verified: data.email_verified } : prev)
  }, [])

  const logout = useCallback(() => {
    localStorage.removeItem('access_token')
    resetChatLists()
    resetReadingConversation()
    setUser(null)
  }, [])

  const ctxValue = useMemo(() => ({
    user, loading, login, register, logout, refreshUser, rebindEmail, removeEmail,
  }), [user, loading, login, register, logout, refreshUser, rebindEmail, removeEmail])

  return (
    <AuthContext.Provider value={ctxValue}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within AuthProvider')
  return ctx
}
