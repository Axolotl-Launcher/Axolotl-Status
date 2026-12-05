"""Manual status and derived group status tests."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.probes.enums import EpisodeState, ProbeType, Status
from apps.probes.models import Episode, Probe
from engine.manual import set_manual_status
from engine.persist import record_beat
from engine.state_machine import BeatOutcome

pytestmark = pytest.mark.django_db


def test_manual_status_opens_and_closes_episode():
    probe = Probe.objects.create(name="manual", type=ProbeType.MANUAL, interval=60)

    set_manual_status(probe.id, Status.DOWN, "deploy failed")
    probe.refresh_from_db()
    assert probe.status == Status.DOWN
    assert Episode.objects.filter(probe=probe, state=EpisodeState.OPEN).exists()

    set_manual_status(probe.id, Status.UP, "recovered")
    probe.refresh_from_db()
    assert probe.status == Status.UP
    assert not Episode.objects.filter(probe=probe, state=EpisodeState.OPEN).exists()


def test_group_reports_worst_child_status():
    group = Probe.objects.create(name="group", type=ProbeType.GROUP, interval=60)
    child_a = Probe.objects.create(
        name="child-a",
        type=ProbeType.HTTP,
        interval=60,
        confirmation_k=1,
        parent=group,
        options={"url": "https://a.test"},
    )
    child_b = Probe.objects.create(
        name="child-b",
        type=ProbeType.HTTP,
        interval=60,
        confirmation_k=1,
        parent=group,
        options={"url": "https://b.test"},
    )
    now = timezone.now().replace(microsecond=0)

    record_beat(child_a.id, BeatOutcome(checked_at=now, ok=True), msg="ok")
    record_beat(child_b.id, BeatOutcome(checked_at=now + timedelta(seconds=1), ok=True), msg="ok")
    group.refresh_from_db()
    assert group.status == Status.UP

    record_beat(
        child_b.id,
        BeatOutcome(checked_at=now + timedelta(seconds=60), ok=False, error_class="timeout"),
        msg="down",
    )
    group.refresh_from_db()
    assert group.status == Status.DOWN
