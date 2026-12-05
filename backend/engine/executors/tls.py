"""TLS certificate executor."""

import asyncio
import contextlib
import ssl
import time
from datetime import UTC, datetime

from cryptography import x509

from engine.errors import classify_exception, describe_exception

from .base import ExecContext, ExecutionResult


class TlsExecutor:
    async def execute(self, ctx: ExecContext) -> ExecutionResult:
        options = ctx.probe.options or {}
        host = options.get("hostname")
        if not host:
            return ExecutionResult(
                ok=False, error_class="config", msg="options.hostname is required."
            )

        port = int(options.get("port") or 443)
        ignore_tls = bool(options.get("ignore_tls") or options.get("ignoreTls"))
        min_days = int(options.get("min_cert_expiry_days") or options.get("minCertExpiryDays") or 0)

        context = ssl.create_default_context()
        if ignore_tls:
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE

        timeout = float(ctx.timeout_seconds)
        started = time.perf_counter()
        writer = None
        try:
            _reader, writer = await asyncio.wait_for(
                asyncio.open_connection(str(host), port, ssl=context, server_hostname=str(host)),
                timeout=timeout,
            )
            ssl_object = writer.get_extra_info("ssl_object")
            der = ssl_object.getpeercert(binary_form=True)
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
        try:
            certificate = x509.load_der_x509_certificate(der)
            not_after = certificate.not_valid_after_utc
            days_left = (not_after - datetime.now(UTC)).days
        except Exception as exc:
            return ExecutionResult(
                ok=False,
                error_class="tls",
                msg=f"Unable to parse the server certificate: {describe_exception(exc)}",
                latency_ms=latency_ms,
            )

        payload = {
            "subject": certificate.subject.rfc4514_string(),
            "issuer": certificate.issuer.rfc4514_string(),
            "not_after": not_after.isoformat(),
            "days_left": days_left,
        }
        if days_left < min_days:
            return ExecutionResult(
                ok=False,
                error_class="assertion",
                msg=f"Certificate expires in {days_left} days (minimum {min_days}).",
                latency_ms=latency_ms,
                payload=payload,
            )
        return ExecutionResult(ok=True, latency_ms=latency_ms, payload=payload)
