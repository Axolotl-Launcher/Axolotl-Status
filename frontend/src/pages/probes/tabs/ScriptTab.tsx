import { useQuery } from '@tanstack/react-query'
import { FileCode2, GitCompare, Plus, RotateCcw } from 'lucide-react'
import { useState } from 'react'
import { api, ApiError, errorMessage } from '../../../api/client'
import { useAction } from '../../../api/hooks'
import { keys, fetchers } from '../../../api/queries'
import type { Probe, ScriptVersion } from '../../../api/types'
import { Button } from '../../../components/Button'
import { CodeView, DiffView } from '../../../components/CodeView'
import { ConfirmDialog, Dialog } from '../../../components/Dialog'
import { Field, Segmented } from '../../../components/Field'
import { EmptyState, ErrorState, LoadingBlock } from '../../../components/States'
import { Pill } from '../../../components/StatusPill'
import { formatDateTime } from '../../../lib/format'
import type { Tone } from '../../../lib/status'

const INSTALL: Record<string, { label: string; tone: Tone }> = {
  pending: { label: '待安装', tone: 'neutral' },
  installing: { label: '安装中', tone: 'info' },
  ready: { label: '就绪', tone: 'success' },
  failed: { label: '安装失败', tone: 'danger' },
}

// The runner imports `handler(event, context)` from handler.py; secrets arrive as environment variables.
const TEMPLATE = `def handler(event, context):
    # Return {"status": "up" | "down", "latency_ms": int, "assertions": [...]}
    return {"status": "up"}
`

export function ScriptTab({ probe }: { probe: Probe }) {
  const versions = useQuery({
    queryKey: keys.probeSub(probe.id, 'script-versions'),
    queryFn: ({ signal }) => fetchers.scriptVersions(probe.id, { signal }),
    // Poll while a dependency install is in flight.
    refetchInterval: (query) => (query.state.data?.some((v) => v.install_status === 'pending' || v.install_status === 'installing') ? 5000 : false),
  })
  const [selected, setSelected] = useState<number | null>(null)
  const [mode, setMode] = useState<'source' | 'diff'>('source')
  const [creating, setCreating] = useState(false)
  const [rollbackTo, setRollbackTo] = useState<number | null>(null)

  const list = versions.data ?? []
  const current = probe.current_script_version
  const active = list.find((v) => v.version === selected) ?? list.find((v) => v.version === current) ?? list[0]

  const rollback = useAction((version: number) => api<Probe>(`/api/v1/probes/${probe.id}/script-versions/${version}/rollback`, { method: 'POST' }), {
    invalidate: [keys.probe(probe.id), keys.probeSub(probe.id, 'script-versions')],
    success: (data) => `已回滚到 v${data.current_script_version}`,
  })

  if (versions.isPending) return <LoadingBlock />
  if (versions.isError) return <ErrorState error={versions.error} onRetry={() => versions.refetch()} />

  return (
    <div className="stack">
      {list.length === 0 ? (
        <div className="card">
          <EmptyState
            icon={<FileCode2 />}
            title="还没有脚本版本"
            description="上传第一个版本后探测才会开始执行。每次上传都会生成新版本，可随时对比与回滚。"
            action={
              <Button variant="primary" icon={<Plus />} onClick={() => setCreating(true)}>
                上传脚本
              </Button>
            }
          />
        </div>
      ) : (
        <div className="script-layout">
          <div className="card card-flush">
            <div className="card-header">
              <h3 className="card-title">版本</h3>
              <Button size="sm" icon={<Plus />} onClick={() => setCreating(true)}>
                新版本
              </Button>
            </div>
            <ul className="version-list">
              {list.map((v) => (
                <li key={v.version}>
                  <button type="button" className={`version-item ${active?.version === v.version ? 'is-active' : ''}`} onClick={() => setSelected(v.version)}>
                    <div className="row" style={{ gap: 6 }}>
                      <b className="tabular">v{v.version}</b>
                      {v.version === current && <Pill tone="brand">当前</Pill>}
                      <span className="spacer" />
                      <Pill tone={INSTALL[v.install_status]?.tone ?? 'neutral'}>{INSTALL[v.install_status]?.label ?? v.install_status}</Pill>
                    </div>
                    <div className="field-hint truncate">{v.note || '无备注'}</div>
                    <div className="field-hint tabular">{formatDateTime(v.created_at)}</div>
                  </button>
                </li>
              ))}
            </ul>
          </div>
          {active && (
            <VersionPanel
              probeId={probe.id}
              version={active}
              versions={list}
              mode={mode}
              onMode={setMode}
              isCurrent={active.version === current}
              onRollback={() => setRollbackTo(active.version)}
            />
          )}
        </div>
      )}

      {creating && <NewVersionDialog probeId={probe.id} base={list.find((v) => v.version === current) ?? list[0]} onClose={() => setCreating(false)} onCreated={(v) => setSelected(v)} />}
      <ConfirmDialog
        open={rollbackTo !== null}
        onClose={() => setRollbackTo(null)}
        title={`回滚到 v${rollbackTo ?? ''}？`}
        description="探测将从下一次执行开始使用此版本。版本历史不会被删除。"
        confirmLabel="回滚"
        onConfirm={() => rollback.mutateAsync(rollbackTo!)}
      />
    </div>
  )
}

