import { useQuery } from '@tanstack/react-query'
import { Archive, FlaskConical, Hand, KeyRound, Pause, Pencil, Play } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { api } from '../../api/client'
import { POLL, useAction } from '../../api/hooks'
import { keys, fetchers } from '../../api/queries'
import type { Probe } from '../../api/types'
import { useAuth } from '../../auth/AuthContext'
import { Breadcrumb, Topbar } from '../../components/AppShell'
import { Button } from '../../components/Button'
import { ConfirmDialog } from '../../components/Dialog'
import { Tabs } from '../../components/Field'
import { ActionMenu } from '../../components/Menu'
import { ErrorState, LoadingBlock } from '../../components/States'
import { ExternalBadge, FlappingBadge, ProbeStatusPill, UnconfirmedBadge } from '../../components/StatusPill'
import { TimeAgo } from '../../components/TimeAgo'
import { formatDateTime, formatMs } from '../../lib/format'
import { errorClassLabel, PROBE_TYPE_LABEL, probeDisplayState } from '../../lib/status'
import { ManualStatusDialog, RotatePushTokenDialog, TestRunDialog } from './ProbeActions'
import { DomainExpiry, formatInterval, probeTarget, TagList } from './probeBits'
import { ArtifactsTab } from './tabs/ArtifactsTab'
import { AvailabilityTab } from './tabs/AvailabilityTab'
import { CertificatesTab } from './tabs/CertificatesTab'
import { EpisodesTab } from './tabs/EpisodesTab'
import { HeartbeatsTab } from './tabs/HeartbeatsTab'
import { LatencyTab } from './tabs/LatencyTab'
import { ScriptTab } from './tabs/ScriptTab'
import { SecretsTab } from './tabs/SecretsTab'

type TabKey = 'heartbeats' | 'latency' | 'availability' | 'episodes' | 'certificates' | 'artifacts' | 'secrets' | 'script'

const TAB_KEYS: TabKey[] = ['heartbeats', 'latency', 'availability', 'episodes', 'certificates', 'artifacts', 'secrets', 'script']

export function ProbeDetailPage() {
  const probeId = Number(useParams().id)
  const probe = useQuery({
    queryKey: keys.probe(probeId),
    queryFn: ({ signal }) => fetchers.probe(probeId, { signal }),
    refetchInterval: POLL.probes,
  })

  const crumbs = <Breadcrumb items={[{ label: '探测', to: '/app/probes' }, { label: probe.data?.name ?? `#${probeId}` }]} />

  return (
    <>
      <Topbar title={crumbs} />
      <div className="content">
        {probe.isPending ? <LoadingBlock /> : probe.isError ? <ErrorState error={probe.error} onRetry={() => probe.refetch()} /> : <ProbeDetail probe={probe.data} />}
      </div>
    </>
  )
}

