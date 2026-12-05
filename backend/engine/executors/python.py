"""Executor for administrator authored Python probes."""

import asyncio

from engine.errors import describe_exception
from engine.python_runtime import run_python_probe

from .base import ExecContext, ExecutionResult


class PythonExecutor:
    async def execute(self, ctx: ExecContext) -> ExecutionResult:
        probe = ctx.probe
        if not probe.current_script_version:
            return ExecutionResult(
                ok=False,
                error_class="config",
                msg="No script version is pinned to this probe.",
            )
        timeout = int(ctx.timeout_seconds)
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(
                    run_python_probe,
                    probe,
                    probe.current_script_version,
                    ctx.secrets,
                    timeout,
                ),
                timeout=timeout + 15,
            )
        except TimeoutError:
            return ExecutionResult(
                ok=False,
                error_class="timeout",
                msg=f"Script execution exceeded {timeout}s.",
            )
        except Exception as exc:
            return ExecutionResult(
                ok=False,
                error_class="script_exception",
                msg=describe_exception(exc),
            )
