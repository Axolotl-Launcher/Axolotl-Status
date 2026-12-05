import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createContext, useCallback, useContext, useEffect, useMemo, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { api, ApiError, onUnauthenticated, refreshCsrf } from '../api/client'
import type { User } from '../api/types'

interface AuthState {
  user: User | null
  loading: boolean
  can: (permission: string) => boolean
  login: (username: string, password: string) => Promise<User>
  logout: () => Promise<void>
}

const AuthContext = createContext<AuthState | null>(null)
const ME_KEY = ['auth', 'me']

async function fetchMe(): Promise<User | null> {
  try {
    return await api<User>('/api/v1/auth/me', { anonymous: true })
  } catch (error) {
    if (error instanceof ApiError && (error.code === 'not_authenticated' || error.status === 401)) return null
    throw error
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const me = useQuery({ queryKey: ME_KEY, queryFn: fetchMe, staleTime: Infinity, retry: false })

  // Any 401 from an authenticated call: drop the session and go to login, returning here afterwards.
  useEffect(() => {
    onUnauthenticated(() => {
      if (queryClient.getQueryData(ME_KEY) === null) return
      queryClient.setQueryData(ME_KEY, null)
      const next = `${window.location.pathname}${window.location.search}`
      navigate(`/login?next=${encodeURIComponent(next)}`, { replace: true })
    })
    return () => onUnauthenticated(null)
  }, [navigate, queryClient])

  const login = useCallback(
    async (username: string, password: string) => {
      await refreshCsrf()
      const user = await api<User>('/api/v1/auth/login', { method: 'POST', body: { username, password }, anonymous: true })
      // Login rotates the CSRF token.
      await refreshCsrf()
      queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== 'auth' })
      queryClient.setQueryData(ME_KEY, user)
      return user
    },
    [queryClient],
  )

  const logout = useCallback(async () => {
    try {
      await api('/api/v1/auth/logout', { method: 'POST', anonymous: true })
    } finally {
      queryClient.clear()
      queryClient.setQueryData(ME_KEY, null)
      navigate('/login', { replace: true })
    }
  }, [navigate, queryClient])

  const value = useMemo<AuthState>(() => {
    const user = me.data ?? null
    const permissions = new Set(user?.permissions ?? [])
    return {
      user,
      loading: me.isPending,
      can: (permission) => permissions.has(permission),
      login,
      logout,
    }
  }, [me.data, me.isPending, login, logout])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
