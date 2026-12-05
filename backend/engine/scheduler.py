"""Asyncio probe scheduler: one self-rescheduling loop per probe."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from asgiref.sync import sync_to_async
from django.conf import settings
from django.db.models import F

from apps.probes.crypto import decrypt
from apps.probes.enums import MaintenanceStrategy, ProbeType, Status
from apps.probes.models import Probe, ProbeSecret
from engine.clock import Clock
from engine.executors import ExecContext, ExecutionResult, get_executor
from engine.maintenance import (
    end_maintenance_early,
    is_in_maintenance,
    register_maintenance_result,
)
from engine.persist import record_beat
from engine.state_machine import BeatOutcome

logger = logging.getLogger(__name__)

EXCLUDED_TYPES = {ProbeType.PUSH, ProbeType.MANUAL, ProbeType.GROUP}


@dataclass
class WorkerStats:
    running: int = 0
    queue_depth: int = 0
    python_running: int = 0
    skipped_total: int = 0


def _get_probe(probe_id: int) -> Probe | None:
    return Probe.objects.filter(pk=probe_id, archived_at__isnull=True).first()


def _load_secrets(probe_id: int) -> dict[str, str]:
    return {
        secret.key: decrypt(secret.ciphertext)
        for secret in ProbeSecret.objects.filter(probe_id=probe_id)
    }


def _active_maintenances(probe_id: int):
    probe = Probe.objects.get(pk=probe_id)
    return list(probe.maintenances.filter(active=True))


def _record_skip(probe_id: int, reason: str, at: datetime) -> None:
    Probe.objects.filter(pk=probe_id).update(
        skipped_runs_total=F("skipped_runs_total") + 1,
        last_skipped_at=at,
        last_skip_reason=reason,
    )


def _set_next_run(probe_id: int, target: datetime, missed: int, at: datetime) -> None:
    if missed:
        Probe.objects.filter(pk=probe_id).update(
            next_run_at=target,
            skipped_runs_total=F("skipped_runs_total") + missed,
            last_skipped_at=at,
            last_skip_reason="overrun",
        )
    else:
        Probe.objects.filter(pk=probe_id).update(next_run_at=target)


def apply_upside_down(probe: Probe, result: ExecutionResult) -> ExecutionResult:
    if not probe.upside_down:
        return result
    if result.ok:
        return replace(
            result,
            ok=False,
            error_class="assertion",
            msg="Target is reachable but upside_down expects it to be unreachable.",
            is_status_code_failure=False,
        )
    return replace(
        result,
        ok=True,
        error_class="none",
        msg=f"Target unreachable as expected: {result.msg}"[:500],
        is_status_code_failure=False,
    )


class Scheduler:
    def __init__(self, clock: Clock, stats: WorkerStats):
        self.clock = clock
        self.stats = stats
        self.queue_wait_seconds = float(settings.AXOLOTL["PROBE_QUEUE_WAIT_SECONDS"])
        self._global = asyncio.Semaphore(settings.AXOLOTL["PROBE_MAX_CONCURRENCY"])
        self._python = asyncio.Semaphore(settings.AXOLOTL["PROBE_MAX_CONCURRENCY_PYTHON"])
        self._tasks: dict[int, asyncio.Task] = {}
        self._versions: dict[int, datetime] = {}
        self._stop = asyncio.Event()

    async def run(self) -> None:
        await self._reload()
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=10)
                break
            except TimeoutError:
                pass
            try:
                await self._reload()
            except Exception:
                logger.exception("Failed to reload probe configuration")
        await self._shutdown()

    async def stop(self) -> None:
        self._stop.set()

    async def _reload(self) -> None:
        rows = await sync_to_async(
            lambda: list(
                Probe.objects.filter(archived_at__isnull=True, paused=False)
                .exclude(type__in=list(EXCLUDED_TYPES))
                .values_list("id", "updated_at")
            )
        )()
        active_ids = {probe_id for probe_id, _ in rows}

        for probe_id, updated_at in rows:
            if self._versions.get(probe_id) == updated_at:
                continue
            await self._cancel_task(probe_id)
            self._versions[probe_id] = updated_at
            self._tasks[probe_id] = asyncio.create_task(
                self._probe_loop(probe_id), name=f"probe-{probe_id}"
            )

        for probe_id in list(self._tasks):
            if probe_id in active_ids:
                continue
            await self._cancel_task(probe_id)
            self._versions.pop(probe_id, None)

    async def _cancel_task(self, probe_id: int) -> None:
        task = self._tasks.pop(probe_id, None)
        if task is None:
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    async def _shutdown(self) -> None:
        for probe_id in list(self._tasks):
            await self._cancel_task(probe_id)

    async def _probe_loop(self, probe_id: int) -> None:
        while not self._stop.is_set():
            probe = await sync_to_async(_get_probe)(probe_id)
            if probe is None:
                return

            now = self.clock.now()
            target = probe.next_run_at or now
            delay = max(0.0, (target - now).total_seconds())
            if delay > 0:
                try:
                    await asyncio.wait_for(self._stop.wait(), timeout=delay)
                    return
                except TimeoutError:
                    pass

            probe = await sync_to_async(_get_probe)(probe_id)
            if probe is None:
                return

            started_at = self.clock.now()
            try:
                interval = await self._run_once(probe, started_at)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Probe %s iteration failed", probe_id)
                interval = probe.interval
                await asyncio.sleep(min(5, max(1, probe.interval)))

            next_target, missed, at = self._next_target(started_at, interval)
            await sync_to_async(_set_next_run)(probe_id, next_target, missed, at)

    def _next_target(self, started_at: datetime, interval: int):
        interval = max(1, int(interval))
        now = self.clock.now()
        target = started_at + timedelta(seconds=interval)
        missed = 0
        if target <= now:
            missed = int((now - target).total_seconds() // interval) + 1
            target += timedelta(seconds=interval * missed)
        return target, missed, now

    async def _run_once(self, probe: Probe, started_at: datetime) -> int:
        maintenances = await sync_to_async(_active_maintenances)(probe.id)
        active = next(
            (item for item in maintenances if is_in_maintenance(item, started_at)),
            None,
        )
        if active is not None:
            return await self._handle_maintenance(probe, active, started_at)

        result = await self._execute(probe, started_at)
        if result is None:
            await sync_to_async(_record_skip)(probe.id, "queue_timeout", self.clock.now())
            return probe.retry_interval if probe.status == Status.PENDING else probe.interval

        heartbeat = await self._persist(
            probe.id,
            BeatOutcome(
                checked_at=started_at,
                ok=result.ok,
                error_class=result.error_class,
                is_status_code_failure=result.is_status_code_failure,
            ),
            msg=result.msg,
            latency_ms=result.latency_ms,
            http_status=result.http_status,
            payload=result.payload,
        )
        return probe.retry_interval if heartbeat.status == Status.PENDING else probe.interval

    async def _handle_maintenance(self, probe: Probe, maintenance, started_at: datetime) -> int:
        threshold = int(maintenance.auto_end_after_successes or 0)
        auto_end = threshold > 0 and maintenance.strategy in {
            MaintenanceStrategy.MANUAL,
            MaintenanceStrategy.SINGLE,
        }
        if not auto_end:
            await self._persist(
                probe.id,
                BeatOutcome(checked_at=started_at, ok=True, maintenance=True),
                msg="Monitor under maintenance.",
            )
            return probe.interval

        result = await self._execute(probe, started_at)
        if result is None:
            await sync_to_async(_record_skip)(probe.id, "queue_timeout", self.clock.now())
            return probe.interval

        count = await sync_to_async(register_maintenance_result)(
            maintenance, probe, result.ok, started_at
        )
        ended = False
        if result.ok and count >= threshold:
            await sync_to_async(end_maintenance_early)(maintenance, started_at)
            ended = True

        note = (
            f"Maintenance health check {'passed' if result.ok else 'failed'} ({count}/{threshold})."
        )
        if ended:
            note += " Maintenance ended early."
        await self._persist(
            probe.id,
            BeatOutcome(checked_at=started_at, ok=True, maintenance=True),
            msg=note,
            latency_ms=result.latency_ms,
            payload={
                "source": "maintenance_auto_end",
                "check_ok": result.ok,
                "successes": count,
            },
        )
        return probe.interval

    async def _execute(self, probe: Probe, started_at: datetime):
        executor = get_executor(probe.type)
        if executor is None:
            return ExecutionResult(
                ok=False,
                error_class="config",
                msg=f"No executor implemented for probe type {probe.type}.",
            )

        try:
            secrets = await sync_to_async(_load_secrets)(probe.id)
        except ValueError as exc:
            return ExecutionResult(
                ok=False,
                error_class="config",
                msg=f"Unable to decrypt probe secrets: {exc}",
            )

        if not await self._acquire(probe):
            return None

        try:
            result = await executor.execute(
                ExecContext(
                    probe=probe,
                    checked_at=started_at,
                    timeout_seconds=probe.effective_timeout,
                    secrets=secrets,
                )
            )
        finally:
            self._release(probe)

        return apply_upside_down(probe, result)

    async def _persist(self, probe_id: int, outcome: BeatOutcome, **fields):
        return await sync_to_async(record_beat, thread_sensitive=True)(probe_id, outcome, **fields)

    async def _acquire(self, probe: Probe) -> bool:
        budget = min(max(1.0, probe.interval * 0.5), self.queue_wait_seconds)
        self.stats.queue_depth += 1
        try:
            try:
                await asyncio.wait_for(self._global.acquire(), timeout=budget)
            except TimeoutError:
                return False
        finally:
            self.stats.queue_depth -= 1

        if probe.type == ProbeType.PYTHON:
            try:
                await asyncio.wait_for(self._python.acquire(), timeout=budget)
            except TimeoutError:
                self._global.release()
                return False
            self.stats.python_running += 1
        self.stats.running += 1
        return True

    def _release(self, probe: Probe) -> None:
        if probe.type == ProbeType.PYTHON:
            self._python.release()
            self.stats.python_running -= 1
        self._global.release()
        self.stats.running -= 1
