"""Retention: drop expired heartbeat partitions and old rollup rows."""

import logging
import time
from datetime import UTC, datetime, timedelta
from datetime import time as dt_time

from django.conf import settings
from django.db import connection
from django.db.models import Q
from django.utils import timezone

from apps.heartbeats.models import CleanupLog, RetentionConfig
from apps.heartbeats.partitions import (
    drop_partition,
    ensure_partitions,
    expired_partition_names,
    partition_day,
)
from apps.probes.enums import EpisodeState

logger = logging.getLogger(__name__)

ADVISORY_LOCK_KEY = 8472913

# Fixed identifiers; never derived from user input.
ROLLUP_TABLES = (
    ("heartbeats_rollup_minute", "ROLLUP_MINUTE_RETENTION_DAYS"),
    ("heartbeats_rollup_hour", "ROLLUP_HOUR_RETENTION_DAYS"),
    ("heartbeats_rollup_day", "ROLLUP_DAY_RETENTION_DAYS"),
)


def _open_episode_overlaps(start: datetime, end: datetime) -> bool:
    from apps.probes.models import Episode

    return (
        Episode.objects.filter(state=EpisodeState.OPEN, started_at__lt=end)
        .filter(Q(ended_at__isnull=True) | Q(ended_at__gt=start))
        .exists()
    )


def run_cleanup(
    triggered_by: str = "schedule", heartbeat_days: int | None = None
) -> CleanupLog | None:
    """Drop expired partitions and rollup rows, guarded by an advisory lock."""
    config = settings.AXOLOTL
    retention = RetentionConfig.load()
    heartbeat_days = heartbeat_days if heartbeat_days is not None else retention.heartbeat_days
    started_at = timezone.now()
    start_perf = time.perf_counter()

    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [ADVISORY_LOCK_KEY])
        if not cursor.fetchone()[0]:
            logger.info("Cleanup is already running elsewhere; skipping")
            return None
        try:
            ensure_partitions(days_ahead=config["PARTITION_DAYS_AHEAD"])

            cutoff = (started_at - timedelta(days=heartbeat_days)).date()
            dropped: list[str] = []
            skipped: list[str] = []
            for name in expired_partition_names(cutoff):
                day = partition_day(name)
                partition_start = datetime.combine(day, dt_time.min, tzinfo=UTC)
                partition_end = partition_start + timedelta(days=1)
                if _open_episode_overlaps(partition_start, partition_end):
                    skipped.append(name)
                    continue
                drop_partition(name)
                dropped.append(name)

            rows_affected = 0
            rollup_days = {
                "ROLLUP_MINUTE_RETENTION_DAYS": retention.rollup_minute_days,
                "ROLLUP_HOUR_RETENTION_DAYS": retention.rollup_hour_days,
                "ROLLUP_DAY_RETENTION_DAYS": retention.rollup_day_days,
            }
            for table, days_key in ROLLUP_TABLES:
                cursor.execute(
                    f"DELETE FROM {table} WHERE bucket < %s",  # noqa: S608 - fixed table names
                    [started_at - timedelta(days=rollup_days[days_key])],
                )
                rows_affected += max(cursor.rowcount, 0)

            log = CleanupLog.objects.create(
                kind="daily",
                status=CleanupLog.Status.SUCCESS,
                started_at=started_at,
                finished_at=timezone.now(),
                duration_ms=int((time.perf_counter() - start_perf) * 1000),
                range_from=started_at - timedelta(days=heartbeat_days),
                range_to=started_at,
                rows_affected=rows_affected,
                partitions_dropped=dropped,
                partitions_skipped=skipped,
                triggered_by=triggered_by,
            )
            logger.info(
                "Cleanup dropped %s partitions, skipped %s, deleted %s rollup rows",
                len(dropped),
                len(skipped),
                rows_affected,
            )
            return log
        except Exception as exc:
            logger.exception("Cleanup failed")
            CleanupLog.objects.create(
                kind="daily",
                status=CleanupLog.Status.FAILED,
                started_at=started_at,
                finished_at=timezone.now(),
                duration_ms=int((time.perf_counter() - start_perf) * 1000),
                error=str(exc)[:2000],
                triggered_by=triggered_by,
            )
            return None
        finally:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [ADVISORY_LOCK_KEY])
