import type { StatusPage, Visibility } from '../../api/types'
import { ApiError } from '../../api/client'
import { Field } from '../../components/Field'
import { browserTimeZone } from '../../lib/format'

export const VISIBILITY: Record<Visibility, { label: string; desc: string; tone: string }> = {
  public: { label: '公开', desc: '任何人都可以访问 /status/<slug>', tone: 'tone-success' },
  restricted: { label: '受限', desc: '仅访问控制列表中的用户可见', tone: 'tone-warning' },
  private: { label: '私有', desc: '仅内部可见，不对外发布', tone: 'tone-neutral' },
}

export interface PageFormValue {
  slug: string
  name: string
  description: string
  visibility: Visibility
  timezone: string
  footer_text: string
  show_unconfirmed: boolean
  allow_subscriptions: boolean
}

export function emptyPageForm(): PageFormValue {
  return { slug: '', name: '', description: '', visibility: 'private', timezone: browserTimeZone(), footer_text: '', show_unconfirmed: false, allow_subscriptions: true }
}

export function pageToForm(page: StatusPage): PageFormValue {
  return {
    slug: page.slug,
    name: page.name,
    description: page.description ?? '',
    visibility: page.visibility ?? 'private',
    timezone: page.timezone ?? 'UTC',
    footer_text: page.footer_text ?? '',
    show_unconfirmed: page.show_unconfirmed ?? false,
    allow_subscriptions: page.allow_subscriptions ?? true,
  }
}

export function fieldErrorsOf(error: unknown): Record<string, string> {
  if (!(error instanceof ApiError)) return {}
  const errors = error.fieldErrors()
  if (errors.slug && /already exists/i.test(errors.slug)) errors.slug = '该 slug 已被其他状态页使用'
  return errors
}

function timeZones(): string[] {
  const intl = Intl as unknown as { supportedValuesOf?: (key: string) => string[] }
  const list = intl.supportedValuesOf?.('timeZone') ?? []
  return list.includes('UTC') ? list : ['UTC', ...list]
}

const ZONES = timeZones()

interface Props {
  value: PageFormValue
  onChange: (value: PageFormValue) => void
  errors: Record<string, string>
  disabled?: boolean
  idPrefix: string
}

/** Fields shared by the create dialog and the settings tab. */
export function PageFormFields({ value, onChange, errors, disabled, idPrefix }: Props) {
  const set = <K extends keyof PageFormValue>(key: K, next: PageFormValue[K]) => onChange({ ...value, [key]: next })
  const id = (name: string) => `${idPrefix}-${name}`
  return (
    <div className="form-grid">
      <Field label="名称" htmlFor={id('name')} required error={errors.name}>
        <input id={id('name')} className="input" required disabled={disabled} value={value.name} onChange={(e) => set('name', e.target.value)} aria-invalid={!!errors.name || undefined} />
      </Field>
      <Field label="Slug" htmlFor={id('slug')} required error={errors.slug} hint="公开地址 /status/<slug>，仅限字母、数字、- 和 _">
        <input
          id={id('slug')}
          className="input mono"
          required
          pattern="[A-Za-z0-9_\-]+"
          disabled={disabled}
          value={value.slug}
          onChange={(e) => set('slug', e.target.value)}
          aria-invalid={!!errors.slug || undefined}
        />
      </Field>
      <Field label="描述" htmlFor={id('description')} className="span-2" error={errors.description}>
        <textarea id={id('description')} className="textarea" rows={2} disabled={disabled} value={value.description} onChange={(e) => set('description', e.target.value)} />
      </Field>
      <Field label="可见性" htmlFor={id('visibility')} error={errors.visibility} hint={VISIBILITY[value.visibility].desc}>
        <select id={id('visibility')} className="select" disabled={disabled} value={value.visibility} onChange={(e) => set('visibility', e.target.value as Visibility)}>
          {(Object.keys(VISIBILITY) as Visibility[]).map((key) => (
            <option key={key} value={key}>
              {VISIBILITY[key].label}
            </option>
          ))}
        </select>
      </Field>
      <Field label="时区" htmlFor={id('timezone')} error={errors.timezone} hint="公开页上的时间按此时区显示">
        <select id={id('timezone')} className="select" disabled={disabled} value={value.timezone} onChange={(e) => set('timezone', e.target.value)}>
          {!ZONES.includes(value.timezone) && <option value={value.timezone}>{value.timezone}</option>}
          {ZONES.map((zone) => (
            <option key={zone} value={zone}>
              {zone}
            </option>
          ))}
        </select>
      </Field>
      <Field label="页脚文字" htmlFor={id('footer')} className="span-2" error={errors.footer_text}>
        <input id={id('footer')} className="input" disabled={disabled} value={value.footer_text} onChange={(e) => set('footer_text', e.target.value)} />
      </Field>
      <div className="span-2 field">
        <label className="checkbox">
          <input type="checkbox" disabled={disabled} checked={value.show_unconfirmed} onChange={(e) => set('show_unconfirmed', e.target.checked)} />
          在公开页展示未确认的异常
        </label>
        <span className="field-hint">关闭时，未经人工确认的异常在公开页显示为正常运行。</span>
      </div>
      <div className="span-2 field">
        <label className="checkbox">
          <input type="checkbox" disabled={disabled} checked={value.allow_subscriptions} onChange={(e) => set('allow_subscriptions', e.target.checked)} />
          在公开页显示“订阅更新”按钮
        </label>
        <span className="field-hint">关闭后访客无法再订阅；已有订阅者仍会照常收到事故与维护通知。</span>
      </div>
    </div>
  )
}