function ProbeDetail({ probe }: { probe: Probe }) {
  const { can } = useAuth()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const canWrite = can('probe:write') && !probe.archived_at
  const showScript = probe.type === 'python' && can('script:write')
  const rawTab = params.get('tab') as TabKey | null
  const tab: TabKey = rawTab && TAB_KEYS.includes(rawTab) && (rawTab !== 'script' || showScript) ? rawTab : 'heartbeats'
  const state = probeDisplayState(probe)

  const [dialog, setDialog] = useState<'test' | 'manual' | 'rotate' | 'archive' | null>(null)

  // Header p95: most recent hourly bucket in the last 24h that has data.
  const latency = useQuery({
    queryKey: keys.probeSub(probe.id, 'latency', { granularity: 'hour', range: '24h' }),
    queryFn: ({ signal }) => fetchers.latency(probe.id, { granularity: 'hour', from: new Date(Date.now() - 86_400_000).toISOString() }, { signal }),
    refetchInterval: POLL.latency,
  })
  const lastP95 = [...(latency.data?.buckets ?? [])].reverse().find((b) => b.p95 !== null)?.p95 ?? null

  const toggle = useAction(() => api<Probe>(`/api/v1/probes/${probe.id}/${probe.paused ? 'resume' : 'pause'}`, { method: 'POST' }), {
    invalidate: [keys.probes, keys.statusBar],
    success: probe.paused ? '探测已恢复' : '探测已暂停',
  })
  const archive = useAction(() => api(`/api/v1/probes/${probe.id}`, { method: 'DELETE' }), {
    invalidate: [keys.probes, keys.statusBar],
    success: '探测已归档',
    onSuccess: () => navigate('/app/probes'),
  })

  const target = probeTarget(probe.type, probe.options ?? {})
  const episode = probe.open_episode

  return (
    <div className="stack stack-lg">
      <div className="probe-header">
        <div style={{ minWidth: 0 }}>
          <div className="row row-wrap" style={{ gap: 10 }}>
            <h1 className="page-title truncate">{probe.name}</h1>
            <ProbeStatusPill state={state} />
            {episode?.unconfirmed && <UnconfirmedBadge />}
            {episode?.flapping && <FlappingBadge />}
            {probe.external && <ExternalBadge />}
          </div>
          <div className="probe-subline">
            <span>{PROBE_TYPE_LABEL[probe.type] ?? probe.type}</span>
            {target && (
              <span className="mono truncate" title={target} style={{ maxWidth: 480 }}>
                {target}
              </span>
            )}
            <span>每 {formatInterval(probe.interval)}</span>
            <TagList tags={probe.tags} />
          </div>
        </div>
        <div className="row" style={{ flex: 'none' }}>
          {canWrite && (
            <>
              <Button icon={probe.paused ? <Play /> : <Pause />} loading={toggle.isPending} onClick={() => toggle.mutate()}>
                {probe.paused ? '恢复' : '暂停'}
              </Button>
              <Link className="btn" to={`/app/probes/${probe.id}/edit`}>
                <Pencil />
                编辑
              </Link>
            </>
          )}
          <ActionMenu
            actions={[
              { label: '测试运行', icon: <FlaskConical />, onSelect: () => setDialog('test'), hidden: !canWrite },
              { label: '设置手动状态', icon: <Hand />, onSelect: () => setDialog('manual'), hidden: !canWrite || probe.type !== 'manual' },
              { label: '轮换 Push Token', icon: <KeyRound />, onSelect: () => setDialog('rotate'), hidden: !canWrite || probe.type !== 'push' },
              'sep',
              { label: '归档探测', icon: <Archive />, danger: true, onSelect: () => setDialog('archive'), hidden: !canWrite },
            ]}
          />
        </div>
      </div>

      {probe.archived_at && (
        <div className="banner banner-neutral">
          <Archive aria-hidden />
          <div>此探测已于 {formatDateTime(probe.archived_at)} 归档，不再执行，仅保留历史数据。</div>
        </div>
      )}

      <div className="stat-grid">
        <div className="card stat-card">
          <span className="stat-label">24h 可用率</span>
          <span className="stat-value">{probe.availability && probe.availability.value !== null ? probe.availability.display : '—'}</span>
          <span className="stat-sub">按 episode 时长计算</span>
        </div>
        <div className="card stat-card">
          <span className="stat-label">p95 延迟</span>
          <span className="stat-value">{formatMs(lastP95)}</span>
          <span className="stat-sub">最近一小时汇总</span>
        </div>
        <div className="card stat-card">
          <span className="stat-label">最近心跳</span>
          <span className="stat-value" style={{ fontSize: 20, paddingTop: 4 }}>
            <TimeAgo value={probe.runtime?.last_heartbeat_at} />
          </span>
          <span className="stat-sub">{probe.probe_node ? `节点 ${probe.probe_node}` : '尚未分配节点'}</span>
        </div>
        <div className="card stat-card">
          <span className="stat-label">当前 episode</span>
          {episode ? (
            <>
              <span className="stat-value is-danger" style={{ fontSize: 20, paddingTop: 4 }}>
                <Link to={`/app/episodes?probe_id=${probe.id}`}>#{episode.id}</Link>
              </span>
              <span className="stat-sub">
                {errorClassLabel(episode.cause_error_class)} · 开始于 <TimeAgo value={episode.started_at} />
              </span>
            </>
          ) : (
            <>
              <span className="stat-value" style={{ fontSize: 20, paddingTop: 4 }}>
                无
              </span>
              <span className="stat-sub">没有进行中的 episode</span>
            </>
          )}
        </div>
      </div>

      <ProbeSummary probe={probe} />

      <div>
        <div style={{ minWidth: 0 }}>
          <Tabs<TabKey>
            value={tab}
            onChange={(next) => {
              const nextParams = new URLSearchParams(params)
              if (next === 'heartbeats') nextParams.delete('tab')
              else nextParams.set('tab', next)
              setParams(nextParams, { replace: true })
            }}
            tabs={[
              { value: 'heartbeats', label: '心跳流' },
              { value: 'latency', label: '延迟' },
              { value: 'availability', label: '可用率' },
              { value: 'episodes', label: 'Episodes' },
              { value: 'certificates', label: '证书/域名' },
              { value: 'artifacts', label: '产物' },
              { value: 'secrets', label: '密钥' },
              { value: 'script', label: '脚本', hidden: !showScript },
            ]}
          />
          <div className="probe-tab-panel">
            {tab === 'heartbeats' && <HeartbeatsTab probeId={probe.id} />}
            {tab === 'latency' && <LatencyTab probeId={probe.id} />}
            {tab === 'availability' && <AvailabilityTab probeId={probe.id} />}
            {tab === 'episodes' && <EpisodesTab probeId={probe.id} />}
            {tab === 'certificates' && <CertificatesTab probe={probe} />}
            {tab === 'artifacts' && <ArtifactsTab probeId={probe.id} />}
            {tab === 'secrets' && <SecretsTab probe={probe} />}
            {tab === 'script' && showScript && <ScriptTab probe={probe} />}
          </div>
        </div>
      </div>

      <TestRunDialog probeId={probe.id} open={dialog === 'test'} onClose={() => setDialog(null)} />
      <ManualStatusDialog probeId={probe.id} open={dialog === 'manual'} onClose={() => setDialog(null)} />
      <RotatePushTokenDialog probeId={probe.id} open={dialog === 'rotate'} onClose={() => setDialog(null)} />
      <ConfirmDialog
        open={dialog === 'archive'}
        onClose={() => setDialog(null)}
        title={`归档「${probe.name}」？`}
        description="归档后探测停止运行并从默认列表隐藏，历史心跳与 episode 会保留。"
        confirmLabel="归档"
        danger
        onConfirm={() => archive.mutateAsync()}
      />
    </div>
  )
}

