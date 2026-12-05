"""TCP port executor."""

import asyncio
import contextlib
import time

from engine.errors import classify_exception, describe_exception

from .base import ExecContext, ExecutionResult


class PortExecutor:
    async def execute(self, ctx: ExecContext) -> ExecutionResult:
        options = ctx.probe.options or {}
        host = options.get("hostname")
        port = options.get("port")
        if not host or not port:
            return ExecutionResult(
                ok=False,
                error_class="config",
                msg="options.hostname and options.port are required.",
            )

        expected = options.get("expected_banner") or options.get("expectedBanner")
        timeout = float(ctx.timeout_seconds)
        started = time.perf_counter()
        banner = ""
        writer = None
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(str(host), int(port)), timeout=timeout
            )
            if expected:
                raw = await asyncio.wait_for(reader.read(1024), timeout=min(timeout, 5.0))
                banner = raw.decode("utf-8", errors="replace")
        except Exception as exc:
            return ExecutionResult(
                ok=False,
                error_class=classify_exception(exc),
                msg=describe_exception(exc),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        finally:
            if writer is not None:
                writer.close()
                with contextlib.suppress(Exception):
                    await writer.wait_closed()

        latency_ms = int((time.perf_counter() - started) * 1000)
        payload = {"banner": banner[:1024]} if banner else {}
        if expected and expected not in banner:
            return ExecutionResult(
                ok=False,
                error_class="assertion",
                msg=f"Expected banner {expected!r} not found.",
                latency_ms=latency_ms,
                payload=payload,
            )
        return ExecutionResult(ok=True, latency_ms=latency_ms, payload=payload)
