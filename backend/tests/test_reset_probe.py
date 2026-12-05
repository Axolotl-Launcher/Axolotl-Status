"""manage.py reset_probe."""

from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.utils import timezone

from apps.incidents.models import Incident, IncidentEpisode
from apps.probes.enums import EpisodeState, ProbeType, Status
from apps.probes.models import BlindSpot, Episode, Probe
from engine.persist import record_beat
from engine.state_machine import BeatOutcome

pytestmark = pytest.mark.django_db

TABLES = (
    "heartbeats_heartbeat",
    "heartbeats_rollup_minute",
    "heartbeats_rollup_hour",
    "heartbeats_rollup_day",
)


def make_failing_probe(name):
    probe = Probe.objects.create(
        name=name,
        type=ProbeType.HTTP,
        interval=60,
        confirmation_k=1,
        options={"url": "https://x.test"},
    )
    Probe.objects.filter(pk=probe.pk).update(created_at=timezone.now() - timedelta(days=3))
    record_beat(
        probe.id,
        BeatOutcome(
            checked_at=timezone.now().replace(microsecond=0), ok=False, error_class="config"
        ),
        msg="misconfigured",
    )
    with connection.cursor() as cursor:
        for table in TABLES[1:]:
            cursor.execute(
                f"INSERT INTO {table} (probe_id, bucket, up_count, down_count, pending_count,"  # noqa: S608
                " maintenance_count, total_count) VALUES (%s, %s, 0, 5, 0, 0, 5)",
                [probe.id, timezone.now() - timedelta(days=1)],
            )
    BlindSpot.objects.create(probe=probe, started_at=timezone.now(), reason="no_data")
    return probe


def rows(probe_id):
    with connection.cursor() as cursor:
        out = {}
        for table in TABLES:
            cursor.execute(f"SELECT count(*) FROM {table} WHERE probe_id = %s", [probe_id])  # noqa: S608
            out[table] = cursor.fetchone()[0]
    out["episodes"] = Episode.objects.filter(probe_id=probe_id).count()
    out["blind_spots"] = BlindSpot.objects.filter(probe_id=probe_id).count()
    return out


def test_dry_run_changes_nothing():
    probe = make_failing_probe("dry")
    before = rows(probe.id)
    out = StringIO()

    call_command("reset_probe", probe.id, stdout=out)

    assert rows(probe.id) == before
    assert "--yes" in out.getvalue()
    assert all(value > 0 for value in before.values())


def test_reset_clears_only_that_probe_and_restarts_monitoring():
    probe = make_failing_probe("misconfigured")
    other = make_failing_probe("untouched")
    episode = Episode.objects.get(probe=probe)
    incident = Incident.objects.create(title="ours", started_at=timezone.now())
    IncidentEpisode.objects.create(incident=incident, episode=episode)
    other_before = rows(other.id)
    started = timezone.now()

    call_command("reset_probe", probe.id, "--yes", stdout=StringIO())

    assert set(rows(probe.id).values()) == {0}
    assert rows(other.id) == other_before
    assert Incident.objects.filter(pk=incident.pk).exists()  # only the link goes
    probe.refresh_from_db()
    assert probe.status == Status.PENDING
    assert probe.last_heartbeat_at is None
    assert probe.confirmation_count == 0
    assert probe.created_at >= started  # availability is measured from the reset
    assert Episode.objects.filter(probe=other, state=EpisodeState.OPEN).exists()


def test_unknown_probe_is_an_error():
    with pytest.raises(CommandError):
        call_command("reset_probe", 999999, stdout=StringIO())
