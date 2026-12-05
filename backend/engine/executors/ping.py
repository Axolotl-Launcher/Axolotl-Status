"""ICMP ping executor backed by the system ping command."""

import asyncio
import platform
import re
import time

from .base import ExecContext, ExecutionResult

_RTT_RE = re.compile(r"(?:time|时间)\s*[=<]\s*([\d.]+)\s*ms", re.IGNORECASE)


def build_ping_command(
    host: str,
    count: int,
    packet_size: int,
    per_request_timeout: float,
    system: str | None = None,
) -> list[str]:
    if (system or platform.system()).lower() == "windows":
        return [
            "ping",
            "-n",
            str(count),
            "-w",
            str(int(per_request_timeout * 1000)),
            "-l",
            str(packet_size),
            host,
        ]
    return [
        "ping",
        "-c",
        str(count),
        "-W",
        str(max(1, int(per_request_timeout))),
        "-s",
        str(packet_size),
        host,
    ]


def parse_rtts(output: str) -> list[float]:
    return [float(value) for value in _RTT_RE.findall(output)]


class PingExecutor:
    async def execute(self, ctx: ExecContext) -> ExecutionResult:
        options = ctx.probe.options or {}
        host = options.get("hostname")
        if not host:
            return ExecutionResult(
                ok=False, error_class="config", msg="options.hostname is required."
            )

        count = max(1, min(int(options.get("ping_count") or 3), 100))
        packet_size = max(
            1, min(int(options.get("packet_size") or options.get("packetSize") or 56), 65500)
        )
        per_request = float(
            options.get("ping_per_request_timeout") or options.get("pingPerRequestTimeout") or 2
        )
        global_timeout = min(
            float(ctx.timeout_seconds),
            float(options.get("ping_global_timeout") or options.get("pingGlobalTimeout") or 10),
        )
        command = build_ping_command(str(host), count, packet_size, per_request)

        started = time.perf_counter()
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError:
            return ExecutionResult(
                ok=False,
                error_class="config",
                msg="The system ping command is not available.",
            )

        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=global_timeout)
        except TimeoutError:
            process.kill()
            await process.wait()
            return ExecutionResult(
                ok=False,
                error_class="timeout",
                msg=f"Ping timed out after {global_timeout}s.",
                latency_ms=int((time.perf_counter() - started) * 1000),
            )

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        output = (stdout + stderr).decode("utf-8", errors="replace")
        rtts = parse_rtts(output)[:count]
        received = len(rtts)
        loss = round((count - received) / count * 100, 2)
        payload = {
            "sent": count,
            "received": received,
            "packet_loss_percent": loss,
            "rtts": rtts,
            "output_excerpt": output[-500:],
        }
        if received == 0:
            return ExecutionResult(
                ok=False,
                error_class="timeout",
                msg="No ICMP replies received (100% packet loss).",
                latency_ms=elapsed_ms,
                payload=payload,
            )

        return ExecutionResult(
            ok=True,
            latency_ms=int(sum(rtts) / received),
            payload=payload,
        )
