"""housekeeping process entry point: rollups, partitions and retention."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from asgiref.sync import sync_to_async
from django.conf import settings

from apps.heartbeats.partitions import ensure_partitions
from apps.probes.models import WorkerHeartbeat
from engine.clock import Clock
from engine.notifications import dispatch_outbox
from engine.rdap import refresh_all_domains
from engine.retention import run_cleanup
from engine.rollup import run_rollups
from engine.statuspage import generate_snapshots

logger = logging.getLogger(__name__)

NODE_NAME = "housekeeping:local"
HOUSEKEEPING_VERSION = "0.1.0"


def _write_worker_heartbeat(now) -> None:
    WorkerHeartbeat.objects.update_or_create(
        node=NODE_NAME,
        defaults={
            "last_seen_at": now,
            "version": HOUSEKEEPING_VERSION,
            "meta": {"role": "housekeeping"},
        },
    )


def seconds_until_hour(now: datetime, hour_utc: int) -> float:
    local_now = now.astimezone(UTC)
    target = local_now.replace(hour=hour_utc, minute=0, second=0, microsecond=0)
    if target <= local_now:
        target += timedelta(days=1)
    return (target - local_now).total_seconds()


async def _heartbeat_loop(clock: Clock) -> None:
    while True:
        try:
            await sync_to_async(_write_worker_heartbeat)(clock.now())
        except Exception:
            logger.exception("Failed to write housekeeping heartbeat")
        await asyncio.sleep(15)


async def _rollup_loop(clock: Clock) -> None:
    while True:
        try:
            await sync_to_async(run_rollups)(clock.now())
        except Exception:
            logger.exception("Rollup run failed")
        await asyncio.sleep(60)


async def _partition_loop() -> None:
    while True:
        try:
            await sync_to_async(ensure_partitions)(settings.AXOLOTL["PARTITION_DAYS_AHEAD"])
        except Exception:
            logger.exception("Partition pre-creation failed")
        await asyncio.sleep(3600)


async def _cleanup_loop(clock: Clock) -> None:
    while True:
        wait = seconds_until_hour(clock.now(), settings.AXOLOTL["CLEANUP_HOUR_UTC"])
        await asyncio.sleep(wait)
        try:
            await sync_to_async(run_cleanup)("schedule")
        except Exception:
            logger.exception("Scheduled cleanup failed")


async def _snapshot_loop(clock: Clock) -> None:
    while True:
        try:
            await sync_to_async(generate_snapshots)(clock.now())
        except Exception:
            logger.exception("Status page snapshot generation failed")
        await asyncio.sleep(settings.AXOLOTL["SNAPSHOT_INTERVAL_SECONDS"])


async def _rdap_loop() -> None:
    while True:
        try:
            await sync_to_async(refresh_all_domains)()
        except Exception:
            logger.exception("RDAP domain refresh failed")
        await asyncio.sleep(24 * 3600)


async def _notification_loop(clock: Clock) -> None:
    while True:
        try:
            await sync_to_async(dispatch_outbox)(clock.now())
        except Exception:
            logger.exception("Notification dispatch failed")
        await asyncio.sleep(5)


async def run_housekeeping() -> None:
    clock = Clock()
    await sync_to_async(clock.sync)()
    tasks = [
        asyncio.create_task(_heartbeat_loop(clock), name="housekeeping-heartbeat"),
        asyncio.create_task(_rollup_loop(clock), name="rollups"),
        asyncio.create_task(_partition_loop(), name="partitions"),
        asyncio.create_task(_cleanup_loop(clock), name="cleanup"),
        asyncio.create_task(_snapshot_loop(clock), name="snapshots"),
        asyncio.create_task(_notification_loop(clock), name="notifications"),
        asyncio.create_task(_rdap_loop(), name="rdap"),
    ]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
