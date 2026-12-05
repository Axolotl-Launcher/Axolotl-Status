"""Executor registry keyed by probe type."""

from apps.probes.enums import ProbeType

from .base import ExecContext, ExecutionResult, Executor
from .database import DatabaseExecutor
from .dns import DnsExecutor
from .http import HttpExecutor
from .ping import PingExecutor
from .port import PortExecutor
from .python import PythonExecutor
from .tls import TlsExecutor

HTTP_TYPES = {ProbeType.HTTP, ProbeType.KEYWORD, ProbeType.JSON_QUERY}

_EXECUTORS: dict[str, Executor] = {
    ProbeType.HTTP: HttpExecutor(),
    ProbeType.KEYWORD: HttpExecutor(),
    ProbeType.JSON_QUERY: HttpExecutor(),
    ProbeType.PORT: PortExecutor(),
    ProbeType.PING: PingExecutor(),
    ProbeType.DNS: DnsExecutor(),
    ProbeType.TLS: TlsExecutor(),
    ProbeType.POSTGRES: DatabaseExecutor(),
    ProbeType.MYSQL: DatabaseExecutor(),
    ProbeType.REDIS: DatabaseExecutor(),
    ProbeType.PYTHON: PythonExecutor(),
}


def get_executor(probe_type: str) -> Executor | None:
    return _EXECUTORS.get(probe_type)


__all__ = ["ExecContext", "ExecutionResult", "Executor", "get_executor"]
