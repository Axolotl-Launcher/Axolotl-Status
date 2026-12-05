"""Test-run worker processing against the local HTTP target."""

import asyncio

import pytest
from asgiref.sync import sync_to_async
from django.db import connections

from apps.probes.enums import ProbeType
from apps.probes.models import Probe
from apps.probes.models import TestRun as ProbeTestRun
from engine.clock import Clock
from engine.worker import process_pending_test_runs

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def _close_worker_connections():
    yield

    async def close():
        await sync_to_async(connections.close_all, thread_sensitive=True)()

    asyncio.run(close())


async def test_pending_test_run_is_executed(http_server_url):
    probe = await sync_to_async(Probe.objects.create)(
        name="test-run-probe",
        type=ProbeType.HTTP,
        interval=60,
        timeout=5,
        options={"url": f"{http_server_url}/ok"},
    )
    run = await sync_to_async(ProbeTestRun.objects.create)(probe=probe)

    processed = await process_pending_test_runs(Clock())

    assert processed == 1
    stored = await sync_to_async(ProbeTestRun.objects.get)(pk=run.pk)
    assert stored.status == ProbeTestRun.Status.DONE
    assert stored.result["ok"] is True
    assert stored.result["http_status"] == 200
    assert stored.finished_at is not None
