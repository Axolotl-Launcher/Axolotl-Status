"""Maintenance window evaluation for all supported strategies."""

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croniter import croniter
from django.utils import timezone

from apps.probes.enums import MaintenanceStrategy

logger = logging.getLogger(__name__)


def _timezone(name: str):
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return timezone.utc


def is_in_maintenance(maintenance, at: datetime) -> bool:
    tz = _timezone(maintenance.timezone)
    local = at.astimezone(tz)
    duration = maintenance.duration_seconds or 0
    strategy = maintenance.strategy

    if strategy == MaintenanceStrategy.MANUAL:
        if not maintenance.start_at:
            return False
        return maintenance.start_at <= at and (
            maintenance.end_at is None or at < maintenance.end_at
        )
    if strategy == MaintenanceStrategy.SINGLE:
        if not maintenance.start_at or not maintenance.end_at:
            return False
        return maintenance.start_at <= at < maintenance.end_at
    if strategy == MaintenanceStrategy.RECURRING_INTERVAL:
        return _recurring_interval(maintenance, at, duration)
    if strategy == MaintenanceStrategy.RECURRING_WEEKDAY:
        return _recurring_weekday(maintenance, local, tz, duration)
    if strategy == MaintenanceStrategy.RECURRING_DAY_OF_MONTH:
        return _recurring_day_of_month(maintenance, local, tz, duration)
    if strategy == MaintenanceStrategy.CRON:
        return _cron_window(maintenance, local, duration)
    return False


def _recurring_interval(maintenance, at: datetime, duration: int) -> bool:
    if not maintenance.start_at or not maintenance.interval_days or duration <= 0:
        return False
    if at < maintenance.start_at:
        return False
    cycle = maintenance.interval_days * 86400
    phase = (at - maintenance.start_at).total_seconds() % cycle
    return phase < duration


def _window_start(day, reference: datetime, tz):
    return datetime.combine(day, reference.timetz()).replace(tzinfo=tz)


def _recurring_weekday(maintenance, local: datetime, tz, duration: int) -> bool:
    weekdays = maintenance.weekdays or []
    start_at = maintenance.start_at
    if not start_at or not weekdays or duration <= 0:
        return False
    reference = start_at.astimezone(tz)
    for offset in (0, -1):
        day = local.date() + timedelta(days=offset)
        if day.weekday() not in weekdays:
            continue
        start = _window_start(day, reference, tz)
        if start <= local < start + timedelta(seconds=duration):
            return True
    return False


def _recurring_day_of_month(maintenance, local: datetime, tz, duration: int) -> bool:
    day_of_month = maintenance.day_of_month
    start_at = maintenance.start_at
    if not day_of_month or not start_at or duration <= 0:
        return False
    reference = start_at.astimezone(tz)
    for offset in (0, -1):
        day = local.date() + timedelta(days=offset)
        if day.day != day_of_month:
            continue
        start = _window_start(day, reference, tz)
        if start <= local < start + timedelta(seconds=duration):
            return True
    return False


def _cron_window(maintenance, local: datetime, duration: int) -> bool:
    if not maintenance.cron_expr or duration <= 0:
        return False
    try:
        previous = croniter(maintenance.cron_expr, local).get_prev(datetime)
    except (KeyError, TypeError, ValueError) as exc:
        logger.warning("Invalid cron expression for maintenance %s: %s", maintenance.pk, exc)
        return False
    if previous.tzinfo is None:
        previous = previous.replace(tzinfo=local.tzinfo)
    return previous <= local < previous + timedelta(seconds=duration)


def register_maintenance_result(maintenance, probe, ok: bool, now) -> int:
    """Track consecutive successful health checks during a maintenance window."""
    from apps.probes.models import MaintenanceProbeState

    state, _created = MaintenanceProbeState.objects.get_or_create(
        maintenance=maintenance, probe=probe
    )
    state.consecutive_successes = state.consecutive_successes + 1 if ok else 0
    state.save(update_fields=["consecutive_successes", "updated_at"])
    return state.consecutive_successes


def end_maintenance_early(maintenance, now) -> None:
    maintenance.end_at = now
    maintenance.save(update_fields=["end_at", "updated_at"])
