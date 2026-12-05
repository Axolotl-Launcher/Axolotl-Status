"""Public status page routes (anonymous)."""

from django.urls import path

from apps.statuspage.views import (
    PublicConfirmView,
    PublicPageView,
    PublicSubscribeView,
    PublicUnsubscribeView,
)

urlpatterns = [
    path("pages/<slug:slug>", PublicPageView.as_view(), name="public-page"),
    path(
        "pages/<slug:slug>/subscribers",
        PublicSubscribeView.as_view(),
        name="public-subscribe",
    ),
    path(
        "subscriptions/confirm/<str:token>",
        PublicConfirmView.as_view(),
        name="public-confirm",
    ),
    path(
        "subscriptions/unsubscribe/<str:token>",
        PublicUnsubscribeView.as_view(),
        name="public-unsubscribe",
    ),
]
