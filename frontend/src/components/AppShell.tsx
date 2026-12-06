import { useQuery } from '@tanstack/react-query'
import {
  Activity,
  AlertOctagon,
  CalendarClock,
  ChevronsUpDown,
  Globe,
  KeyRound,
  LayoutDashboard,
  LogOut,
  Search,
  Settings,
  Siren,
  WifiOff,
} from 'lucide-react'
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Link, NavLink, Outlet, useNavigate } from 'react-router'
import { POLL } from '../api/hooks'
import { fetchers, keys } from '../api/queries'
import { useAuth } from '../auth/AuthContext'
import { formatDateTime, formatRelative } from '../lib/format'
import { ROLE_LABEL } from '../lib/status'
import { BrandLogo } from './BrandLogo'
import { ThemeToggle } from './ThemeToggle'

const TopbarContext = createContext<HTMLElement | null>(null)

export function useStatusBar() {
  return useQuery({ queryKey: keys.statusBar, queryFn: ({ signal }) => fetchers.statusBar({ signal }), refetchInterval: POLL.statusBar })
}

export function AppShell() {
  const [slot, setSlot] = useState<HTMLElement | null>(null)
  return (
    <div className="shell">
      <Sidebar />
      <div className="main">
        <header className="topbar">
          <div ref={setSlot} style={{ display: 'contents' }} />
          <GlobalSearch />
        </header>
        <GlobalBanners />
        <TopbarContext.Provider value={slot}>
          <Outlet />
        </TopbarContext.Provider>
      </div>
    </div>
  )
}

/** Pages render their title and primary actions into the shared 64px top bar. */
export function Topbar({ title, actions }: { title: ReactNode; actions?: ReactNode }) {
  const slot = useContext(TopbarContext)
  useEffect(() => {
    if (typeof title === 'string') document.title = `${title} · Axolotl Status`
  }, [title])
  if (!slot) return null
  return createPortal(
    <>
      <div className="topbar-title">{title}</div>
      {actions && <div className="topbar-actions" style={{ order: 2 }}>{actions}</div>}
    </>,
    slot,
  )
}

export function Breadcrumb({ items }: { items: Array<{ label: ReactNode; to?: string }> }) {
  return (
    <nav className="breadcrumb" aria-label="面包屑">
      {items.map((item, index) => (
        <span key={index} className="row" style={{ gap: 6, minWidth: 0 }}>
          {index > 0 && <span className="faint">/</span>}
          {item.to ? <Link to={item.to}>{item.label}</Link> : <span className="current truncate">{item.label}</span>}
        </span>
      ))}
    </nav>
  )
}

