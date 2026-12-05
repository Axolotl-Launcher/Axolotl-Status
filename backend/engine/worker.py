"""probe_worker process entry point."""

import asyncio
import logging
from datetime import timedelta

from asgiref.sync import sync_to_async

from apps.probes.enums import BlindSpotReason, ProbeType
from apps.probes.models import BlindSpot, Probe, TestRun, WorkerHeartbeat
from engine.clock import Clock
from engine.executors import ExecContext, get_executor
from engine.scheduler import Scheduler, WorkerStats, _load_secrets, apply_upside_down
from engine.watchdog import push_watchdog_tick

logger = logging.getLogger(__name__)

NODE_NAME = "probe_worker:local"
WORKER_VERSION = "0.1.0"


def recover_blind_spots(now) -> int:
    """Record the outage window left by a previous worker crash."""
    created = 0
    probes = Probe.objects.filter(archived_at__isnull=True).exclude(
        type__in=[ProbeType.PUSH, ProbeType.MANUAL]
    )
    for probe in probes:
        last = probe.last_heartbeat_at
        if last is None or now - last <= timedelta(seconds=2 * probe.interval):
            continue
        if BlindSpot.objects.filter(probe=probe, ended_at__isnull=True).exists():
            continue
        if BlindSpot.objects.filter(probe=probe, started_at__lte=last, ended_at__gte=now).exists():
            continue
        BlindSpot.objects.create(
            probe=probe,
            started_at=last,
            ended_at=now,
            reason=BlindSpotReason.WORKER_DOWN,
            note=f"worker restart after {int((now - last).total_seconds())}s",
        )
        created += 1
    return created


def _write_worker_heartbeat(now, stats: WorkerStats) -> None:
    WorkerHeartbeat.objects.update_or_create(
        node=NODE_NAME,
        defaults={
            "last_seen_at": now,
            "version": WORKER_VERSION,
            "running_count": stats.running,
            "queue_depth": stats.queue_depth,
            "python_running": stats.python_running,
            "skipped_total": stats.skipped_total,
            "meta": {},
        },
    )


async def _heartbeat_loop(clock: Clock, stats: WorkerStats) -> None:
    while True:
        try:
            await sync_to_async(_write_worker_heartbeat)(clock.now(), stats)
        except Exception:
            logger.exception("Failed to write worker heartbeat")
        await asyncio.sleep(15)


async def _watchdog_loop(clock: Clock) -> None:
    while True:
        try:
            await push_watchdog_tick(clock.now())
        except Exception:
            logger.exception("Push watchdog tick failed")
        await asyncio.sleep(1)


async def process_pending_test_runs(clock: Clock) -> int:
    """Execute UI-requested test runs without writing to the heartbeat stream."""
    runs = await sync_to_async(list)(
        TestRun.objects.filter(status=TestRun.Status.PENDING).order_by("created_at")[:5]
    )
    processed = 0
    for run in runs:
        claimed = await sync_to_async(
            TestRun.objects.filter(pk=run.pk, status=TestRun.Status.PENDING).update
        )(status=TestRun.Status.RUNNING)
        if not claimed:
            continue

        probe = await sync_to_async(Probe.objects.filter(pk=run.probe_id).first)()
        new_status = TestRun.Status.DONE
        result_payload = {}
        if probe is None:
            new_status = TestRun.Status.FAILED
            result_payload = {"ok": False, "msg": "Probe no longer exists."}
        else:
            executor = get_executor(probe.type)
            if executor is None:
                new_status = TestRun.Status.FAILED
                result_payload = {
                    "ok": False,
                    "error_class": "config",
                    "msg": f"No executor implemented for probe type {probe.type}.",
                }
            else:
                try:
                    secrets = await sync_to_async(_load_secrets)(probe.id)
                    result = await executor.execute(
                        ExecContext(
                            probe=probe,
                            checked_at=clock.now(),
                            timeout_seconds=probe.effective_timeout,
                            secrets=secrets,
                        )
                    )
                    result = apply_upside_down(probe, result)
                    result_payload = {
                        "ok": result.ok,
                        "error_class": result.error_class,
                        "msg": result.msg,
                        "latency_ms": result.latency_ms,
                        "http_status": result.http_status,
                        "payload": result.payload,
                    }
                except Exception as exc:
                    new_status = TestRun.Status.FAILED
                    result_payload = {"ok": False, "msg": str(exc)[:500]}

        await sync_to_async(TestRun.objects.filter(pk=run.pk).update)(
            status=new_status, result=result_payload, finished_at=clock.now()
        )
        processed += 1
    return processed


async def _test_run_loop(clock: Clock) -> None:
    while True:
        try:
            await process_pending_test_runs(clock)
        except Exception:
            logger.exception("Test run processing failed")
        await asyncio.sleep(2)


async def _clock_loop(clock: Clock) -> None:
    while True:
        await asyncio.sleep(60)
        try:
            await sync_to_async(clock.sync)()
        except Exception:
            logger.exception("Database clock synchronization failed")


async def run_worker() -> None:
    clock = Clock()
    await sync_to_async(clock.sync)()
    await sync_to_async(recover_blind_spots)(clock.now())

    stats = WorkerStats()
    scheduler = Scheduler(clock, stats)
    tasks = [
        asyncio.create_task(scheduler.run(), name="scheduler"),
        asyncio.create_task(_heartbeat_loop(clock, stats), name="worker-heartbeat"),
        asyncio.create_task(_watchdog_loop(clock), name="push-watchdog"),
        asyncio.create_task(_test_run_loop(clock), name="test-runs"),
        asyncio.create_task(_clock_loop(clock), name="clock-sync"),
    ]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
