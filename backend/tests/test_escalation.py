"""Automatic escalation rule tests."""

import pytest
from django.utils import timezone

from apps.incidents.models import (
    AutoEscalationRule,
    Incident,
    IncidentEpisode,
)
from apps.probes.enums import ProbeType
from apps.probes.models import Probe
from engine.persist import record_beat
from engine.state_machine import BeatOutcome

pytestmark = pytest.mark.django_db


def make_probe(name="escalation-probe"):
    return Probe.objects.create(
        name=name,
        type=ProbeType.HTTP,
        interval=60,
        confirmation_k=1,
        options={"url": "https://escalate.test"},
    )


def fail(probe, error_class="timeout"):
    record_beat(
        probe.id,
        BeatOutcome(
            checked_at=timezone.now().replace(microsecond=0),
            ok=False,
            error_class=error_class,
        ),
        msg="down",
    )


def test_enabled_rule_auto_escalates_matching_error():
    probe = make_probe()
    AutoEscalationRule.objects.create(
        name="timeouts",
        severity="High",
        enabled=True,
        condition={"error_class": "timeout"},
    )

    fail(probe)

    incident = Incident.objects.get()
    episode = probe.episodes.get()
    assert episode.incident_id == incident.id
    assert IncidentEpisode.objects.filter(incident=incident, episode=episode).exists()
    assert incident.severity == "High"


def test_disabled_or_mismatched_rules_do_not_escalate():
    probe = make_probe("no-escalation")
    AutoEscalationRule.objects.create(name="disabled", severity="High")
    AutoEscalationRule.objects.create(
        name="dns-only",
        severity="Critical",
        enabled=True,
        condition={"error_class": "dns"},
    )

    fail(probe, "timeout")

    assert Incident.objects.count() == 0


def test_severity_picks_the_most_severe_matching_rule():
    probe = make_probe("severity")
    AutoEscalationRule.objects.create(name="low", severity="Low", enabled=True)
    AutoEscalationRule.objects.create(name="critical", severity="Critical", enabled=True)

    fail(probe)

    assert Incident.objects.get().severity == "Critical"
