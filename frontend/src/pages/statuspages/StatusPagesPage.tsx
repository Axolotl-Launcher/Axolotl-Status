import { useQuery } from '@tanstack/react-query'
import { ExternalLink, Globe, Plus } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api, errorMessage } from '../../api/client'
import { useAction } from '../../api/hooks'
import { fetchers, keys } from '../../api/queries'
import type { StatusPage } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { Topbar } from '../../components/AppShell'
import { Button } from '../../components/Button'
import { Dialog } from '../../components/Dialog'
import { EmptyState, ErrorState, LoadingBlock } from '../../components/States'
import { TimeAgo } from '../../components/TimeAgo'
import { emptyPageForm, fieldErrorsOf, PageFormFields, VISIBILITY, type PageFormValue } from './PageForm'

export function StatusPagesPage() {
  const { can } = useAuth()
  const canWrite = can('statuspage:write')
  const [creating, setCreating] = useState(false)

  const pages = useQuery({ queryKey: keys.statusPages, queryFn: ({ signal }) => fetchers.statusPages({ signal }) })
  const components = useQuery({ queryKey: [...keys.components, 'all'], queryFn: ({ signal }) => fetchers.allComponents({ signal }) })

  const countByPage = new Map<number, number>()
  for (const component of components.data ?? []) countByPage.set(component.page, (countByPage.get(component.page) ?? 0) + 1)

  return (
    <>
      <Topbar
        title="状态页"
        actions={
          canWrite && (
            <Button variant="primary" icon={<Plus />} onClick={() => setCreating(true)}>
              创建状态页
            </Button>
          )
        }
      />
      <div className="content">
        <div className="page-header">
          <div>
            <h1 className="page-title">状态页</h1>
            <p className="page-desc">向用户展示组件状态、事故与计划维护。公开页由快照渲染，数据库不可用时仍可访问。</p>
          </div>
        </div>
        <div className="card card-flush">
          {pages.isPending ? (
            <LoadingBlock />
          ) : pages.isError ? (
            <ErrorState error={pages.error} onRetry={() => void pages.refetch()} />
          ) : pages.data.length === 0 ? (
            <EmptyState
              icon={<Globe />}
              title="还没有状态页"
              description="创建状态页并添加组件，即可把服务状态同步给用户。"
              action={
                canWrite && (
                  <Button variant="primary" icon={<Plus />} onClick={() => setCreating(true)}>
                    创建状态页
                  </Button>
                )
              }
            />
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>名称</th>
                    <th>Slug</th>
                    <th>可见性</th>
                    <th>时区</th>
                    <th className="num">组件</th>
                    <th>更新于</th>
                    <th aria-label="操作" />
                  </tr>
                </thead>
                <tbody>
                  {pages.data.map((page) => (
                    <PageRow key={page.id} page={page} components={countByPage.get(page.id)} />
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
      <CreatePageDialog open={creating} onClose={() => setCreating(false)} />
    </>
  )
}

function PageRow({ page, components }: { page: StatusPage; components: number | undefined }) {
  const navigate = useNavigate()
  const visibility = VISIBILITY[page.visibility ?? 'private']
  return (
    <tr className="row-link" onClick={() => navigate(`/app/status-pages/${page.id}`)}>
      <td style={{ maxWidth: 360 }}>
        <Link className="sp-list-name" to={`/app/status-pages/${page.id}`} onClick={(e) => e.stopPropagation()}>
          {page.name}
        </Link>
        {page.description && <div className="cell-sub truncate">{page.description}</div>}
      </td>
      <td className="mono">{page.slug}</td>
      <td>
        <span className={`pill ${visibility.tone}`}>{visibility.label}</span>
      </td>
      <td className="muted">{page.timezone}</td>
      <td className="num">{components ?? '—'}</td>
      <td className="muted">
        <TimeAgo value={page.updated_at} />
      </td>
      <td className="num">
        {page.visibility === 'public' && (
          <a className="btn btn-sm btn-ghost" href={`/status/${page.slug}`} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>
            <ExternalLink />
            打开公开页
          </a>
        )}
      </td>
    </tr>
  )
}

function CreatePageDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const navigate = useNavigate()
  const [value, setValue] = useState<PageFormValue>(emptyPageForm)
  const create = useAction((body: PageFormValue) => api<StatusPage>('/api/v1/status-pages', { method: 'POST', body }), {
    invalidate: [keys.statusPages],
    success: '状态页已创建',
    toastError: false,
    onSuccess: (page) => {
      close()
      navigate(`/app/status-pages/${page.id}`)
    },
  })
  const errors = fieldErrorsOf(create.error)
  const generalError = create.isError && Object.keys(errors).length === 0

  function close() {
    setValue(emptyPageForm())
    create.reset()
    onClose()
  }

  return (
    <Dialog
      open={open}
      onClose={close}
      size="lg"
      title="创建状态页"
      description="创建后可在详情页添加组件并关联探测。"
      onSubmit={() => create.mutate(value)}
      footer={
        <>
          <Button onClick={close}>取消</Button>
          <Button type="submit" variant="primary" loading={create.isPending}>
            创建
          </Button>
        </>
      }
    >
      {generalError && <div className="form-error">{errorMessage(create.error)}</div>}
      <PageFormFields idPrefix="create-page" value={value} onChange={setValue} errors={errors} />
    </Dialog>
  )
}
