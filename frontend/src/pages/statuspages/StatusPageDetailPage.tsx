import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ExternalLink, RefreshCw, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router'
import { api, ApiError, errorMessage } from '../../api/client'
import { useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { StatusPage } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { Breadcrumb, Topbar } from '../../components/AppShell'
import { Button } from '../../components/Button'
import { ConfirmDialog } from '../../components/Dialog'
import { Tabs } from '../../components/Field'
import { ErrorState, LoadingBlock } from '../../components/States'
import { NotFoundPage } from '../NotFoundPage'
import { StatusPageView } from '../public/StatusPageView'
import { AclTab } from './AclTab'
import { ComponentsTab } from './ComponentsTab'
import { fieldErrorsOf, PageFormFields, pageToForm, VISIBILITY, type PageFormValue } from './PageForm'
import { SubscribersTab } from './SubscribersTab'

type Tab = 'components' | 'settings' | 'subscribers' | 'acl' | 'preview'
const TABS: Tab[] = ['components', 'settings', 'subscribers', 'acl', 'preview']

export function StatusPageDetailPage() {
  const id = Number(useParams().id)
  const { can } = useAuth()
  const canWrite = can('statuspage:write')
  const [params, setParams] = useSearchParams()
  const tab = (TABS.includes(params.get('tab') as Tab) ? params.get('tab') : 'components') as Tab

  const page = useQuery({ queryKey: keys.statusPage(id), queryFn: ({ signal }) => fetchers.statusPage(id, { signal }), enabled: Number.isFinite(id) })

  if (!Number.isFinite(id) || (page.error instanceof ApiError && page.error.status === 404)) return <NotFoundPage />

  const data = page.data
  const visibility = VISIBILITY[data?.visibility ?? 'private']

  return (
    <>
      <Topbar
        title={<Breadcrumb items={[{ label: '状态页', to: '/app/status-pages' }, { label: data?.name ?? '…' }]} />}
        actions={
          data?.visibility === 'public' && (
            <a className="btn" href={`/status/${data.slug}`} target="_blank" rel="noreferrer">
              <ExternalLink />
              打开公开页
            </a>
          )
        }
      />
      <div className="content">
        {page.isPending ? (
          <LoadingBlock />
        ) : page.isError || !data ? (
          <div className="card">
            <ErrorState error={page.error} onRetry={() => void page.refetch()} />
          </div>
        ) : (
          <>
            <div className="page-header">
              <div style={{ minWidth: 0 }}>
                <div className="row" style={{ gap: 10 }}>
                  <h1 className="page-title">{data.name}</h1>
                  <span className={`pill ${visibility.tone}`}>{visibility.label}</span>
                </div>
                <p className="page-desc">
                  <span className="mono">/status/{data.slug}</span> · {data.timezone}
                  {data.description ? ` · ${data.description}` : ''}
                </p>
              </div>
            </div>
            <div style={{ marginBottom: 20 }}>
              <Tabs
                value={tab}
                onChange={(next) => setParams(next === 'components' ? {} : { tab: next }, { replace: true })}
                tabs={[
                  { value: 'components', label: '组件' },
                  { value: 'settings', label: '设置' },
                  { value: 'subscribers', label: '订阅者' },
                  { value: 'acl', label: '访问控制' },
                  { value: 'preview', label: '预览' },
                ]}
              />
            </div>
            {tab === 'components' && <ComponentsTab pageId={id} timeZone={data.timezone ?? 'UTC'} canWrite={canWrite} />}
            {tab === 'settings' && <SettingsTab page={data} canWrite={canWrite} />}
            {tab === 'subscribers' && <SubscribersTab pageId={id} canWrite={canWrite} />}
            {tab === 'acl' && <AclTab pageId={id} visibility={data.visibility ?? 'private'} canWrite={canWrite} />}
            {tab === 'preview' && <PreviewTab pageId={id} />}
          </>
        )}
      </div>
    </>
  )
}

function SettingsTab({ page, canWrite }: { page: StatusPage; canWrite: boolean }) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [value, setValue] = useState<PageFormValue>(() => pageToForm(page))
  const [deleting, setDeleting] = useState(false)

  useEffect(() => setValue(pageToForm(page)), [page])

  const save = useAction((body: PageFormValue) => api<StatusPage>(`/api/v1/status-pages/${page.id}`, { method: 'PATCH', body }), {
    invalidate: [keys.statusPages],
    success: '设置已保存',
    toastError: false,
  })
  const remove = useAction(() => api<void>(`/api/v1/status-pages/${page.id}`, { method: 'DELETE' }), {
    success: '状态页已删除',
    onSuccess: () => {
      // Leave first so the deleted page's queries are not refetched into a 404.
      navigate('/app/status-pages', { replace: true })
      queryClient.removeQueries({ queryKey: keys.statusPage(page.id) })
      void queryClient.invalidateQueries({ queryKey: keys.statusPages })
    },
  })
  const errors = fieldErrorsOf(save.error)
  const dirty = JSON.stringify(value) !== JSON.stringify(pageToForm(page))

  return (
    <div className="stack sp-settings">
      <form
        className="card"
        onSubmit={(event) => {
          event.preventDefault()
          save.mutate(value)
        }}
      >
        <div className="card-header">
          <div className="card-title">页面设置</div>
        </div>
        <div className="card-body stack">
          {save.isError && Object.keys(errors).length === 0 && <div className="form-error">{errorMessage(save.error)}</div>}
          <PageFormFields idPrefix="page-settings" value={value} onChange={setValue} errors={errors} disabled={!canWrite} />
          {canWrite && (
            <div className="form-actions">
              <Button disabled={!dirty || save.isPending} onClick={() => (setValue(pageToForm(page)), save.reset())}>
                还原
              </Button>
              <Button type="submit" variant="primary" disabled={!dirty} loading={save.isPending}>
                保存设置
              </Button>
            </div>
          )}
        </div>
      </form>
      {canWrite && (
        <div className="sp-danger-zone">
          <div>
            <div style={{ fontWeight: 600 }}>删除状态页</div>
            <div className="cell-sub">组件、订阅者和快照会一并删除，公开地址将立即失效。此操作不可撤销。</div>
          </div>
          <Button variant="danger" icon={<Trash2 />} onClick={() => setDeleting(true)}>
            删除状态页
          </Button>
        </div>
      )}
      <ConfirmDialog
        open={deleting}
        onClose={() => setDeleting(false)}
        onConfirm={() => remove.mutateAsync()}
        title={`删除状态页“${page.name}”？`}
        description="组件、订阅者和快照会一并删除，公开地址将立即失效。此操作不可撤销。"
        confirmLabel="删除"
        danger
      />
    </div>
  )
}

function PreviewTab({ pageId }: { pageId: number }) {
  const snapshot = useQuery({ queryKey: keys.statusPageSub(pageId, 'snapshot'), queryFn: ({ signal }) => fetchers.pageSnapshot(pageId, { signal }) })
  return (
    <div className="stack">
      <div className="row row-between">
        <p className="cell-sub">按当前数据实时生成的预览；公开页读取的是 housekeeping 定期写出的快照，可能有短暂延迟。</p>
        <Button size="sm" icon={<RefreshCw />} loading={snapshot.isFetching} onClick={() => void snapshot.refetch()}>
          刷新预览
        </Button>
      </div>
      {snapshot.isPending ? (
        <LoadingBlock />
      ) : snapshot.isError ? (
        <div className="card">
          <ErrorState error={snapshot.error} onRetry={() => void snapshot.refetch()} />
        </div>
      ) : (
        <div className="sp-preview">
          <StatusPageView snapshot={snapshot.data} />
        </div>
      )}
    </div>
  )
}
