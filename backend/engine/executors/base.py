"""Executor contract shared by all probe types."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from apps.probes.models import Probe


@dataclass
class ExecutionResult:
    ok: bool
    error_class: str = "none"
    msg: str = ""
    latency_ms: int | None = None
    http_status: int | None = None
    payload: dict = field(default_factory=dict)
    # Used by retry_only_on_status_code_failure.
    is_status_code_failure: bool = False


@dataclass
class ExecContext:
    probe: Probe
    checked_at: datetime
    timeout_seconds: int
    secrets: dict[str, str]


class Executor(Protocol):
    async def execute(self, ctx: ExecContext) -> ExecutionResult: ...
