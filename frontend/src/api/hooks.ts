import { keepPreviousData, useMutation, useQueryClient, type QueryKey } from '@tanstack/react-query'
import { useToast } from '../components/Toast'

/** Poll intervals from docs/frontend-handoff.md §9. Queries pause while the tab is hidden. */
export const POLL = {
  statusBar: 20_000,
  probes: 30_000,
  heartbeats: 10_000,
  latency: 60_000,
  episodes: 30_000,
  incident: 15_000,
  publicPage: 60_000,
  health: 60_000,
} as const

export const listQueryDefaults = { placeholderData: keepPreviousData }

interface ActionOptions<TData> {
  invalidate?: QueryKey[]
  success?: string | ((data: TData) => string)
  /** Forms that render field errors inline turn this off. */
  toastError?: boolean
  onSuccess?: (data: TData) => void
}

/** Mutation wrapper: invalidates related queries and reports the outcome. */
export function useAction<TVars = void, TData = unknown>(fn: (vars: TVars) => Promise<TData>, options: ActionOptions<TData> = {}) {
  const queryClient = useQueryClient()
  const toast = useToast()
  return useMutation<TData, unknown, TVars>({
    mutationFn: fn,
    onSuccess: async (data) => {
      await Promise.all((options.invalidate ?? []).map((queryKey) => queryClient.invalidateQueries({ queryKey })))
      if (options.success) toast.success(typeof options.success === 'function' ? options.success(data) : options.success)
      options.onSuccess?.(data)
    },
    onError: (error) => {
      if (options.toastError !== false) toast.error(error)
    },
  })
}
