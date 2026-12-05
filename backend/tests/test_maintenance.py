"""Unit tests for maintenance window strategies."""

from datetime import UTC, datetime, timedelta

from apps.probes.enums import MaintenanceStrategy
from apps.probes.models import Maintenance
from engine.maintenance import is_in_maintenance

UTC = UTC


def window(**kwargs):
    return Maintenance(**kwargs)


def test_single_window():
    start = datetime(2026, 1, 10, 2, 0, tzinfo=UTC)
    item = window(
        strategy=MaintenanceStrategy.SINGLE,
        start_at=start,
        end_at=start + timedelta(hours=2),
    )
    assert is_in_maintenance(item, start + timedelta(minutes=30))
    assert not is_in_maintenance(item, start - timedelta(minutes=1))
    assert not is_in_maintenance(item, start + timedelta(hours=2))


def test_manual_window_without_end_is_open_ended():
    start = datetime(2026, 1, 10, 2, 0, tzinfo=UTC)
    item = window(strategy=MaintenanceStrategy.MANUAL, start_at=start)
    assert is_in_maintenance(item, start + timedelta(days=30))
    assert not is_in_maintenance(item, start - timedelta(seconds=1))


def test_recurring_interval():
    start = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    item = window(
        strategy=MaintenanceStrategy.RECURRING_INTERVAL,
        start_at=start,
        interval_days=1,
        duration_seconds=3600,
    )
    assert is_in_maintenance(item, start + timedelta(minutes=30))
    assert not is_in_maintenance(item, start + timedelta(hours=2))
    assert is_in_maintenance(item, start + timedelta(days=1, minutes=10))


def test_recurring_weekday():
    start = datetime(2026, 1, 5, 2, 0, tzinfo=UTC)  # Monday
    item = window(
        strategy=MaintenanceStrategy.RECURRING_WEEKDAY,
        start_at=start,
        weekdays=[0],
        duration_seconds=3600,
        timezone="UTC",
    )
    assert is_in_maintenance(item, datetime(2026, 1, 12, 2, 30, tzinfo=UTC))
    assert not is_in_maintenance(item, datetime(2026, 1, 13, 2, 30, tzinfo=UTC))
    assert not is_in_maintenance(item, datetime(2026, 1, 12, 3, 30, tzinfo=UTC))


def test_recurring_day_of_month():
    start = datetime(2026, 1, 15, 2, 0, tzinfo=UTC)
    item = window(
        strategy=MaintenanceStrategy.RECURRING_DAY_OF_MONTH,
        start_at=start,
        day_of_month=15,
        duration_seconds=3600,
        timezone="UTC",
    )
    assert is_in_maintenance(item, datetime(2026, 2, 15, 2, 30, tzinfo=UTC))
    assert not is_in_maintenance(item, datetime(2026, 2, 16, 2, 30, tzinfo=UTC))


def test_cron_window():
    item = window(
        strategy=MaintenanceStrategy.CRON,
        cron_expr="0 3 * * *",
        duration_seconds=1800,
        timezone="UTC",
    )
    assert is_in_maintenance(item, datetime(2026, 3, 1, 3, 10, tzinfo=UTC))
    assert not is_in_maintenance(item, datetime(2026, 3, 1, 4, 10, tzinfo=UTC))


def test_invalid_cron_is_ignored():
    item = window(
        strategy=MaintenanceStrategy.CRON,
        cron_expr="not a cron",
        duration_seconds=1800,
        timezone="UTC",
    )
    assert is_in_maintenance(item, datetime(2026, 3, 1, 3, 10, tzinfo=UTC)) is False
