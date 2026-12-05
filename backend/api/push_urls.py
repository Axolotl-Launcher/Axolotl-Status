"""Public push ingestion routes."""

from django.urls import path

from apps.probes.views import PushIngestView

urlpatterns = [
    path("<str:token>", PushIngestView.as_view(), name="push-ingest"),
]
