/**
 * Static per-type option fields (docs/frontend-handoff.md §10). The backend has
 * no dynamic schema endpoint, so this table mirrors the executors' option keys.
 */
import type { ProbeType } from '../../api/types'

export type OptKind = 'text' | 'number' | 'select' | 'bool' | 'textarea' | 'headers' | 'codes'

export interface OptField {
  key: string
  label: string
  kind: OptKind
  required?: boolean
  placeholder?: string
  hint?: string
  choices?: Array<{ value: string; label: string }>
  wide?: boolean
}

const HTTP_METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS'].map((m) => ({ value: m, label: m }))

const HTTP_COMMON: OptField[] = [
  { key: 'url', label: 'URL', kind: 'text', required: true, placeholder: 'https://api.example.com/health', wide: true },
  { key: 'method', label: '请求方法', kind: 'select', choices: HTTP_METHODS },
  { key: 'accepted_statuscodes', label: '可接受的状态码', kind: 'codes', placeholder: '200-299', hint: '逗号分隔，支持范围，如 200-299, 301' },
  { key: 'headers', label: '请求头', kind: 'headers', placeholder: 'Accept: application/json', hint: '每行一个，格式 Name: value。凭据请放到密钥里。', wide: true },
  { key: 'body', label: '请求体', kind: 'textarea', wide: true },
  { key: 'max_redirects', label: '最大重定向次数', kind: 'number', placeholder: '10' },
  {
    key: 'auth_method',
    label: '认证方式',
    kind: 'select',
    choices: [
      { value: 'none', label: '无' },
      { value: 'basic', label: 'Basic（密码存密钥 http_basic）' },
      { value: 'bearer', label: 'Bearer（令牌存密钥 http_bearer）' },
      { value: 'oauth2-cc', label: 'OAuth2 Client Credentials' },
    ],
  },
  { key: 'auth_username', label: 'Basic 用户名', kind: 'text' },
  { key: 'token_url', label: 'OAuth2 Token URL', kind: 'text' },
  { key: 'client_id', label: 'OAuth2 Client ID', kind: 'text' },
  { key: 'scope', label: 'OAuth2 Scope', kind: 'text' },
  { key: 'response_max_length', label: '保存响应的最大长度', kind: 'number', placeholder: '1024' },
  { key: 'ignore_tls', label: '忽略 TLS 证书错误', kind: 'bool' },
  { key: 'save_response', label: '保存响应体为产物', kind: 'bool' },
]

const DB_COMMON = (port: string): OptField[] => [
  { key: 'hostname', label: '主机', kind: 'text', required: true, placeholder: 'db.internal' },
  { key: 'port', label: '端口', kind: 'number', required: true, placeholder: port },
  { key: 'database', label: '数据库', kind: 'text' },
  { key: 'username', label: '用户名', kind: 'text' },
  { key: 'query', label: '检查查询', kind: 'textarea', placeholder: 'SELECT 1', wide: true },
]

export const OPTION_FIELDS: Record<ProbeType, OptField[]> = {
  http: HTTP_COMMON,
  keyword: [
    ...HTTP_COMMON.slice(0, 1),
    { key: 'keyword', label: '关键字', kind: 'text', required: true, hint: '响应体中必须出现的文本' },
    { key: 'inverse', label: '反转：出现关键字时视为失败', kind: 'bool' },
    ...HTTP_COMMON.slice(1),
  ],
  json_query: [
    ...HTTP_COMMON.slice(0, 1),
    { key: 'json_path', label: 'JSON Path', kind: 'text', required: true, placeholder: '$.status' },
    { key: 'expected_value', label: '期望值', kind: 'text', placeholder: 'ok' },
    ...HTTP_COMMON.slice(1),
  ],
  port: [
    { key: 'hostname', label: '主机', kind: 'text', required: true, placeholder: '10.0.0.5' },
    { key: 'port', label: '端口', kind: 'number', required: true, placeholder: '443' },
    { key: 'expected_banner', label: '期望 Banner', kind: 'text', wide: true, hint: '连接后读取的首行需包含此文本（可选）' },
  ],
  ping: [
    { key: 'hostname', label: '主机', kind: 'text', required: true },
    { key: 'ping_count', label: '包数量', kind: 'number', placeholder: '3' },
    { key: 'packet_size', label: '包大小（字节）', kind: 'number', placeholder: '56' },
    { key: 'ping_per_request_timeout', label: '单包超时（秒）', kind: 'number', placeholder: '2' },
  ],
  dns: [
    { key: 'hostname', label: '域名', kind: 'text', required: true, placeholder: 'example.com' },
    {
      key: 'dns_resolve_type',
      label: '记录类型',
      kind: 'select',
      choices: ['A', 'AAAA', 'CNAME', 'MX', 'NS', 'TXT', 'SRV', 'CAA', 'SOA', 'PTR'].map((v) => ({ value: v, label: v })),
    },
    { key: 'dns_resolver', label: '解析服务器', kind: 'text', placeholder: '默认使用系统解析' },
    { key: 'expected_value', label: '期望值', kind: 'text', hint: '解析结果需包含此值（可选）' },
  ],
  tls: [
    { key: 'hostname', label: '主机', kind: 'text', required: true },
    { key: 'port', label: '端口', kind: 'number', placeholder: '443' },
    { key: 'min_cert_expiry_days', label: '证书最少剩余天数', kind: 'number', placeholder: '14' },
    { key: 'ignore_tls', label: '忽略证书链错误（只检查到期）', kind: 'bool' },
  ],
  postgres: DB_COMMON('5432'),
  mysql: DB_COMMON('3306'),
  redis: [
    { key: 'hostname', label: '主机', kind: 'text', required: true },
    { key: 'port', label: '端口', kind: 'number', required: true, placeholder: '6379' },
    { key: 'username', label: '用户名', kind: 'text' },
  ],
  python: [],
  manual: [],
  group: [],
  push: [],
}

