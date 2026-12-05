"""Versioned API routes."""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.accounts.views import (
    APITokenViewSet,
    CsrfView,
    LoginView,
    LogoutView,
    MeView,
    PasswordChangeView,
)
from apps.incidents.views import AutoEscalationRuleViewSet, IncidentViewSet
from apps.probes.views import (
    ArtifactDownloadView,
    EpisodeViewSet,
    HealthView,
    ProbeViewSet,
    StatusBarView,
    TagViewSet,
)
from apps.statuspage.views import ComponentViewSet, StatusPageViewSet

router = DefaultRouter(trailing_slash=False)
router.register("probes", ProbeViewSet, basename="probe")
router.register("episodes", EpisodeViewSet, basename="episode")
router.register("tags", TagViewSet, basename="tag")
router.register("auth/tokens", APITokenViewSet, basename="api-token")
router.register("status-pages", StatusPageViewSet, basename="status-page")
router.register("components", ComponentViewSet, basename="component")
router.register("incidents", IncidentViewSet, basename="incident")
router.register("auto-escalation-rules", AutoEscalationRuleViewSet, basename="auto-escalation-rule")

urlpatterns = [
    path("auth/csrf", CsrfView.as_view(), name="auth-csrf"),
    path("auth/login", LoginView.as_view(), name="auth-login"),
    path("auth/logout", LogoutView.as_view(), name="auth-logout"),
    path("auth/me", MeView.as_view(), name="auth-me"),
    path("auth/password", PasswordChangeView.as_view(), name="auth-password"),
    path("status-bar", StatusBarView.as_view(), name="status-bar"),
    path("health", HealthView.as_view(), name="health"),
    path(
        "artifacts/<int:pk>/download",
        ArtifactDownloadView.as_view(),
        name="artifact-download",
    ),
    path("", include(router.urls)),
]
