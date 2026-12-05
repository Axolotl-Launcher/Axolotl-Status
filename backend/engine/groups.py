"""Derived status for group probes."""

from django.utils import timezone

from apps.heartbeats.models import Heartbeat
from apps.probes.enums import ProbeType, Status
from apps.probes.models import Probe

# Higher rank is worse; a group reports the worst status of its children.
_WORST_ORDER = {
    Status.UP: 0,
    Status.MAINTENANCE: 1,
    Status.PENDING: 2,
    Status.DOWN: 3,
}


def worst_status(statuses) -> Status:
    statuses = list(statuses)
    if not statuses:
        return Status.PENDING
    return max((Status(status) for status in statuses), key=lambda item: _WORST_ORDER[item])


def refresh_ancestors(probe_id: int) -> list[int]:
    """Recompute parent groups after a beat, walking up the chain."""
    updated: list[int] = []
    parent_id = Probe.objects.filter(pk=probe_id).values_list("parent_id", flat=True).first()
    while parent_id:
        group = Probe.objects.select_for_update().filter(pk=parent_id).first()
        if group is None or group.type != ProbeType.GROUP:
            break
        child_statuses = Probe.objects.filter(parent=group, archived_at__isnull=True).values_list(
            "status", flat=True
        )
        new_status = worst_status(child_statuses)
        if group.status != int(new_status):
            now = timezone.now()
            group.status = int(new_status)
            group.last_status_change_at = now
            group.save(update_fields=["status", "last_status_change_at", "updated_at"])
            Heartbeat.objects.create(
                probe_id=group.id,
                checked_at=now,
                status=int(new_status),
                important=True,
                msg="Group status derived from children.",
                error_class="none",
                payload={"source": "group"},
            )
            updated.append(group.id)
        parent_id = group.parent_id
    return updated