function VersionPanel({
  probeId,
  version,
  versions,
  mode,
  onMode,
  isCurrent,
  onRollback,
}: {
  probeId: number
  version: ScriptVersion
  versions: ScriptVersion[]
  mode: 'source' | 'diff'
  onMode: (mode: 'source' | 'diff') => void
  isCurrent: boolean
  onRollback: () => void
}) {
  const others = versions.filter((v) => v.version !== version.version)
  const [picked, setCompareTo] = useState<number | null>(null)
  // Default to the previous version; fall back when the pick is no longer valid.
  const compareTo = picked !== null && others.some((v) => v.version === picked) ? picked : (others.find((v) => v.version < version.version)?.version ?? others[0]?.version ?? null)

  const from = compareTo !== null ? Math.min(compareTo, version.version) : null
  const to = compareTo !== null ? Math.max(compareTo, version.version) : null
  const diff = useQuery({
    queryKey: keys.probeSub(probeId, 'script-diff', { from, to }),
    queryFn: ({ signal }) => fetchers.scriptDiff(probeId, from!, to!, { signal }),
    enabled: mode === 'diff' && from !== null && to !== null,
  })

  return (
    <div className="card card-flush" style={{ minWidth: 0 }}>
      <div className="card-header">
        <div className="row" style={{ gap: 10 }}>
          <h3 className="card-title">v{version.version}</h3>
          <span className="field-hint mono">sha256 {version.sha256.slice(0, 12)}…</span>
        </div>
        <div className="row">
          {others.length > 0 && (
            <Segmented
              label="查看方式"
              value={mode}
              onChange={onMode}
              options={[
                { value: 'source', label: '源码' },
                { value: 'diff', label: '对比' },
              ]}
            />
          )}
          {!isCurrent && (
            <Button size="sm" icon={<RotateCcw />} onClick={onRollback}>
              回滚到此版本
            </Button>
          )}
        </div>
      </div>
      <div className="card-body stack">
        <dl className="dl dl-inline">
          <dt>入口</dt>
          <dd className="mono">{version.entrypoint || '—'}</dd>
          <dt>限制</dt>
          <dd className="tabular">
            超时 {version.timeout_seconds}s · CPU {version.cpu_limit} 核 · 内存 {version.memory_limit_mb} MB
          </dd>
          {version.note && (
            <>
              <dt>备注</dt>
              <dd>{version.note}</dd>
            </>
          )}
        </dl>
        {version.install_status === 'failed' && version.install_error && (
          <div className="form-error">
            <b>依赖安装失败：</b>
            <span className="mono" style={{ whiteSpace: 'pre-wrap' }}>
              {version.install_error}
            </span>
          </div>
        )}
        {mode === 'source' || others.length === 0 ? (
          <>
            <CodeView source={version.source} />
            {version.requirements.trim() && (
              <div className="stack stack-sm">
                <div className="section-label">requirements.txt</div>
                <CodeView source={version.requirements} />
              </div>
            )}
          </>
        ) : (
          <div className="stack stack-sm">
            <div className="row">
              <GitCompare size={15} className="muted" aria-hidden />
              <span className="field-hint">对比</span>
              <select className="select" style={{ width: 'auto', height: 30 }} aria-label="对比版本" value={compareTo ?? ''} onChange={(e) => setCompareTo(Number(e.target.value))}>
                {others.map((v) => (
                  <option key={v.version} value={v.version}>
                    v{v.version}
                  </option>
                ))}
              </select>
              <span className="field-hint">
                v{from} → v{to}
              </span>
            </div>
            {diff.isPending ? <LoadingBlock /> : diff.isError ? <ErrorState error={diff.error} onRetry={() => diff.refetch()} /> : <DiffView diff={diff.data.diff} />}
          </div>
        )}
      </div>
    </div>
  )
}

