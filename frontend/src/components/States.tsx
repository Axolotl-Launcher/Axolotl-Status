import { AlertTriangle, CircleHelp, Inbox, RefreshCw } from 'lucide-react'
import type { ReactNode } from 'react'
import { errorMessage } from '../api/client'
import { formatDateTime, formatRelative } from '../lib/format'
import { Button } from './Button'

export function LoadingBlock({ label = '加载中…' }: { label?: string }) {
  return (
    <div className="loading-block" role="status">
      <span className="spinner" aria-hidden />
      {label}
    </div>
  )
}

export function EmptyState({ icon, title, description, action }: { icon?: ReactNode; title: string; description?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      <div className="empty-icon">{icon ?? <Inbox />}</div>
      <div className="empty-title">{title}</div>
      {description && <div className="empty-desc">{description}</div>}
      {action}
    </div>
  )
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <EmptyState
      icon={<AlertTriangle />}
      title="加载失败"
      description={errorMessage(error)}
      action={
        onRetry && (
          <Button size="sm" icon={<RefreshCw />} onClick={onRetry}>
            重试
          </Button>
        )
      }
    />
  )
}

/** No data / blind spot — always explicit, never rendered as healthy. */
export function UnknownState({ children }: { children: ReactNode }) {
  return (
    <div className="unknown-state">
      <CircleHelp size={16} aria-hidden />
      <span>{children}</span>
    </div>
  )
}

export function StaleBanner({ generatedAt, timeZone, children }: { generatedAt: string; timeZone?: string; children?: ReactNode }) {
  return (
    <div className="banner banner-warning" role="status">
      <AlertTriangle aria-hidden />
      <div>
        <strong>数据可能不是最新的</strong>，数据更新于 {formatDateTime(generatedAt, timeZone, true)}（{formatRelative(generatedAt)}）。
        {children}
      </div>
    </div>
  )
}
