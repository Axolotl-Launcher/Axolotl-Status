"""Aggregate heartbeats into minute, hour and day rollups with exact p95."""

import json
import logging
from datetime import datetime, timedelta

from django.db import connection
from django.utils import timezone

logger = logging.getLogger(__name__)

ROLLUP_TABLES = {
    "minute": "heartbeats_rollup_minute",
    "hour": "heartbeats_rollup_hour",
    "day": "heartbeats_rollup_day",
}

_AGG_SQL = """
SELECT
    h.probe_id,
    date_trunc('{unit}', h.checked_at) AS bucket,
    count(*) FILTER (WHERE h.status = 1),
    count(*) FILTER (WHERE h.status = 0),
    count(*) FILTER (WHERE h.status = 2),
    count(*) FILTER (WHERE h.status = 3),
    count(*),
    min(h.latency_ms) FILTER (WHERE h.status = 1),
    round(avg(h.latency_ms) FILTER (WHERE h.status = 1), 2),
    max(h.latency_ms) FILTER (WHERE h.status = 1),
    round(percentile_cont(0.95) WITHIN GROUP (ORDER BY h.latency_ms)
          FILTER (WHERE h.status = 1 AND h.latency_ms IS NOT NULL))::integer
FROM heartbeats_heartbeat h
WHERE h.checked_at >= %s AND h.checked_at < %s
GROUP BY h.probe_id, bucket
"""

_ERROR_SQL = """
SELECT probe_id, date_trunc('{unit}', checked_at) AS bucket, error_class, count(*)
FROM heartbeats_heartbeat
WHERE checked_at >= %s AND checked_at < %s AND status IN (0, 2)
GROUP BY probe_id, bucket, error_class
"""

_UPSERT_SQL = """
INSERT INTO {table}
    (probe_id, bucket, up_count, down_count, pending_count, maintenance_count,
     total_count, latency_min, latency_avg, latency_max, p95, error_counts, updated_at)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, now())
ON CONFLICT (probe_id, bucket) DO UPDATE SET
    up_count = EXCLUDED.up_count,
    down_count = EXCLUDED.down_count,
    pending_count = EXCLUDED.pending_count,
    maintenance_count = EXCLUDED.maintenance_count,
    total_count = EXCLUDED.total_count,
    latency_min = EXCLUDED.latency_min,
    latency_avg = EXCLUDED.latency_avg,
    latency_max = EXCLUDED.latency_max,
    p95 = EXCLUDED.p95,
    error_counts = EXCLUDED.error_counts,
    updated_at = EXCLUDED.updated_at
"""


def rollup(unit: str, start: datetime, end: datetime) -> int:
    """Recompute closed buckets in ``[start, end)`` and upsert them."""
    if unit not in ROLLUP_TABLES:
        raise ValueError(f"Unknown rollup unit: {unit}")
    table = ROLLUP_TABLES[unit]

    with connection.cursor() as cursor:
        cursor.execute(_AGG_SQL.format(unit=unit), [start, end])
        rows = cursor.fetchall()
        if not rows:
            return 0

        cursor.execute(_ERROR_SQL.format(unit=unit), [start, end])
        error_counts: dict[tuple[int, datetime], dict[str, int]] = {}
        for probe_id, bucket, error_class, count in cursor.fetchall():
            error_counts.setdefault((probe_id, bucket), {})[error_class] = count

        upsert_sql = _UPSERT_SQL.format(table=table)
        for row in rows:
            probe_id, bucket, *metrics = row
            cursor.execute(
                upsert_sql,
                [probe_id, bucket, *metrics, json.dumps(error_counts.get((probe_id, bucket), {}))],
            )
    return len(rows)


def run_rollups(now: datetime | None = None) -> dict[str, int]:
    """Recompute a small trailing window so late heartbeats are absorbed."""
    now = now or timezone.now()

    minute_end = now.replace(second=0, microsecond=0)
    minute_rows = rollup("minute", minute_end - timedelta(minutes=6), minute_end)

    hour_end = now.replace(minute=0, second=0, microsecond=0)
    hour_rows = rollup("hour", hour_end - timedelta(hours=2), hour_end)

    day_end = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day_rows = rollup("day", day_end - timedelta(days=2), day_end)

    result = {"minute": minute_rows, "hour": hour_rows, "day": day_rows}
    if any(result.values()):
        logger.info("Rollup upserted buckets: %s", result)
    return result
