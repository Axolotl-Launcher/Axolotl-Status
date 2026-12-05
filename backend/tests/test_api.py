"""API integration tests: token auth, probe creation and push ingestion."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import APIToken, Role
from apps.heartbeats.models import Heartbeat
from apps.probes.enums import EpisodeState, ProbeType, Status
from apps.probes.models import Episode, Probe
from apps.probes.tokens import generate_push_token

pytestmark = pytest.mark.django_db

User = get_user_model()


@pytest.fixture
def viewer_token():
    user = User.objects.create_user("viewer", password="a-long-test-password")
    user.profile.role = Role.VIEWER
    user.profile.save(update_fields=["role"])
    _, plaintext = APIToken.issue(user=user, name="read", scopes=["read"])
    return plaintext


@pytest.fixture
def editor_token():
    user = User.objects.create_user("editor", password="a-long-test-password")
    user.profile.role = Role.EDITOR
    user.profile.save(update_fields=["role"])
    _, plaintext = APIToken.issue(user=user, name="write", scopes=["read", "write"])
    return plaintext


def test_token_authentication_and_read_access(viewer_token):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {viewer_token}")

    response = client.get("/api/v1/probes")

    assert response.status_code == 200
    assert response.json()["results"] == []


def test_read_only_token_cannot_create_probe(editor_token):
    user = User.objects.get(username="editor")
    _, read_only = APIToken.issue(user=user, name="read-only", scopes=["read"])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {read_only}")

    response = client.post(
        "/api/v1/probes",
        {"name": "nope", "type": "http", "interval": 60, "options": {"url": "https://x.test"}},
        format="json",
    )

    assert response.status_code == 403


def test_editor_can_create_probe(editor_token):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {editor_token}")

    response = client.post(
        "/api/v1/probes",
        {
            "name": "orders-api",
            "type": "http",
            "interval": 60,
            "options": {"url": "https://orders.test/health"},
            "assertions": [{"source": "status_code", "operator": "in", "expected": ["200-299"]}],
        },
        format="json",
    )

    assert response.status_code == 201, response.content
    body = response.json()
    assert body["status"] == "pending"
    assert body["runtime"]["last_heartbeat_at"] is None


def test_credentials_are_rejected_in_options(editor_token):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {editor_token}")

    response = client.post(
        "/api/v1/probes",
        {
            "name": "leaky",
            "type": "postgres",
            "interval": 60,
            "options": {"hostname": "db.test", "port": 5432, "password": "plaintext"},
        },
        format="json",
    )

    assert response.status_code == 400


@pytest.fixture
def push_probe():
    probe = Probe.objects.create(
        name="push-integration",
        type=ProbeType.PUSH,
        interval=60,
        confirmation_k=2,
    )
    plaintext, digest, prefix = generate_push_token()
    probe.push_token_hash = digest
    probe.push_token_prefix = prefix
    probe.push_token_rotated_at = timezone.now()
    probe.save()
    return probe, plaintext


def test_push_rejects_unknown_token():
    response = APIClient().get("/api/push/not-a-token")

    assert response.status_code == 404


def test_push_ingest_and_duplicate_suppression(push_probe):
    probe, token = push_probe
    at = timezone.now().replace(microsecond=0)

    with patch("apps.probes.views.timezone.now", return_value=at):
        first = APIClient().get(f"/api/push/{token}", {"msg": "ok"})
        duplicate = APIClient().get(f"/api/push/{token}", {"msg": "again"})

    assert first.status_code == 200
    assert first.json()["ok"] is True
    assert duplicate.json()["duplicate"] is True
    assert Heartbeat.objects.filter(probe_id=probe.id).count() == 1

    probe.refresh_from_db()
    assert probe.status == Status.UP
    assert probe.last_heartbeat_at == at


def test_push_confirms_failure_and_creates_episode(push_probe):
    probe, token = push_probe
    started = timezone.now().replace(microsecond=0)
    client = APIClient()

    with patch("apps.probes.views.timezone.now", return_value=started):
        client.get(f"/api/push/{token}", {"status": "down", "msg": "job failed"})
    probe.refresh_from_db()
    assert probe.status == Status.PENDING
    assert Episode.objects.filter(probe=probe).count() == 0

    with patch("apps.probes.views.timezone.now", return_value=started + timedelta(seconds=60)):
        client.get(f"/api/push/{token}", {"status": "down", "msg": "still failing"})
    probe.refresh_from_db()
    episode = Episode.objects.get(probe=probe, state=EpisodeState.OPEN)
    assert probe.status == Status.DOWN
    assert episode.cause_error_class == "none"
    assert episode.started_at == started


def test_probe_secret_write_list_and_delete():
    from tests.test_incidents import editor_client

    client = editor_client()
    probe = client.post(
        "/api/v1/probes",
        {"name": "db", "type": "postgres", "options": {"hostname": "db.test", "port": 5432}},
        format="json",
    ).json()
    base = f"/api/v1/probes/{probe['id']}/secrets"

    # PUT and DELETE share the URL; PUT must not be shadowed by the DELETE route.
    written = client.put(f"{base}/db_password", {"value": "s3cret"}, format="json")
    assert written.status_code == 204, written.content
    listed = client.get(base).json()
    assert [item["key"] for item in listed] == ["db_password"]
    assert "s3cret" not in str(listed)

    assert client.delete(f"{base}/db_password").status_code == 204
    assert client.get(base).json() == []
