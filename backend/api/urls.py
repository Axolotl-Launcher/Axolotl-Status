"""Versioned API routes."""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from api.admin_views import (
    AdminSettingsView,
    AdminSMTPTestView,
    AdminSMTPView,
    AdminUserViewSet,
    AuditLogViewSet,
    CleanupLogsView,
    CleanupRunView,
    WorkerStatusView,
)
from apps.accounts.views import (
    APITokenViewSet,
    AuthProvidersView,
    CsrfView,
    GitHubLinkView,
    GitHubLoginCallbackView,
    GitHubLoginStartView,
    LoginView,
    LogoutView,
    MeView,
    PasswordChangeView,
)
from apps.incidents.views import AutoEscalationRuleViewSet, IncidentViewSet
from apps.notifications.views import NotificationChannelViewSet, OutboxViewSet
from apps.probes.views import (
    ArtifactDownloadView,
    EpisodeViewSet,
    HealthView,
    MaintenanceViewSet,
    ProbeViewSet,
    StatusBarView,
    TagViewSet,
)
from apps.statuspage.views import ComponentViewSet, StatusPageViewSet

router = DefaultRouter(trailing_slash=False)
router.register("probes", ProbeViewSet, basename="probe")
router.register("episodes", EpisodeViewSet, basename="episode")
router.register("tags", TagViewSet, basename="tag")
router.register("maintenances", MaintenanceViewSet, basename="maintenance")
router.register("auth/tokens", APITokenViewSet, basename="api-token")
router.register("status-pages", StatusPageViewSet, basename="status-page")
router.register("components", ComponentViewSet, basename="component")
router.register("incidents", IncidentViewSet, basename="incident")
router.register("auto-escalation-rules", AutoEscalationRuleViewSet, basename="auto-escalation-rule")
router.register(
    "admin/notification-channels",
    NotificationChannelViewSet,
    basename="notification-channel",
)
router.register("admin/outbox", OutboxViewSet, basename="outbox")
router.register("admin/users", AdminUserViewSet, basename="admin-user")
router.register("admin/audit-logs", AuditLogViewSet, basename="audit-log")

urlpatterns = [
    path("auth/csrf", CsrfView.as_view(), name="auth-csrf"),
    path("auth/providers", AuthProvidersView.as_view(), name="auth-providers"),
    path("auth/github/start", GitHubLoginStartView.as_view(), name="auth-github-start"),
    path("auth/github/link", GitHubLinkView.as_view(), name="auth-github-link"),
    path("auth/github/callback", GitHubLoginCallbackView.as_view(), name="auth-github-callback"),
    path("auth/login", LoginView.as_view(), name="auth-login"),
    path("auth/logout", LogoutView.as_view(), name="auth-logout"),
    path("auth/me", MeView.as_view(), name="auth-me"),
    path("auth/password", PasswordChangeView.as_view(), name="auth-password"),
    path("admin/settings", AdminSettingsView.as_view(), name="admin-settings"),
    path("admin/smtp", AdminSMTPView.as_view(), name="admin-smtp"),
    path("admin/smtp/test", AdminSMTPTestView.as_view(), name="admin-smtp-test"),
    path("admin/cleanup/run", CleanupRunView.as_view(), name="admin-cleanup-run"),
    path("admin/cleanup/logs", CleanupLogsView.as_view(), name="admin-cleanup-logs"),
    path("admin/worker", WorkerStatusView.as_view(), name="admin-worker"),
    path("status-bar", StatusBarView.as_view(), name="status-bar"),
    path("health", HealthView.as_view(), name="health"),
    path(
        "artifacts/<int:pk>/download",
        ArtifactDownloadView.as_view(),
        name="artifact-download",
    ),
    path("", include(router.urls)),
]