export const TYPE_HINT: Partial<Record<ProbeType, string>> = {
  postgres: '数据库密码请在创建后到详情页「密钥」中写入 db_password。',
  mysql: '数据库密码请在创建后到详情页「密钥」中写入 db_password。',
  redis: '如需密码，请在创建后到详情页「密钥」中写入 db_password。',
  python: '创建后在详情页「脚本」tab 上传脚本版本；超时、CPU 与内存限制随脚本版本设置。',
  manual: '手动探测不会主动执行，创建后在详情页通过「设置状态」更新。',
  group: '分组探测汇总子探测的状态；在子探测的「父分组」中选择此分组。',
  push: '创建后会生成一次性显示的 Push Token，由外部任务定期上报心跳。',
}

/** Keys that would hold credentials; the backend rejects them in options. */
export const FORBIDDEN_OPTION_KEYS = ['password', 'secret', 'token', 'api_key', 'private_key']

export const ASSERTION_OPERATORS = [
  'equals',
  'not_equals',
  'contains',
  'not_contains',
  'regex',
  'gt',
  'gte',
  'lt',
  'lte',
  'in',
  'not_in',
  'exists',
  'is_json',
  'json_schema',
]

export const ASSERTION_SOURCES = ['status_code', 'body', 'json', 'latency_ms', 'header(Content-Type)', 'json_path($.status)']

/** Convert stored options to editable string values. */
export function optionsToForm(type: ProbeType, options: Record<string, unknown>): Record<string, string | boolean> {
  const out: Record<string, string | boolean> = {}
  for (const field of OPTION_FIELDS[type] ?? []) {
    const value = options[field.key]
    if (value === undefined || value === null) continue
    if (field.kind === 'bool') out[field.key] = Boolean(value)
    else if (field.kind === 'headers' && Array.isArray(value))
      out[field.key] = value
        .filter((h): h is { name: string; value?: string } => typeof h === 'object' && h !== null && 'name' in h)
        .map((h) => `${h.name}: ${h.value ?? ''}`)
        .join('\n')
    else if (field.kind === 'codes') out[field.key] = Array.isArray(value) ? value.join(', ') : String(value)
    else out[field.key] = String(value)
  }
  return out
}

/** Merge edited values back over the original options, keeping keys the form does not know. */
export function formToOptions(type: ProbeType, values: Record<string, string | boolean>, original: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = { ...original }
  for (const field of OPTION_FIELDS[type] ?? []) {
    const raw = values[field.key]
    delete out[field.key]
    if (field.kind === 'bool') {
      if (raw) out[field.key] = true
      continue
    }
    const text = typeof raw === 'string' ? raw.trim() : ''
    if (!text) continue
    if (field.kind === 'number') out[field.key] = Number(text)
    else if (field.kind === 'codes')
      out[field.key] = text
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean)
    else if (field.kind === 'headers')
      out[field.key] = text
        .split('\n')
        .map((line) => line.trim())
        .filter(Boolean)
        .map((line) => {
          const index = line.indexOf(':')
          return index < 0 ? { name: line, value: '' } : { name: line.slice(0, index).trim(), value: line.slice(index + 1).trim() }
        })
    else out[field.key] = text
  }
  return out
}
