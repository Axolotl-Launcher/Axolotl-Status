"""Maintenance early termination counter tests."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.probes.enums import MaintenanceStrategy, ProbeType
from apps.probes.models import Maintenance, Probe
from engine.maintenance import end_maintenance_early, register_maintenance_result

pytestmark = pytest.mark.django_db


def test_success_counter_resets_on_failure_and_ends_early():
    now = timezone.now().replace(microsecond=0)
    probe = Probe.objects.create(
        name="maintenance-probe",
        type=ProbeType.HTTP,
        interval=60,
        options={"url": "https://m.test"},
    )
    maintenance = Maintenance.objects.create(
        name="window",
        strategy=MaintenanceStrategy.SINGLE,
        start_at=now - timedelta(hours=1),
        end_at=now + timedelta(hours=1),
        duration_seconds=7200,
        auto_end_after_successes=2,
    )

    assert register_maintenance_result(maintenance, probe, True, now) == 1
    assert register_maintenance_result(maintenance, probe, False, now) == 0
    assert register_maintenance_result(maintenance, probe, True, now) == 1
    assert register_maintenance_result(maintenance, probe, True, now) == 2

    end_maintenance_early(maintenance, now)

    maintenance.refresh_from_db()
    assert maintenance.end_at == now
