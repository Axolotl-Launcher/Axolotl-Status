import { useQuery } from '@tanstack/react-query'
import { Download, FileBox } from 'lucide-react'
import { useState } from 'react'
import { downloadBlob } from '../../../api/client'
import { keys, fetchers } from '../../../api/queries'
import type { Artifact } from '../../../api/types'
import { Button } from '../../../components/Button'
import { EmptyState, ErrorState, LoadingBlock } from '../../../components/States'
import { useToast } from '../../../components/Toast'
import { formatBytes, formatDateTime } from '../../../lib/format'

export function ArtifactsTab({ probeId }: { probeId: number }) {
  const toast = useToast()
  const [downloading, setDownloading] = useState<number | null>(null)
  const query = useQuery({ queryKey: keys.probeSub(probeId, 'artifacts'), queryFn: ({ signal }) => fetchers.artifacts(probeId, { signal }) })

  // Authenticated binary: fetch + blob so the session cookie applies.
  const download = async (artifact: Artifact) => {
    setDownloading(artifact.id)
    try {
      await downloadBlob(`/api/v1/artifacts/${artifact.id}/download`, artifact.path.split('/').pop() || `artifact-${artifact.id}`)
    } catch (error) {
      toast.error(error)
    } finally {
      setDownloading(null)
    }
  }

  return (
    <div className="card card-flush">
      {query.isPending ? (
        <LoadingBlock />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : query.data.length === 0 ? (
        <EmptyState icon={<FileBox />} title="没有产物" description="开启「保存响应体」或脚本写出文件后，产物会出现在这里，并按保留期自动清理。" />
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>文件</th>
                <th style={{ width: 90 }}>类型</th>
                <th className="num" style={{ width: 90 }}>
                  大小
                </th>
                <th style={{ width: 150 }}>创建</th>
                <th style={{ width: 150 }}>过期</th>
                <th style={{ width: 90 }} />
              </tr>
            </thead>
            <tbody>
              {query.data.map((artifact) => (
                <tr key={artifact.id}>
                  <td style={{ maxWidth: 0 }}>
                    <div className="mono truncate" title={artifact.path}>
                      {artifact.path.split('/').pop()}
                    </div>
                    <div className="field-hint truncate" title={artifact.sha256}>
                      {artifact.content_type} · sha256 {artifact.sha256.slice(0, 12)}…
                    </div>
                  </td>
                  <td className="field-hint">{artifact.kind}</td>
                  <td className="num">{formatBytes(artifact.size)}</td>
                  <td className="tabular field-hint nowrap">{formatDateTime(artifact.created_at)}</td>
                  <td className="tabular field-hint nowrap">{formatDateTime(artifact.expires_at)}</td>
                  <td style={{ textAlign: 'right' }}>
                    <Button size="sm" icon={<Download />} loading={downloading === artifact.id} onClick={() => download(artifact)}>
                      下载
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
