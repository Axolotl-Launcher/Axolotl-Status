"""Manual probe status changes; these bypass the confirmation state machine."""

from django.db import transaction
from django.utils import timezone

from apps.heartbeats.models import Heartbeat
from apps.probes.enums import EpisodeState, ProbeType, Status
from apps.probes.models import Episode, Probe
from engine.groups import refresh_ancestors


def set_manual_status(probe_id: int, status: Status, note: str = "") -> Heartbeat:
    with transaction.atomic():
        probe = Probe.objects.select_for_update().get(pk=probe_id)
        if probe.type != ProbeType.MANUAL:
            raise ValueError("Only manual probes accept a manual status.")

        now = timezone.now()
        open_episode = Episode.objects.filter(probe=probe, state=EpisodeState.OPEN).first()

        if status == Status.DOWN and open_episode is None:
            Episode.objects.create(
                probe=probe,
                state=EpisodeState.OPEN,
                started_at=now,
                state_changed_at=now,
                cause_error_class="none",
            )
        elif status == Status.UP and open_episode is not None:
            open_episode.state = EpisodeState.CLOSED
            open_episode.ended_at = now
            open_episode.save(update_fields=["state", "ended_at", "updated_at"])

        changed = probe.status != int(status)
        probe.status = int(status)
        probe.retries = 0
        probe.confirmation_count = 0
        probe.recovery_count = 0
        probe.first_failed_at = None
        probe.first_recovered_at = None
        probe.last_heartbeat_at = now
        probe.last_run_at = now
        if changed:
            probe.last_status_change_at = now
        probe.save(
            update_fields=[
                "status",
                "retries",
                "confirmation_count",
                "recovery_count",
                "first_failed_at",
                "first_recovered_at",
                "last_heartbeat_at",
                "last_run_at",
                "last_status_change_at",
                "updated_at",
            ]
        )

        heartbeat = Heartbeat.objects.create(
            probe_id=probe.id,
            checked_at=now,
            status=int(status),
            important=True,
            msg=note or "Manual status set.",
            error_class="none",
            payload={"source": "manual"},
        )
        refresh_ancestors(probe.id)
        return heartbeat
