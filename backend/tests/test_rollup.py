"""Rollup aggregation tests against PostgreSQL."""

import json
from datetime import timedelta

import pytest
from django.db import connection
from django.utils import timezone

from apps.heartbeats.models import Heartbeat
from apps.probes.enums import ProbeType, Status
from apps.probes.models import Probe
from engine.rollup import rollup

pytestmark = pytest.mark.django_db


@pytest.fixture
def probe():
    return Probe.objects.create(name="rollup-probe", type=ProbeType.HTTP, interval=60)


def insert_beat(probe, at, status, latency=None, error_class="none"):
    Heartbeat.objects.create(
        probe_id=probe.id,
        checked_at=at,
        status=int(status),
        latency_ms=latency,
        error_class=error_class,
        payload={},
    )


def fetch_row(probe, bucket):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT up_count, down_count, pending_count, maintenance_count,
                   total_count, latency_min, latency_max, p95, error_counts
            FROM heartbeats_rollup_minute
            WHERE probe_id = %s AND bucket = %s
            """,
            [probe.id, bucket],
        )
        return cursor.fetchone()


def test_rollup_minute_counts_and_p95(probe):
    bucket = timezone.now().replace(second=0, microsecond=0) - timedelta(minutes=5)
    insert_beat(probe, bucket + timedelta(seconds=1), Status.UP, 10)
    insert_beat(probe, bucket + timedelta(seconds=2), Status.UP, 20)
    insert_beat(probe, bucket + timedelta(seconds=3), Status.DOWN, None, "timeout")
    insert_beat(probe, bucket + timedelta(seconds=4), Status.MAINTENANCE)

    rollup("minute", bucket, bucket + timedelta(minutes=1))

    row = fetch_row(probe, bucket)
    assert row is not None
    assert row[0:5] == (2, 1, 0, 1, 4)
    assert row[5] == 10
    assert row[6] == 20
    assert row[7] == 20  # p95 of 10 and 20 is 19.5, rounded to 20
    error_counts = row[8] if isinstance(row[8], dict) else json.loads(row[8])
    assert error_counts == {"timeout": 1}


def test_rollup_upsert_absorbs_late_beats(probe):
    bucket = timezone.now().replace(second=0, microsecond=0) - timedelta(minutes=5)
    insert_beat(probe, bucket + timedelta(seconds=1), Status.UP, 10)
    rollup("minute", bucket, bucket + timedelta(minutes=1))

    insert_beat(probe, bucket + timedelta(seconds=2), Status.UP, 30)
    rollup("minute", bucket, bucket + timedelta(minutes=1))

    row = fetch_row(probe, bucket)
    assert row[0] == 2
    assert row[4] == 2
    assert row[6] == 30
