"""Retention cleanup tests against PostgreSQL."""

from datetime import UTC, datetime, timedelta
from datetime import time as dt_time

import pytest
from django.utils import timezone

from apps.heartbeats.models import CleanupLog, Heartbeat
from apps.heartbeats.partitions import (
    ensure_partitions,
    list_partitions,
    partition_name,
)
from apps.probes.enums import EpisodeState, ProbeType
from apps.probes.models import Episode, Probe
from engine.retention import run_cleanup

pytestmark = pytest.mark.django_db


def make_old_data(days_ago: int):
    today = timezone.now().date()
    old_day = today - timedelta(days=days_ago)
    ensure_partitions(days_ahead=0, today=old_day)
    probe = Probe.objects.create(name="retention-probe", type=ProbeType.HTTP, interval=60)
    at = datetime.combine(old_day, dt_time(hour=12), tzinfo=UTC)
    Heartbeat.objects.create(probe_id=probe.id, checked_at=at, status=1)
    return probe, old_day, at


def test_cleanup_drops_expired_partition():
    probe, old_day, _ = make_old_data(days_ago=40)

    log = run_cleanup(triggered_by="test", heartbeat_days=30)

    assert log is not None
    assert log.status == CleanupLog.Status.SUCCESS
    assert partition_name(old_day) not in list_partitions()
    assert not Heartbeat.objects.filter(probe_id=probe.id).exists()


def test_cleanup_skips_partition_with_open_episode():
    probe, old_day, at = make_old_data(days_ago=40)
    Episode.objects.create(
        probe=probe,
        state=EpisodeState.OPEN,
        started_at=at,
        state_changed_at=at,
        cause_error_class="timeout",
    )

    log = run_cleanup(triggered_by="test", heartbeat_days=30)

    assert log is not None
    assert partition_name(old_day) in log.partitions_skipped
    assert partition_name(old_day) in list_partitions()


def test_cleanup_creates_log():
    logs = CleanupLog.objects.count()
    log = run_cleanup(triggered_by="test", heartbeat_days=30)
    assert log is not None
    assert CleanupLog.objects.count() == logs + 1
