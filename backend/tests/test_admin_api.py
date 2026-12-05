"""Admin API tests: settings, cleanup, users, bulk actions, maintenance."""

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import APIToken, AuditLog, Role
from apps.heartbeats.models import RetentionConfig
from apps.probes.enums import ProbeType
from apps.probes.models import Probe

pytestmark = pytest.mark.django_db


def admin_client():
    user = get_user_model().objects.create_user("admin-api", password="a-long-test-password")
    user.profile.role = Role.ADMIN
    user.profile.save(update_fields=["role"])
    _, token = APIToken.issue(user=user, name="admin", scopes=["read", "write"])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
    return client


def test_admin_settings_roundtrip():
    client = admin_client()

    get_response = client.get("/api/v1/admin/settings")
    patch_response = client.patch("/api/v1/admin/settings", {"heartbeat_days": 14}, format="json")

    assert get_response.status_code == 200
    assert patch_response.status_code == 200
    assert patch_response.json()["heartbeat_days"] == 14
    assert RetentionConfig.load().heartbeat_days == 14
    assert AuditLog.objects.filter(action="settings.retention.updated").exists()


def test_cleanup_run_and_logs():
    client = admin_client()

    run = client.post("/api/v1/admin/cleanup/run", {}, format="json")
    logs = client.get("/api/v1/admin/cleanup/logs")

    assert run.status_code == 202
    assert logs.status_code == 200
    assert len(logs.json()) >= 1
    assert AuditLog.objects.filter(action="cleanup.run").exists()


def test_admin_user_create_and_role_update():
    client = admin_client()

    create = client.post(
        "/api/v1/admin/users",
        {"username": "ops-user", "password": "a-long-password-123", "role": "editor"},
        format="json",
    )
    assert create.status_code == 201, create.content
    user = get_user_model().objects.get(username="ops-user")
    assert user.profile.role == "editor"

    update = client.patch(f"/api/v1/admin/users/{user.id}", {"role": "viewer"}, format="json")
    assert update.status_code == 200
    user.profile.refresh_from_db()
    assert user.profile.role == "viewer"


def test_bulk_pause():
    client = admin_client()
    probe = Probe.objects.create(
        name="bulk-probe",
        type=ProbeType.HTTP,
        interval=60,
        options={"url": "https://bulk.test"},
    )

    response = client.post(
        "/api/v1/probes/bulk",
        {"action": "pause", "ids": [probe.id]},
        format="json",
    )

    assert response.status_code == 200
    assert response.json()["updated"] == 1
    probe.refresh_from_db()
    assert probe.paused is True


def test_maintenance_crud_and_active():
    client = admin_client()
    now = timezone.now()

    create = client.post(
        "/api/v1/maintenances",
        {
            "name": "deploy window",
            "strategy": "single",
            "start_at": (now - timedelta(hours=1)).isoformat(),
            "end_at": (now + timedelta(hours=1)).isoformat(),
            "probes": [],
        },
        format="json",
    )
    active = client.get("/api/v1/maintenances/active")

    assert create.status_code == 201, create.content
    assert active.status_code == 200
    assert len(active.json()["maintenances"]) == 1