function ProbeSummary({ probe }: { probe: Probe }) {
  const runtime = probe.runtime
  const optionEntries = Object.entries(probe.options ?? {}).filter(([, value]) => value !== '' && value !== null && value !== undefined)
  return (
    <section className="card probe-summary">
      <div className="probe-summary-section">
        <div className="section-label">运行时</div>
        <dl className="dl dl-compact probe-runtime-grid">
          <dt>最近执行</dt>
          <dd>
            <TimeAgo value={runtime?.last_run_at} />
          </dd>
          <dt>状态变化</dt>
          <dd>
            <TimeAgo value={runtime?.last_status_change_at} />
          </dd>
          <dt>首次失败</dt>
          <dd>
            <TimeAgo value={runtime?.first_failed_at} />
          </dd>
          <dt>确认计数</dt>
          <dd className="tabular">
            {runtime?.confirmation_count ?? 0} / {probe.confirmation_k ?? 1}
          </dd>
          <dt>恢复计数</dt>
          <dd className="tabular">
            {runtime?.recovery_count ?? 0} / {probe.recovery_m ?? 1}
          </dd>
          <dt>跳过执行</dt>
          <dd className="tabular">
            {runtime?.skipped_runs_total ?? 0}
            {runtime?.last_skip_reason ? <span className="faint">（{runtime.last_skip_reason}）</span> : null}
          </dd>
          <dt>域名到期</dt>
          <dd>
            <DomainExpiry days={probe.domain_expiry_days} />
          </dd>
          <dt>规则版本</dt>
          <dd className="tabular">v{probe.rule_version}</dd>
          {probe.type === 'push' && (
            <>
              <dt>Push Token</dt>
              <dd className="mono">{probe.push_token_prefix ? `${probe.push_token_prefix}…` : '—'}</dd>
            </>
          )}
          {probe.type === 'python' && (
            <>
              <dt>脚本版本</dt>
              <dd className="tabular">{probe.current_script_version ? `v${probe.current_script_version}` : '未上传'}</dd>
            </>
          )}
        </dl>
      </div>
      <div className="probe-summary-section">
        <div className="section-label">配置</div>
        {optionEntries.length === 0 ? (
          <div className="faint" style={{ fontSize: 13 }}>
            无额外配置
          </div>
        ) : (
          <dl className="dl dl-compact">
            {optionEntries.map(([key, value]) => (
              <OptionRow key={key} name={key} value={value} />
            ))}
          </dl>
        )}
        {probe.assertions?.length > 0 && <div className="field-hint" style={{ marginTop: 10 }}>断言 {probe.assertions.length} 条</div>}
      </div>
    </section>
  )
}

function OptionRow({ name, value }: { name: string; value: unknown }) {
  const text = typeof value === 'object' ? JSON.stringify(value) : String(value)
  return (
    <>
      <dt className="mono" style={{ fontSize: 12 }}>
        {name}
      </dt>
      <dd className="mono truncate" style={{ fontSize: 12 }} title={text}>
        {text}
      </dd>
    </>
  )
}
