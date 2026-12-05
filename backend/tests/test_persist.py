"""Database integration tests for the beat persistence service."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.heartbeats.models import Heartbeat
from apps.heartbeats.partitions import list_partitions
from apps.probes.enums import EpisodeState, ProbeType, Status
from apps.probes.models import Episode, Probe
from engine.persist import record_beat
from engine.state_machine import BeatOutcome

pytestmark = pytest.mark.django_db


@pytest.fixture
def probe():
    return Probe.objects.create(
        name="integration-http",
        type=ProbeType.HTTP,
        interval=60,
        confirmation_k=2,
        recovery_m=2,
        options={"url": "https://example.test/health"},
    )


def _beat(at, ok, error_class="none"):
    return BeatOutcome(checked_at=at, ok=ok, error_class=error_class)


def test_heartbeat_partitions_exist():
    assert list_partitions()


def test_confirmation_then_recovery(probe):
    started = timezone.now().replace(microsecond=0)

    record_beat(probe.id, _beat(started, False, "timeout"), msg="fail 1")
    probe.refresh_from_db()
    assert probe.status == Status.PENDING
    assert probe.confirmation_count == 1
    assert Episode.objects.filter(probe=probe).count() == 0
    assert Heartbeat.objects.filter(probe_id=probe.id).count() == 1
    # The very first heartbeat is always marked important.
    assert Heartbeat.objects.get(probe_id=probe.id).important is True

    record_beat(probe.id, _beat(started + timedelta(seconds=60), False, "timeout"), msg="fail 2")
    probe.refresh_from_db()
    episode = Episode.objects.get(probe=probe, state=EpisodeState.OPEN)
    assert probe.status == Status.DOWN
    assert episode.started_at == started
    assert episode.state_changed_at == started + timedelta(seconds=60)
    assert episode.cause_error_class == "timeout"
    assert episode.rule_version == probe.rule_version

    record_beat(probe.id, _beat(started + timedelta(seconds=120), True), msg="ok 1")
    probe.refresh_from_db()
    episode.refresh_from_db()
    assert probe.status == Status.DOWN
    assert episode.state == EpisodeState.OPEN

    record_beat(probe.id, _beat(started + timedelta(seconds=180), True), msg="ok 2")
    probe.refresh_from_db()
    episode.refresh_from_db()
    assert probe.status == Status.UP
    assert episode.state == EpisodeState.CLOSED
    assert episode.ended_at == started + timedelta(seconds=180)
    assert episode.end_heartbeat_id is not None


def test_failure_within_dedupe_window_reopens_episode(probe):
    probe.confirmation_k = 1
    probe.recovery_m = 1
    probe.dedupe_window_seconds = 300
    probe.save(update_fields=["confirmation_k", "recovery_m", "dedupe_window_seconds"])
    started = timezone.now().replace(microsecond=0)

    record_beat(probe.id, _beat(started, False, "tcp"), msg="down")
    first = Episode.objects.get(probe=probe, state=EpisodeState.OPEN)
    record_beat(probe.id, _beat(started + timedelta(seconds=10), True), msg="up")
    first.refresh_from_db()
    assert first.state == EpisodeState.CLOSED

    record_beat(probe.id, _beat(started + timedelta(seconds=20), False, "tcp"), msg="down again")
    assert Episode.objects.filter(probe=probe).count() == 1
    reopened = Episode.objects.get(probe=probe)
    assert reopened.id == first.id
    assert reopened.state == EpisodeState.OPEN
    assert reopened.ended_at is None


def test_maintenance_beats_do_not_create_episodes(probe):
    at = timezone.now().replace(microsecond=0)

    heartbeat = record_beat(
        probe.id,
        BeatOutcome(checked_at=at, ok=True, maintenance=True),
        msg="maintenance",
    )

    probe.refresh_from_db()
    assert heartbeat.status == Status.MAINTENANCE
    assert probe.status == Status.MAINTENANCE
    assert Episode.objects.filter(probe=probe).count() == 0


def test_one_open_episode_is_enforced(probe):
    probe.confirmation_k = 1
    probe.save(update_fields=["confirmation_k"])
    at = timezone.now().replace(microsecond=0)

    record_beat(probe.id, _beat(at, False, "timeout"), msg="down")
    record_beat(probe.id, _beat(at + timedelta(seconds=60), False, "timeout"), msg="down")

    assert Episode.objects.filter(probe=probe, state=EpisodeState.OPEN).count() == 1
