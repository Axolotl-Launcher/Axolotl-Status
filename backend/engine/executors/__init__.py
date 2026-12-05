"""Executor registry keyed by probe type."""

from apps.probes.enums import ProbeType

from .base import ExecContext, ExecutionResult, Executor
from .http import HttpExecutor

HTTP_TYPES = {ProbeType.HTTP, ProbeType.KEYWORD, ProbeType.JSON_QUERY}

_http_executor = HttpExecutor()


def get_executor(probe_type: str) -> Executor | None:
    if probe_type in HTTP_TYPES:
        return _http_executor
    return None


__all__ = ["ExecContext", "ExecutionResult", "Executor", "get_executor"]
