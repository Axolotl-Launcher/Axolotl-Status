"""DNS executor using dnspython."""

import time

import dns.asyncresolver
import dns.rcode
import dns.resolver

from engine.errors import classify_exception, describe_exception

from .base import ExecContext, ExecutionResult


class DnsExecutor:
    async def execute(self, ctx: ExecContext) -> ExecutionResult:
        options = ctx.probe.options or {}
        hostname = options.get("hostname")
        if not hostname:
            return ExecutionResult(
                ok=False, error_class="config", msg="options.hostname is required."
            )

        rdtype = str(
            options.get("dns_resolve_type") or options.get("dnsResolveType") or "A"
        ).upper()
        resolver = dns.asyncresolver.Resolver()
        resolver.timeout = float(ctx.timeout_seconds)
        resolver.lifetime = float(ctx.timeout_seconds)
        nameserver = options.get("dns_resolver") or options.get("dnsResolver")
        if nameserver:
            resolver.nameservers = [str(nameserver)]

        started = time.perf_counter()
        try:
            answer = await resolver.resolve(str(hostname), rdtype, raise_on_no_answer=False)
        except dns.resolver.NXDOMAIN:
            return ExecutionResult(
                ok=False,
                error_class="dns",
                msg=f"NXDOMAIN for {hostname} ({rdtype}).",
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except dns.resolver.LifetimeTimeout:
            return ExecutionResult(
                ok=False,
                error_class="timeout",
                msg=f"DNS query timed out after {ctx.timeout_seconds}s.",
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except dns.resolver.NoNameservers as exc:
            return ExecutionResult(
                ok=False,
                error_class="dns",
                msg=f"No usable nameserver: {describe_exception(exc)}",
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:
            return ExecutionResult(
                ok=False,
                error_class=classify_exception(exc),
                msg=describe_exception(exc),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )

        latency_ms = int((time.perf_counter() - started) * 1000)
        rcode = dns.rcode.to_text(answer.response.rcode())
        values = sorted(str(record) for record in (answer.rrset or []))
        payload = {"rcode": rcode, "answers": values[:50]}

        if answer.rrset is None:
            return ExecutionResult(
                ok=False,
                error_class="assertion",
                msg=f"No {rdtype} records returned.",
                latency_ms=latency_ms,
                payload=payload,
            )

        expected = options.get("expected_value") or options.get("expectedValue")
        if expected not in (None, "") and not any(str(expected) in value for value in values):
            return ExecutionResult(
                ok=False,
                error_class="assertion",
                msg=f"Expected value {expected!r} not found in answers.",
                latency_ms=latency_ms,
                payload=payload,
            )

        return ExecutionResult(ok=True, latency_ms=latency_ms, payload=payload)
