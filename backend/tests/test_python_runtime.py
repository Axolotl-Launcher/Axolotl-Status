"""Python probe runtime tests using the real subprocess and virtualenv."""

import asyncio
from datetime import UTC, datetime

import pytest
from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.db import connections
from rest_framework.test import APIClient

from apps.accounts.models import APIToken, Role
from apps.probes.enums import ProbeType
from apps.probes.models import Artifact, Probe, ScriptVersion
from engine.executors import ExecContext, get_executor

pytestmark = pytest.mark.django_db(transaction=True)

SOURCE_OK = """
def handler(event, context):
    return {
        "status": "up",
        "latency_ms": 12,
        "assertions": [
            {"name": "always", "expected": True, "actual": True,
             "passed": True, "severity": "fatal"}
        ],
        "metrics": {"answer": 42},
    }
"""

SOURCE_RAISES = """
def handler(event, context):
    raise RuntimeError("boom")
"""

SOURCE_DOWN = """
def handler(event, context):
    return {"status": "down", "assertions": [
        {"name": "x", "expected": 1, "actual": 2, "passed": False, "severity": "fatal"}
    ]}
"""

SOURCE_SLEEP = """
import time

def handler(event, context):
    time.sleep(10)
    return {"status": "up"}
"""

SOURCE_ARTIFACT = """
from pathlib import Path

def handler(event, context):
    Path(context["artifact_dir"], "trace.txt").write_text("hello")
    return {"status": "up"}
"""


@pytest.fixture(autouse=True)
def _close_worker_connections():
    yield

    async def close():
        await sync_to_async(connections.close_all, thread_sensitive=True)()

    asyncio.run(close())


def make_probe(source, timeout_seconds=10):
    probe = Probe.objects.create(
        name="python-probe",
        type=ProbeType.PYTHON,
        interval=60,
        timeout=10,
        options={},
    )
    version = ScriptVersion.objects.create(
        probe=probe,
        version=1,
        source=source,
        sha256="0" * 64,
        timeout_seconds=timeout_seconds,
    )
    probe.current_script_version = version.version
    probe.save(update_fields=["current_script_version"])
    return probe


def execute(probe, timeout=10):
    context = ExecContext(
        probe=probe,
        checked_at=datetime.now(UTC),
        timeout_seconds=timeout,
        secrets={},
    )
    return asyncio.run(get_executor(ProbeType.PYTHON).execute(context))


def test_python_script_returns_structured_result():
    probe = make_probe(SOURCE_OK)

    result = execute(probe)

    assert result.ok is True
    assert result.payload["metrics"] == {"answer": 42}
    assert result.payload["script_version"] == 1


def test_python_script_exception_is_reported():
    probe = make_probe(SOURCE_RAISES)

    result = execute(probe)

    assert result.ok is False
    assert result.error_class == "script_exception"
    assert "boom" in result.msg


def test_python_script_reported_down():
    probe = make_probe(SOURCE_DOWN)

    result = execute(probe)

    assert result.ok is False
    assert result.error_class == "assertion"


def test_python_script_timeout_is_killed():
    probe = make_probe(SOURCE_SLEEP, timeout_seconds=1)

    result = execute(probe, timeout=5)

    assert result.ok is False
    assert result.error_class == "timeout"


def test_python_script_artifacts_are_archived():
    probe = make_probe(SOURCE_ARTIFACT)

    result = execute(probe)

    assert result.ok is True
    assert len(result.payload["artifacts"]) == 1
    assert Artifact.objects.filter(probe=probe).count() == 1


def _admin_client():
    user = get_user_model().objects.create_user("script-admin", password="a-long-test-password")
    user.profile.role = Role.ADMIN
    user.profile.save(update_fields=["role"])
    _, plaintext = APIToken.issue(user=user, name="admin", scopes=["read", "write"])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {plaintext}")
    return client


def test_script_versions_api_create_and_rollback():
    probe = Probe.objects.create(name="python-api", type=ProbeType.PYTHON, interval=60, options={})
    client = _admin_client()

    first = client.post(
        f"/api/v1/probes/{probe.id}/script-versions",
        {"source": SOURCE_OK, "note": "first"},
        format="json",
    )
    second = client.post(
        f"/api/v1/probes/{probe.id}/script-versions",
        {"source": SOURCE_OK + "\n# v2\n", "note": "second"},
        format="json",
    )

    assert first.status_code == 201
    assert second.status_code == 201
    probe.refresh_from_db()
    assert probe.current_script_version == 2

    # GET and POST share the URL; GET must not be shadowed by the POST route.
    listed = client.get(f"/api/v1/probes/{probe.id}/script-versions")
    assert listed.status_code == 200, listed.content
    assert [item["version"] for item in listed.json()] == [2, 1]

    rollback = client.post(
        f"/api/v1/probes/{probe.id}/script-versions/1/rollback", {}, format="json"
    )
    assert rollback.status_code == 200
    probe.refresh_from_db()
    assert probe.current_script_version == 1


def test_editor_cannot_create_script_versions_but_can_list_them():
    from tests.test_incidents import editor_client

    probe = Probe.objects.create(name="python-acl", type=ProbeType.PYTHON, interval=60, options={})
    client = editor_client()

    assert client.get(f"/api/v1/probes/{probe.id}/script-versions").status_code == 200
    created = client.post(
        f"/api/v1/probes/{probe.id}/script-versions", {"source": SOURCE_OK}, format="json"
    )
    assert created.status_code == 403
