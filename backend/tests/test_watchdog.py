"""Integration tests for the push lateness watchdog."""

import asyncio
from datetime import timedelta

import pytest
from asgiref.sync import sync_to_async
from django.db import connections
from django.utils import timezone

from apps.heartbeats.models import Heartbeat
from apps.probes.enums import ProbeType, Status
from apps.probes.models import Probe
from engine.watchdog import push_watchdog_tick

# The watchdog uses sync_to_async worker threads, which need committed data
# and their own connection cleanup.
pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def _close_worker_connections():
    yield

    async def close():
        await sync_to_async(connections.close_all, thread_sensitive=True)()

    asyncio.run(close())


def make_push_probe(**kwargs):
    return Probe.objects.create(
        name="push-watchdog",
        type=ProbeType.PUSH,
        interval=60,
        confirmation_k=1,
        **kwargs,
    )


def test_late_push_probe_is_marked_down():
    now = timezone.now().replace(microsecond=0)
    probe = make_push_probe(last_heartbeat_at=now - timedelta(seconds=120))

    written = asyncio.run(push_watchdog_tick(now))

    assert written == 1
    probe.refresh_from_db()
    assert probe.status == Status.DOWN
    heartbeat = Heartbeat.objects.get(probe_id=probe.id)
    assert heartbeat.status == Status.DOWN
    assert heartbeat.error_class == "timeout"
    assert heartbeat.duration == 120


def test_fresh_push_probe_is_not_late():
    now = timezone.now().replace(microsecond=0)
    probe = make_push_probe(last_heartbeat_at=now - timedelta(seconds=10))

    written = asyncio.run(push_watchdog_tick(now))

    assert written == 0
    probe.refresh_from_db()
    assert probe.status == Status.PENDING
    assert Heartbeat.objects.filter(probe_id=probe.id).count() == 0


def test_first_deadline_is_one_interval_after_creation():
    probe = make_push_probe()
    created_at = probe.created_at.replace(microsecond=0)

    assert asyncio.run(push_watchdog_tick(created_at + timedelta(seconds=30))) == 0
    assert asyncio.run(push_watchdog_tick(created_at + timedelta(seconds=62))) == 1
