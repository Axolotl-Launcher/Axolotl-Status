"""Incident escalation and lifecycle tests."""

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import APIToken, Role
from apps.incidents.models import IncidentComponent
from apps.probes.enums import EpisodeState, ProbeType
from apps.probes.models import Episode, Probe
from apps.statuspage.models import Component, Page

pytestmark = pytest.mark.django_db


def editor_client():
    user = get_user_model().objects.create_user("incident-editor", password="a-long-test-password")
    user.profile.role = Role.EDITOR
    user.profile.save(update_fields=["role"])
    _, token = APIToken.issue(user=user, name="editor", scopes=["read", "write"])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
    return client


def test_escalate_publish_and_resolve_incident():
    now = timezone.now().replace(microsecond=0)
    probe = Probe.objects.create(
        name="orders", type=ProbeType.HTTP, interval=60, options={"url": "https://orders.test"}
    )
    episode = Episode.objects.create(
        probe=probe,
        state=EpisodeState.OPEN,
        started_at=now,
        state_changed_at=now,
        cause_error_class="timeout",
    )
    page = Page.objects.create(slug="status", name="Status", visibility="public")
    component = Component.objects.create(page=page, name="Orders")
    client = editor_client()

    escalate = client.post(
        f"/api/v1/episodes/{episode.id}/escalate",
        {
            "title": "Orders down",
            "severity": "High",
            "component_ids": [component.id],
            "component_status": "partial_outage",
        },
        format="json",
    )

    assert escalate.status_code == 200, escalate.content
    incident_id = escalate.json()["id"]
    episode.refresh_from_db()
    assert episode.incident_id == incident_id
    assert IncidentComponent.objects.filter(incident_id=incident_id).count() == 1

    publish = client.post(f"/api/v1/incidents/{incident_id}/publish", {}, format="json")
    assert publish.status_code == 200
    assert publish.json()["is_public"] is True

    status_bar = client.get("/api/v1/status-bar")
    assert status_bar.json()["open_incidents"] == 1

    resolve = client.post(f"/api/v1/incidents/{incident_id}/resolve", {}, format="json")
    assert resolve.status_code == 200
    assert resolve.json()["stage"] == "resolved"

    status_bar = client.get("/api/v1/status-bar")
    assert status_bar.json()["open_incidents"] == 0
