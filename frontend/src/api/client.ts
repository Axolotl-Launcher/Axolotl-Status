/**
 * Thin fetch wrapper for the Axolotl API.
 *
 * - Same-origin by default (Vite proxy in dev, nginx in production); set
 *   VITE_API_BASE to target another origin, cookies are always sent.
 * - Unsafe methods carry X-CSRFToken. A `csrf_failed` response refreshes the
 *   token and retries once.
 * - `not_authenticated` notifies the auth layer so it can send the user to the
 *   login page and return them afterwards.
 */

const API_BASE: string = import.meta.env.VITE_API_BASE ?? ''

export interface ApiErrorBody {
  code: string
  message: string
  details?: unknown
  request_id?: string
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: unknown
  readonly requestId: string | null
  readonly retryAfter: number | null

  constructor(status: number, body: ApiErrorBody, requestId: string | null, retryAfter: number | null) {
    super(body.message || `请求失败（${status}）`)
    this.status = status
    this.code = body.code
    this.details = body.details
    this.requestId = body.request_id ?? requestId
    this.retryAfter = retryAfter
  }

  /** Field errors from DRF validation, flattened to `{field: "msg; msg"}`. */
  fieldErrors(): Record<string, string> {
    const out: Record<string, string> = {}
    const details = this.details
    if (!details || typeof details !== 'object') return out
    for (const [key, value] of Object.entries(details as Record<string, unknown>)) {
      out[key] = Array.isArray(value) ? value.map(String).join('；') : typeof value === 'string' ? value : JSON.stringify(value)
    }
    return out
  }
}

type Query = Record<string, string | number | boolean | null | undefined | Array<string | number>>

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  query?: Query
  body?: unknown
  signal?: AbortSignal
  /** Skip the unauthenticated redirect (used by the login probe and public pages). */
  anonymous?: boolean
}

let csrfToken: string | null = null
let unauthenticatedHandler: (() => void) | null = null

export function onUnauthenticated(handler: (() => void) | null) {
  unauthenticatedHandler = handler
}

function readCookie(name: string): string | null {
  const match = document.cookie.split('; ').find((item) => item.startsWith(`${name}=`))
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null
}

/** Fetch a fresh CSRF token; login rotates it, so call this again afterwards. */
export async function refreshCsrf(): Promise<string> {
  const res = await fetch(`${API_BASE}/api/v1/auth/csrf`, { credentials: 'include' })
  const data = (await res.json()) as { csrf_token: string }
  csrfToken = data.csrf_token
  return csrfToken
}

function currentCsrf(): string | null {
  // The cookie is authoritative when same-origin; the stored token covers cross-origin setups.
  return readCookie('csrftoken') ?? csrfToken
}

export function buildUrl(path: string, query?: Query): string {
  const params = new URLSearchParams()
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value === undefined || value === null || value === '') continue
      if (Array.isArray(value)) value.forEach((item) => params.append(key, String(item)))
      else params.append(key, String(value))
    }
  }
  const qs = params.toString()
  return `${API_BASE}${path}${qs ? `?${qs}` : ''}`
}

async function send(path: string, opts: RequestOptions): Promise<Response> {
  const method = opts.method ?? 'GET'
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json'
  if (method !== 'GET') {
    const token = currentCsrf() ?? (await refreshCsrf())
    headers['X-CSRFToken'] = token
  }
  return fetch(buildUrl(path, opts.query), {
    method,
    headers,
    credentials: 'include',
    body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
    signal: opts.signal,
  })
}

async function toError(res: Response): Promise<ApiError> {
  let body: ApiErrorBody = { code: 'error', message: `请求失败（${res.status}）` }
  try {
    const data = (await res.json()) as { error?: ApiErrorBody }
    if (data?.error) body = data.error
  } catch {
    // Non-JSON error bodies (proxy pages) keep the generic message.
  }
  const retryAfter = Number(res.headers.get('Retry-After'))
  return new ApiError(res.status, body, res.headers.get('X-Request-Id'), Number.isFinite(retryAfter) && retryAfter > 0 ? retryAfter : null)
}

export async function apiRaw(path: string, opts: RequestOptions = {}): Promise<Response> {
  let res = await send(path, opts)
  if (!res.ok) {
    let error = await toError(res.clone())
    if (error.code === 'csrf_failed') {
      await refreshCsrf()
      res = await send(path, opts)
      if (res.ok) return res
      error = await toError(res)
    }
    if (error.code === 'not_authenticated' && !opts.anonymous) unauthenticatedHandler?.()
    throw error
  }
  return res
}

export async function api<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const res = await apiRaw(path, opts)
  if (res.status === 204) return undefined as T
  const text = await res.text()
  return (text ? JSON.parse(text) : undefined) as T
}

/** Download an authenticated binary through fetch so the session cookie applies. */
export async function downloadBlob(path: string, fallbackName: string): Promise<void> {
  const res = await apiRaw(path)
  const disposition = res.headers.get('Content-Disposition') ?? ''
  const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(disposition)
  const name = match ? decodeURIComponent(match[1]) : fallbackName
  const url = URL.createObjectURL(await res.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    const fields = Object.values(error.fieldErrors())
    if (error.code === 'validation_error' && fields.length) return fields.join('；')
    if (error.code === 'throttled') return error.retryAfter ? `请求过于频繁，请 ${error.retryAfter} 秒后再试` : '请求过于频繁，请稍后再试'
    if (error.code === 'permission_denied') return '没有执行此操作的权限'
    return error.message
  }
  if (error instanceof Error) return error.message
  return '未知错误'
}