function NewVersionDialog({ probeId, base, onClose, onCreated }: { probeId: number; base?: ScriptVersion; onClose: () => void; onCreated: (version: number) => void }) {
  const [form, setForm] = useState({
    source: base?.source ?? TEMPLATE,
    requirements: base?.requirements ?? '',
    note: '',
    timeout_seconds: String(base?.timeout_seconds ?? 60),
    cpu_limit: String(base?.cpu_limit ?? 1),
    memory_limit_mb: String(base?.memory_limit_mb ?? 256),
  })
  const [errors, setErrors] = useState<Record<string, string>>({})
  const save = useAction(
    () =>
      api<ScriptVersion>(`/api/v1/probes/${probeId}/script-versions`, {
        method: 'POST',
        body: {
          source: form.source,
          requirements: form.requirements,
          note: form.note,
          timeout_seconds: Number(form.timeout_seconds),
          cpu_limit: Number(form.cpu_limit),
          memory_limit_mb: Number(form.memory_limit_mb),
        },
      }),
    {
      invalidate: [keys.probe(probeId), keys.probeSub(probeId, 'script-versions')],
      success: (v) => `已创建 v${v.version}`,
      toastError: false,
      onSuccess: (v) => {
        onCreated(v.version)
        onClose()
      },
    },
  )
  const set = (key: keyof typeof form, value: string) => setForm((prev) => ({ ...prev, [key]: value }))
  const submit = () =>
    save.mutate(undefined, {
      onError: (error) => setErrors(error instanceof ApiError ? error.fieldErrors() : {}),
    })

  return (
    <Dialog
      open
      onClose={onClose}
      size="lg"
      title="上传脚本版本"
      description="保存后立即成为当前版本；如填写了依赖，节点会先安装依赖再执行。"
      onSubmit={submit}
      footer={
        <>
          <Button onClick={onClose}>取消</Button>
          <Button type="submit" variant="primary" loading={save.isPending} disabled={!form.source.trim()}>
            保存为新版本
          </Button>
        </>
      }
    >
      {save.isError && <div className="form-error">{errorMessage(save.error)}</div>}
      <Field label="源码" htmlFor="sv-source" required error={errors.source}>
        <textarea id="sv-source" className="textarea mono script-editor" value={form.source} spellCheck={false} onChange={(e) => set('source', e.target.value)} />
      </Field>
      <Field label="依赖（requirements.txt）" htmlFor="sv-req" error={errors.requirements} hint="每行一个包，建议固定版本">
        <textarea id="sv-req" className="textarea mono" rows={3} value={form.requirements} spellCheck={false} onChange={(e) => set('requirements', e.target.value)} />
      </Field>
      <div className="form-grid form-grid-3">
        <Field label="超时（秒）" htmlFor="sv-timeout" error={errors.timeout_seconds} hint="1–3600">
          <input id="sv-timeout" className="input tabular" type="number" min={1} max={3600} value={form.timeout_seconds} onChange={(e) => set('timeout_seconds', e.target.value)} />
        </Field>
        <Field label="CPU（核）" htmlFor="sv-cpu" error={errors.cpu_limit} hint="1–32">
          <input id="sv-cpu" className="input tabular" type="number" min={1} max={32} value={form.cpu_limit} onChange={(e) => set('cpu_limit', e.target.value)} />
        </Field>
        <Field label="内存（MB）" htmlFor="sv-mem" error={errors.memory_limit_mb} hint="32–8192">
          <input id="sv-mem" className="input tabular" type="number" min={32} max={8192} value={form.memory_limit_mb} onChange={(e) => set('memory_limit_mb', e.target.value)} />
        </Field>
      </div>
      <Field label="备注" htmlFor="sv-note" error={errors.note}>
        <input id="sv-note" className="input" maxLength={255} value={form.note} onChange={(e) => set('note', e.target.value)} />
      </Field>
    </Dialog>
  )
}
