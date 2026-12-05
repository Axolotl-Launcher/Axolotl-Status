"""Push lateness watchdog: a push probe that misses its interval is down."""

import logging
from datetime import datetime, timedelta

from asgiref.sync import sync_to_async

from apps.probes.enums import ProbeType
from apps.probes.models import Probe
from engine.persist import record_beat
from engine.state_machine import BeatOutcome

logger = logging.getLogger(__name__)

LATE_BUFFER = timedelta(seconds=1)


def _push_probes():
    return list(Probe.objects.filter(type=ProbeType.PUSH, archived_at__isnull=True, paused=False))


async def push_watchdog_tick(now: datetime) -> int:
    """Write one late heartbeat for every push probe past its deadline."""
    probes = await sync_to_async(_push_probes)()
    written = 0
    for probe in probes:
        reference = probe.last_heartbeat_at or probe.created_at
        deadline = reference + timedelta(seconds=probe.interval) + LATE_BUFFER
        if now < deadline:
            continue

        duration = None
        if probe.last_heartbeat_at is not None:
            duration = max(0, int((now - probe.last_heartbeat_at).total_seconds()))
        try:
            await sync_to_async(record_beat, thread_sensitive=True)(
                probe.id,
                BeatOutcome(checked_at=now, ok=False, error_class="timeout"),
                msg="No push received within the expected interval.",
                duration=duration,
            )
            written += 1
        except Exception:
            logger.exception("Push watchdog failed for probe %s", probe.id)
    return written