function Sidebar() {
  const { user, logout } = useAuth()
  const bar = useStatusBar().data
  const [menuOpen, setMenuOpen] = useState(false)
  const menuRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!menuOpen) return
    const close = (event: MouseEvent) => !menuRef.current?.contains(event.target as Node) && setMenuOpen(false)
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [menuOpen])

  const navItems: Array<{ to: string; label: string; icon: ReactNode; badge?: number; tone?: 'danger' | 'warning'; end?: boolean }> = [
    { to: '/app', label: '总览', icon: <LayoutDashboard />, end: true },
    { to: '/app/probes', label: '探测', icon: <Activity />, badge: bar?.failing_probes, tone: 'danger' },
    { to: '/app/episodes', label: 'Episodes', icon: <AlertOctagon />, badge: bar?.unconfirmed_episodes, tone: 'warning' },
    { to: '/app/incidents', label: '事故', icon: <Siren />, badge: bar?.open_incidents, tone: 'danger' },
    { to: '/app/status-pages', label: '状态页', icon: <Globe /> },
    { to: '/app/maintenances', label: '维护', icon: <CalendarClock /> },
    { to: '/app/settings', label: '设置', icon: <Settings /> },
  ]

  return (
    <aside className="sidebar">
      <div className="workspace">
        <BrandLogo className="workspace-logo" />
        <div style={{ minWidth: 0 }}>
          <div className="workspace-name">Axolotl Status</div>
          <div className="workspace-sub">监测与事故</div>
        </div>
        <ThemeToggle className="btn btn-ghost btn-sm btn-icon workspace-theme" />
      </div>
      <nav className="nav" aria-label="主导航">
        {navItems.map((item) => (
          <NavLink key={item.to} to={item.to} end={item.end} className="nav-link">
            {item.icon}
            {item.label}
            {!!item.badge && <span className={`nav-badge is-${item.tone}`}>{item.badge}</span>}
          </NavLink>
        ))}
      </nav>
      <div className="user-menu" ref={menuRef}>
        <button type="button" className="user-button" aria-haspopup="menu" aria-expanded={menuOpen} onClick={() => setMenuOpen((v) => !v)}>
          <span className="avatar">{user?.username.slice(0, 1).toUpperCase()}</span>
          <span style={{ flex: 1, minWidth: 0 }}>
            <span className="user-name truncate" style={{ display: 'block' }}>
              {user?.username}
            </span>
            <span className="user-role">{ROLE_LABEL[user?.role ?? ''] ?? user?.role}</span>
          </span>
          <ChevronsUpDown size={14} className="faint" />
        </button>
        {menuOpen && (
          <div className="menu" role="menu">
            <Link to="/app/settings" className="menu-item" role="menuitem" onClick={() => setMenuOpen(false)}>
              <KeyRound />
              账号与 API Token
            </Link>
            <div className="menu-sep" />
            <button type="button" className="menu-item" role="menuitem" onClick={() => void logout()}>
              <LogOut />
              退出登录
            </button>
          </div>
        )}
      </div>
    </aside>
  )
}

function GlobalSearch() {
  const navigate = useNavigate()
  const [value, setValue] = useState('')
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement
      if (event.key === '/' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName) && !target.isContentEditable) {
        event.preventDefault()
        inputRef.current?.focus()
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])

  return (
    <form
      className="topbar-search search-input"
      role="search"
      style={{ order: 1 }}
      onSubmit={(event) => {
        event.preventDefault()
        const q = value.trim()
        navigate(q ? `/app/probes?q=${encodeURIComponent(q)}` : '/app/probes')
        inputRef.current?.blur()
      }}
    >
      <Search aria-hidden />
      <input ref={inputRef} className="input" placeholder="搜索探测名称…" aria-label="搜索探测" value={value} onChange={(e) => setValue(e.target.value)} />
      <span className="kbd" style={{ position: 'absolute', right: 8 }} aria-hidden>
        /
      </span>
    </form>
  )
}

function GlobalBanners() {
  const statusBar = useStatusBar()
  const health = useQuery({ queryKey: keys.health, queryFn: ({ signal }) => fetchers.health({ signal }), refetchInterval: POLL.health })
  const bar = statusBar.data
  const banners: ReactNode[] = []

  if (bar?.node.status === 'down') {
    banners.push(
      <div key="node" className="banner banner-danger" role="alert">
        <WifiOff aria-hidden />
        <div>
          <strong>探测节点不可用，状态可能不是最新。</strong>
          {bar.node.last_seen_at ? ` 节点最后心跳 ${formatDateTime(bar.node.last_seen_at, undefined, true)}（${formatRelative(bar.node.last_seen_at)}）。` : ' 尚未收到任何节点心跳。'}
        </div>
      </div>,
    )
  }
  if (health.data && !health.data.database) {
    banners.push(
      <div key="db" className="banner banner-danger" role="alert">
        <AlertOctagon aria-hidden />
        <div>
          <strong>数据库连接异常。</strong> 页面数据可能无法更新。
        </div>
      </div>,
    )
  }
  if (statusBar.isError && !bar) {
    banners.push(
      <div key="bar" className="banner banner-warning" role="status">
        <AlertOctagon aria-hidden />
        <div>无法获取全局状态，正在重试…</div>
      </div>,
    )
  }
  if (bar?.stale) {
    banners.push(
      <div key="stale" className="banner banner-warning" role="status">
        <AlertOctagon aria-hidden />
        <div>状态数据已过期，数据更新于 {formatDateTime(bar.generated_at, undefined, true)}。</div>
      </div>,
    )
  }
  return <div className="global-banners">{banners}</div>
}
