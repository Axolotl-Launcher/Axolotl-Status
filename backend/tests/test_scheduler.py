"""End-to-end scheduler iteration tests against the local HTTP target."""

import asyncio
from datetime import UTC, datetime

import pytest
from asgiref.sync import sync_to_async
from django.db import connections

from apps.heartbeats.models import Heartbeat
from apps.probes.enums import ProbeType, Status
from apps.probes.models import Probe
from engine.clock import Clock
from engine.scheduler import Scheduler, WorkerStats

# sync_to_async worker threads need committed data and connection cleanup.
pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def _close_worker_connections():
    yield

    async def close():
        await sync_to_async(connections.close_all, thread_sensitive=True)()

    asyncio.run(close())


async def _create_probe(url):
    return await sync_to_async(Probe.objects.create)(
        name="scheduler-e2e",
        type=ProbeType.HTTP,
        interval=60,
        timeout=5,
        confirmation_k=2,
        options={"url": url},
    )


async def test_scheduler_iteration_persists_success(http_server_url):
    probe = await _create_probe(f"{http_server_url}/ok")
    scheduler = Scheduler(Clock(), WorkerStats())
    started = datetime.now(UTC).replace(microsecond=0)

    interval = await scheduler._run_once(probe, started)

    assert interval == 60
    saved = await sync_to_async(Probe.objects.get)(pk=probe.id)
    assert saved.status == Status.UP
    heartbeat = await sync_to_async(Heartbeat.objects.get)(probe_id=probe.id)
    assert heartbeat.status == Status.UP
    assert heartbeat.latency_ms is not None
    assert heartbeat.important is True


async def test_scheduler_iteration_marks_failure_pending(http_server_url):
    probe = await _create_probe(f"{http_server_url}/fail")
    scheduler = Scheduler(Clock(), WorkerStats())
    started = datetime.now(UTC).replace(microsecond=0)

    await scheduler._run_once(probe, started)

    saved = await sync_to_async(Probe.objects.get)(pk=probe.id)
    assert saved.status == Status.PENDING
    assert saved.confirmation_count == 1
    heartbeat = await sync_to_async(Heartbeat.objects.get)(probe_id=probe.id)
    assert heartbeat.status == Status.PENDING
    assert heartbeat.error_class == "http_status"
    assert heartbeat.http_status == 503
