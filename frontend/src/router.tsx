import type { ComponentType } from 'react'
import { createBrowserRouter, Link, Navigate, Outlet, useLocation, type RouteObject } from 'react-router'
import { AuthProvider, useAuth } from './auth/AuthContext'
import { AppShell } from './components/AppShell'
import { LoadingBlock } from './components/States'
import { ToastProvider } from './components/Toast'
import { LoginPage } from './pages/LoginPage'
import { NotFoundPage } from './pages/NotFoundPage'

/** Route-level code splitting: anonymous status page visitors never download the internal app. */
function page(load: () => Promise<Record<string, unknown>>, name: string): Pick<RouteObject, 'lazy'> {
  return { lazy: async () => ({ Component: (await load())[name] as ComponentType }) }
}

function subscriptionPage(kind: 'confirm' | 'unsubscribe'): Pick<RouteObject, 'lazy'> {
  return {
    lazy: async () => {
      const { SubscriptionResultPage } = await import('./pages/public/SubscriptionResultPage')
      return { Component: () => <SubscriptionResultPage kind={kind} /> }
    },
  }
}

function Root() {
  return (
    <ToastProvider>
      <AuthProvider>
        <Outlet />
      </AuthProvider>
    </ToastProvider>
  )
}

function RequireAuth() {
  const { user, loading } = useAuth()
  const location = useLocation()
  if (loading) return <LoadingBlock />
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent(location.pathname + location.search)}`} replace />
  return <AppShell />
}

/** Public routes skip the auth layer entirely: anonymous visitors never hit /auth/me. */
function PublicRoot() {
  return (
    <ToastProvider>
      <Outlet />
    </ToastProvider>
  )
}

const publicStatusPage = page(() => import('./pages/public/PublicStatusPage'), 'PublicStatusPage')

/** Old internal URLs (before the app moved under /app) keep working. */
function LegacyRedirect() {
  const location = useLocation()
  return <Navigate to={`/app${location.pathname}${location.search}${location.hash}`} replace />
}

function PublicNotFound() {
  return (
    <div className="pub-frame">
      <div className="pub-container">
        <div className="pub-failure">
          <h1 className="pub-failure-title">页面不存在</h1>
          <p className="pub-failure-desc">请检查链接是否正确。</p>
          <Link className="pub-btn pub-btn-secondary" to="/">
            查看服务状态
          </Link>
        </div>
      </div>
    </div>
  )
}

const LEGACY_PREFIXES = ['probes', 'episodes', 'incidents', 'status-pages', 'maintenances', 'settings']

export const router = createBrowserRouter([
  {
    // The site root is the public status page; the internal app lives under /app.
    element: <PublicRoot />,
    children: [
      { index: true, ...publicStatusPage },
      { path: 'status/:slug', ...publicStatusPage },
      { path: 'status/subscriptions/confirm/:token', ...subscriptionPage('confirm') },
      { path: 'status/subscriptions/unsubscribe/:token', ...subscriptionPage('unsubscribe') },
      ...LEGACY_PREFIXES.map((prefix) => ({ path: `${prefix}/*`, element: <LegacyRedirect /> })),
      { path: '*', element: <PublicNotFound /> },
    ],
  },
  {
    element: <Root />,
    children: [
      { path: '/login', element: <LoginPage /> },
      {
        path: '/app',
        element: <RequireAuth />,
        children: [
          { index: true, ...page(() => import('./pages/OverviewPage'), 'OverviewPage') },
          { path: 'probes', ...page(() => import('./pages/probes/ProbesPage'), 'ProbesPage') },
          { path: 'probes/new', ...page(() => import('./pages/probes/ProbeFormPage'), 'ProbeFormPage') },
          { path: 'probes/:id', ...page(() => import('./pages/probes/ProbeDetailPage'), 'ProbeDetailPage') },
          { path: 'probes/:id/edit', ...page(() => import('./pages/probes/ProbeFormPage'), 'ProbeFormPage') },
          { path: 'episodes', ...page(() => import('./pages/episodes/EpisodesPage'), 'EpisodesPage') },
          { path: 'incidents', ...page(() => import('./pages/incidents/IncidentsPage'), 'IncidentsPage') },
          { path: 'incidents/:id', ...page(() => import('./pages/incidents/IncidentDetailPage'), 'IncidentDetailPage') },
          { path: 'status-pages', ...page(() => import('./pages/statuspages/StatusPagesPage'), 'StatusPagesPage') },
          { path: 'status-pages/:id', ...page(() => import('./pages/statuspages/StatusPageDetailPage'), 'StatusPageDetailPage') },
          { path: 'maintenances', ...page(() => import('./pages/maintenances/MaintenancesPage'), 'MaintenancesPage') },
          { path: 'settings/*', ...page(() => import('./pages/settings/SettingsPage'), 'SettingsPage') },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
    ],
  },
])
