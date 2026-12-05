"""Database connectivity executors for PostgreSQL, MySQL and Redis."""

import asyncio
import time

from apps.probes.enums import ProbeType
from engine.errors import classify_exception, describe_exception

from .base import ExecContext, ExecutionResult


class QueryFailed(Exception):
    """The connection succeeded but the query failed."""


class DatabaseExecutor:
    async def execute(self, ctx: ExecContext) -> ExecutionResult:
        options = ctx.probe.options or {}
        if not options.get("hostname") or not options.get("port"):
            return ExecutionResult(
                ok=False,
                error_class="config",
                msg="options.hostname and options.port are required.",
            )

        timeout = float(ctx.timeout_seconds)
        started = time.perf_counter()
        try:
            await asyncio.wait_for(
                asyncio.to_thread(self._check, ctx.probe.type, options, ctx.secrets, timeout),
                timeout=timeout,
            )
        except TimeoutError:
            return ExecutionResult(
                ok=False,
                error_class="timeout",
                msg=f"Database check timed out after {ctx.timeout_seconds}s.",
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except QueryFailed as exc:
            return ExecutionResult(
                ok=False,
                error_class="assertion",
                msg=str(exc),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:
            return ExecutionResult(
                ok=False,
                error_class=classify_exception(exc),
                msg=describe_exception(exc),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        return ExecutionResult(ok=True, latency_ms=int((time.perf_counter() - started) * 1000))

    def _check(self, probe_type, options, secrets, timeout) -> None:
        host = str(options["hostname"])
        port = int(options["port"])
        database = options.get("database")
        username = options.get("username") or options.get("auth_username")
        password = secrets.get("db_password", "")
        query = str(options.get("query") or "").strip()
        budget = max(1, int(min(timeout, 30)))

        if probe_type == ProbeType.POSTGRES:
            self._check_postgres(host, port, database, username, password, query, budget)
            return
        if probe_type == ProbeType.MYSQL:
            self._check_mysql(host, port, database, username, password, query, budget)
            return
        if probe_type == ProbeType.REDIS:
            self._check_redis(host, port, password, query, budget)
            return
        raise QueryFailed(f"Unsupported database probe type: {probe_type}")

    @staticmethod
    def _check_postgres(host, port, database, username, password, query, budget):
        import psycopg

        try:
            connection = psycopg.connect(
                host=host,
                port=port,
                dbname=database or "postgres",
                user=username or "postgres",
                password=password,
                connect_timeout=budget,
            )
        except psycopg.OperationalError:
            raise
        with connection:
            if not query:
                return
            try:
                connection.execute(query)
            except psycopg.Error as exc:
                raise QueryFailed(str(exc).splitlines()[0][:300]) from exc

    @staticmethod
    def _check_mysql(host, port, database, username, password, query, budget):
        import pymysql

        connection = pymysql.connect(
            host=host,
            port=port,
            user=username or "root",
            password=password,
            database=database or None,
            connect_timeout=budget,
            read_timeout=budget,
            write_timeout=budget,
        )
        try:
            if not query:
                return
            try:
                with connection.cursor() as cursor:
                    cursor.execute(query)
            except pymysql.MySQLError as exc:
                raise QueryFailed(str(exc)[:300]) from exc
        finally:
            connection.close()

    @staticmethod
    def _check_redis(host, port, password, query, budget):
        import redis

        client = redis.Redis(
            host=host,
            port=port,
            password=password or None,
            socket_timeout=budget,
            socket_connect_timeout=budget,
        )
        try:
            if not query:
                client.ping()
                return
            try:
                client.execute_command(*query.split())
            except redis.RedisError as exc:
                raise QueryFailed(str(exc)[:300]) from exc
        finally:
            client.close()
