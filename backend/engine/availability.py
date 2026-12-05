"""Availability calculation: episode-duration primary, heartbeat-count secondary."""

import math
from datetime import timedelta

from django.db import connection
from django.db.models import Q
from django.utils import timezone

from apps.probes.models import BlindSpot, Episode, Probe

WINDOW_SECONDS = {
    "24h": 24 * 3600,
    "7d": 7 * 24 * 3600,
    "30d": 30 * 24 * 3600,
    "90d": 90 * 24 * 3600,
    "1y": 365 * 24 * 3600,
}

ROLLUP_TABLES = {
    "minute": "heartbeats_rollup_minute",
    "hour": "heartbeats_rollup_hour",
    "day": "heartbeats_rollup_day",
}


def resolve_window(window: str | None, now=None):
    now = now or timezone.now()
    key = window or "24h"
    seconds = WINDOW_SECONDS.get(key)
    if seconds is None:
        raise ValueError(f"Unsupported window: {key}")
    return now - timedelta(seconds=seconds), now


def _clipped_seconds(start, end, window_start, window_end) -> float:
    lower = max(start, window_start)
    upper = min(end or window_end, window_end)
    return max(0.0, (upper - lower).total_seconds())


def _format(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value * 100:.3f}%"


def _floor_fraction(value: float) -> float:
    return math.floor(value * 1000) / 1000


def availability_for_probes(probe_ids, start, end) -> dict[int, dict]:
    """Primary availability: downtime episodes divided by observed time.

    The observed window starts when the probe was created, so time before
    monitoring began never counts as uptime.
    """
    probe_ids = list(probe_ids)
    result = {probe_id: {"down_seconds": 0.0, "blind_seconds": 0.0} for probe_id in probe_ids}
    if not probe_ids:
        return {}
    starts = {
        probe_id: max(start, created_at)
        for probe_id, created_at in Probe.objects.filter(id__in=probe_ids).values_list(
            "id", "created_at"
        )
    }

    episodes = (
        Episode.objects.filter(probe_id__in=probe_ids, started_at__lt=end)
        .filter(Q(ended_at__isnull=True) | Q(ended_at__gt=start))
        .values_list("probe_id", "started_at", "ended_at", "maintenance_overlap_seconds")
    )
    for probe_id, started_at, ended_at, maintenance_overlap in episodes:
        down = _clipped_seconds(started_at, ended_at, starts.get(probe_id, start), end)
        down = max(0.0, down - (maintenance_overlap or 0))
        result[probe_id]["down_seconds"] += down

    blind_spots = (
        BlindSpot.objects.filter(probe_id__in=probe_ids, started_at__lt=end)
        .filter(Q(ended_at__isnull=True) | Q(ended_at__gt=start))
        .values_list("probe_id", "started_at", "ended_at")
    )
    for probe_id, started_at, ended_at in blind_spots:
        result[probe_id]["blind_seconds"] += _clipped_seconds(
            started_at, ended_at, starts.get(probe_id, start), end
        )

    for probe_id, item in result.items():
        window_seconds = max(0.0, (end - starts.get(probe_id, start)).total_seconds())
        observed = window_seconds - item["blind_seconds"]
        if observed <= 0:
            value = None
        else:
            value = _floor_fraction(max(0.0, min(1.0, 1 - item["down_seconds"] / observed)))
        result[probe_id] = {
            "value": value,
            "display": _format(value),
            "window_seconds": int(window_seconds),
            "down_seconds": int(item["down_seconds"]),
            "blind_seconds": int(item["blind_seconds"]),
        }
    return result


def heartbeat_availability(probe_id: int, start, end) -> dict:
    """Secondary availability: heartbeat counts from rollups (Uptime Kuma style)."""
    span = max(0.0, (end - start).total_seconds())
    if span <= 2 * 24 * 3600:
        table = ROLLUP_TABLES["minute"]
    elif span <= 90 * 24 * 3600:
        table = ROLLUP_TABLES["hour"]
    else:
        table = ROLLUP_TABLES["day"]

    with connection.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT COALESCE(SUM(up_count), 0),
                   COALESCE(SUM(down_count), 0),
                   COALESCE(SUM(pending_count), 0),
                   COALESCE(SUM(maintenance_count), 0)
            FROM {table}
            WHERE probe_id = %s AND bucket >= %s AND bucket < %s
            """,  # noqa: S608 - fixed table names
            [probe_id, start, end],
        )
        up, down, pending, maintenance = cursor.fetchone()

    denominator = up + down + pending
    value = _floor_fraction(up / denominator) if denominator else None
    return {
        "value": value,
        "display": _format(value),
        "up": up,
        "down": down,
        "pending": pending,
        "maintenance": maintenance,
    }


def latency_series(probe_id: int, granularity: str, start, end) -> list[dict]:
    table = ROLLUP_TABLES.get(granularity)
    if table is None:
        raise ValueError(f"Unsupported granularity: {granularity}")
    with connection.cursor() as cursor:
        cursor.execute(
            f"""
            SELECT bucket, latency_min, latency_avg, latency_max, p95, total_count
            FROM {table}
            WHERE probe_id = %s AND bucket >= %s AND bucket < %s
            ORDER BY bucket
            """,  # noqa: S608 - fixed table names
            [probe_id, start, end],
        )
        rows = cursor.fetchall()
    return [
        {
            "bucket": bucket,
            "min": minimum,
            "avg": float(average) if average is not None else None,
            "max": maximum,
            "p95": p95,
            "total": total,
        }
        for bucket, minimum, average, maximum, p95, total in rows
    ]
