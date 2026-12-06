import type { ReactNode } from 'react'
import { NavLink, Route, Routes } from 'react-router'
import { useAuth } from '../../auth/AuthContext'
import { Topbar } from '../../components/AppShell'
import { AccountSection } from './AccountSection'
import { AuditSection } from './AuditSection'
import { ChannelsSection } from './ChannelsSection'
import { EscalationSection } from './EscalationSection'
import { OutboxSection } from './OutboxSection'
import { RetentionSection } from './RetentionSection'
import { SmtpSection } from './SmtpSection'
import { Forbidden } from './shared'
import { TokensSection } from './TokensSection'
import { UsersSection } from './UsersSection'
import { WorkerSection } from './WorkerSection'

const PERSONAL = [
  { to: '/app/settings', label: '账号与安全', end: true },
  { to: '/app/settings/tokens', label: 'API Token' },
]

const ADMIN = [
  { to: '/app/settings/users', label: '用户' },
  { to: '/app/settings/channels', label: '通知渠道' },
  { to: '/app/settings/smtp', label: '邮件发信 (SMTP)' },
  { to: '/app/settings/escalation', label: '自动升级规则' },
  { to: '/app/settings/retention', label: '数据保留与清理' },
  { to: '/app/settings/worker', label: 'Worker 节点' },
  { to: '/app/settings/audit', label: '审计日志' },
  { to: '/app/settings/outbox', label: '通知发件箱' },
]

export function SettingsPage() {
  const { user } = useAuth()
  // Every /api/v1/admin/* endpoint requires the admin role.
  const isAdmin = user?.role === 'admin'
  const admin = (node: ReactNode) => (isAdmin ? node : <Forbidden />)

  return (
    <>
      <Topbar title="设置" />
      <div className="content">
        <div className="settings-layout">
          <nav className="settings-nav" aria-label="设置导航">
            <div className="settings-nav-group">个人</div>
            {PERSONAL.map((item) => (
              <NavLink key={item.to} to={item.to} end={item.end} className="settings-nav-link">
                {item.label}
              </NavLink>
            ))}
            {isAdmin && (
              <>
                <div className="settings-nav-group">管理</div>
                {ADMIN.map((item) => (
                  <NavLink key={item.to} to={item.to} className="settings-nav-link">
                    {item.label}
                  </NavLink>
                ))}
              </>
            )}
          </nav>
          <div className="settings-main">
            <Routes>
              <Route index element={<AccountSection />} />
              <Route path="tokens" element={<TokensSection />} />
              <Route path="users" element={admin(<UsersSection />)} />
              <Route path="channels" element={admin(<ChannelsSection />)} />
              <Route path="smtp" element={admin(<SmtpSection />)} />
              <Route path="escalation" element={admin(<EscalationSection />)} />
              <Route path="retention" element={admin(<RetentionSection />)} />
              <Route path="worker" element={admin(<WorkerSection />)} />
              <Route path="audit" element={admin(<AuditSection />)} />
              <Route path="outbox" element={admin(<OutboxSection />)} />
              <Route path="*" element={<AccountSection />} />
            </Routes>
          </div>
        </div>
      </div>
    </>
  )
}
