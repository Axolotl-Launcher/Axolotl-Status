"""Availability and latency calculation tests."""

from datetime import timedelta

import pytest
from django.db import connection
from django.utils import timezone

from apps.probes.enums import EpisodeState, ProbeType
from apps.probes.models import BlindSpot, Episode, Probe
from engine.availability import (
    availability_for_probes,
    heartbeat_availability,
    latency_series,
)

pytestmark = pytest.mark.django_db


def make_probe(name="availability"):
    return Probe.objects.create(name=name, type=ProbeType.HTTP, interval=60)


def test_episode_duration_availability_excludes_blind_spots():
    now = timezone.now().replace(microsecond=0)
    start = now - timedelta(hours=1)
    probe = make_probe()
    Episode.objects.create(
        probe=probe,
        state=EpisodeState.CLOSED,
        started_at=start + timedelta(minutes=10),
        state_changed_at=start + timedelta(minutes=10),
        ended_at=start + timedelta(minutes=40),
        cause_error_class="timeout",
    )
    BlindSpot.objects.create(
        probe=probe,
        started_at=start + timedelta(minutes=50),
        ended_at=now,
        reason="worker_down",
    )

    result = availability_for_probes([probe.id], start, now)[probe.id]

    assert result["down_seconds"] == 1800
    assert result["blind_seconds"] == 600
    assert result["value"] == 0.4
    assert result["display"] == "40.000%"


def test_heartbeat_availability_from_rollups():
    now = timezone.now()
    start = now - timedelta(hours=1)
    probe = make_probe()
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO heartbeats_rollup_minute
                (probe_id, bucket, up_count, down_count, pending_count,
                 maintenance_count, total_count)
            VALUES (%s, %s, 10, 2, 1, 3, 16)
            """,
            [probe.id, start],
        )

    result = heartbeat_availability(probe.id, start, now)

    assert result["up"] == 10
    assert result["value"] == 0.769
    assert result["display"] == "76.900%"


def test_latency_series_returns_rollup_buckets():
    now = timezone.now()
    start = now - timedelta(hours=2)
    probe = make_probe()
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO heartbeats_rollup_hour
                (probe_id, bucket, up_count, total_count, latency_min,
                 latency_avg, latency_max, p95)
            VALUES (%s, %s, 60, 60, 10, 15.5, 40, 30)
            """,
            [probe.id, start],
        )

    buckets = latency_series(probe.id, "hour", start, now)

    assert len(buckets) == 1
    assert buckets[0]["avg"] == 15.5
    assert buckets[0]["p95"] == 30
