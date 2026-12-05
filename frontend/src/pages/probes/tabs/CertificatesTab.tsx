import { useQuery } from '@tanstack/react-query'
import { keys, fetchers } from '../../../api/queries'
import type { Probe } from '../../../api/types'
import { ErrorState, LoadingBlock, UnknownState } from '../../../components/States'
import { TimeAgo } from '../../../components/TimeAgo'
import { formatDateTime } from '../../../lib/format'
import { DomainExpiry } from '../probeBits'

export function CertificatesTab({ probe }: { probe: Probe }) {
  const query = useQuery({ queryKey: keys.probeSub(probe.id, 'certificates'), queryFn: ({ signal }) => fetchers.certificates(probe.id, { signal }) })
  if (query.isPending) return <LoadingBlock />
  if (query.isError) return <ErrorState error={query.error} onRetry={() => query.refetch()} />
  const { certificates, domain } = query.data

  return (
    <div className="stack">
      <div className="card">
        <div className="card-header">
          <h3 className="card-title">TLS 证书</h3>
        </div>
        <div className="card-body">
          {certificates.length === 0 ? (
            <UnknownState>还没有证书信息。TLS 探测或 HTTPS 探测成功执行后会记录证书详情。</UnknownState>
          ) : (
            <div className="stack">
              {certificates.map((cert, index) => (
                <dl key={index} className="dl">
                  <dt>主体</dt>
                  <dd className="mono">{cert.subject ?? '—'}</dd>
                  <dt>签发者</dt>
                  <dd className="mono">{cert.issuer ?? '—'}</dd>
                  <dt>到期时间</dt>
                  <dd>{formatDateTime(cert.not_after)}</dd>
                  <dt>剩余天数</dt>
                  <dd>
                    <DomainExpiry days={cert.days_left} />
                  </dd>
                  <dt>检查于</dt>
                  <dd>
                    <TimeAgo value={cert.checked_at} />
                  </dd>
                </dl>
              ))}
            </div>
          )}
        </div>
      </div>
      <div className="card">
        <div className="card-header">
          <h3 className="card-title">域名注册</h3>
        </div>
        <div className="card-body">
          {!domain ? (
            <UnknownState>此探测没有可识别的域名，无法查询注册到期时间。</UnknownState>
          ) : (
            <dl className="dl">
              <dt>域名</dt>
              <dd className="mono">{domain.domain}</dd>
              <dt>到期时间</dt>
              <dd>{domain.expires_at ? formatDateTime(domain.expires_at) : <span className="faint">未知</span>}</dd>
              <dt>剩余天数</dt>
              <dd>
                <DomainExpiry days={domain.days_left} />
              </dd>
              <dt>最近查询</dt>
              <dd>
                <TimeAgo value={domain.checked_at} />
              </dd>
              {domain.error && (
                <>
                  <dt>查询错误</dt>
                  <dd className="field-error">{domain.error}</dd>
                </>
              )}
            </dl>
          )}
        </div>
      </div>
    </div>
  )
}
