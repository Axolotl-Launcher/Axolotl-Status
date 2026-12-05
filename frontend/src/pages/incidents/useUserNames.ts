import { useQuery } from '@tanstack/react-query'
import { useCallback } from 'react'
import { fetchers, keys } from '../../api/queries'
import { useAuth } from '../../auth/AuthContext'

/**
 * Resolve user ids to usernames. Only admins can list users; everyone else
 * sees `#id` (there is no non-admin user directory endpoint).
 */
export function useUserNames() {
  const { can, user } = useAuth()
  const isAdmin = can('user:write')
  const users = useQuery({
    queryKey: keys.admin('users'),
    queryFn: ({ signal }) => fetchers.users({ signal }),
    enabled: isAdmin,
    staleTime: 5 * 60_000,
  })
  const data = users.data
  return useCallback(
    (id: number | null) => {
      if (id === null) return '—'
      if (user && id === user.id) return user.username
      return data?.find((item) => item.id === id)?.username ?? `#${id}`
    },
    [data, user],
  )
}

export function useUserOptions() {
  const { can } = useAuth()
  const isAdmin = can('user:write')
  const users = useQuery({
    queryKey: keys.admin('users'),
    queryFn: ({ signal }) => fetchers.users({ signal }),
    enabled: isAdmin,
    staleTime: 5 * 60_000,
  })
  return { canList: isAdmin, users: (users.data ?? []).filter((item) => item.is_active) }
}
