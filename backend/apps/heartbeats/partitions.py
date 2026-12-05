"""Creation and removal of daily heartbeat partitions.

Partition names are generated from a date and validated against a strict
pattern before being interpolated into DDL, so identifiers never come from
untrusted input. Date bounds are passed as query parameters.
"""

import logging
import re
from datetime import UTC, date, datetime, time, timedelta

from django.db import connection
from django.utils import timezone

logger = logging.getLogger(__name__)

PARENT_TABLE = "heartbeats_heartbeat"
PARTITION_PREFIX = f"{PARENT_TABLE}_"
_PARTITION_RE = re.compile(r"^heartbeats_heartbeat_(\d{8})$")


def partition_name(day: date) -> str:
    return f"{PARTITION_PREFIX}{day:%Y%m%d}"


def _validated_name(name: str) -> str:
    if not _PARTITION_RE.match(name):
        raise ValueError(f"Refusing to operate on unexpected table name: {name!r}")
    return name


def _day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=UTC)
    return start, start + timedelta(days=1)


def ensure_partitions(days_ahead: int = 7, today: date | None = None) -> list[str]:
    """Create missing daily partitions from today through ``days_ahead``."""
    today = today or timezone.now().date()
    created: list[str] = []
    with connection.cursor() as cursor:
        for offset in range(days_ahead + 1):
            day = today + timedelta(days=offset)
            name = _validated_name(partition_name(day))
            cursor.execute("SELECT to_regclass(%s)", [name])
            if cursor.fetchone()[0] is not None:
                continue
            start, end = _day_bounds(day)
            cursor.execute(
                f'CREATE TABLE "{name}" PARTITION OF {PARENT_TABLE} FOR VALUES FROM (%s) TO (%s)',
                [start, end],
            )
            created.append(name)
    if created:
        logger.info("Created heartbeat partitions: %s", ", ".join(created))
    return created


def list_partitions() -> list[str]:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT child.relname
            FROM pg_inherits
            JOIN pg_class parent ON pg_inherits.inhparent = parent.oid
            JOIN pg_class child ON pg_inherits.inhrelid = child.oid
            WHERE parent.relname = %s
            """,
            [PARENT_TABLE],
        )
        rows = [row[0] for row in cursor.fetchall()]
    return sorted(name for name in rows if _PARTITION_RE.match(name))


def partition_day(name: str) -> date:
    match = _PARTITION_RE.match(name)
    if not match:
        raise ValueError(f"Not a heartbeat partition: {name!r}")
    return datetime.strptime(match.group(1), "%Y%m%d").date()


def expired_partition_names(cutoff: date) -> list[str]:
    """Partitions whose upper bound is at or before ``cutoff`` (UTC midnight)."""
    return [
        name for name in list_partitions() if (partition_day(name) + timedelta(days=1)) <= cutoff
    ]


def drop_partition(name: str) -> None:
    _validated_name(name)
    with connection.cursor() as cursor:
        cursor.execute(f'DROP TABLE IF EXISTS "{name}"')
    logger.info("Dropped heartbeat partition %s", name)
