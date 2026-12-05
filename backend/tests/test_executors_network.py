"""Integration tests for port, DNS, TLS and database executors."""

from datetime import UTC, datetime

import dns.rcode
import pytest
from django.conf import settings

from apps.probes.enums import ProbeType
from apps.probes.models import Probe
from engine.executors import ExecContext, get_executor

pytestmark = pytest.mark.django_db


def make_probe(probe_type, **options):
    return Probe(
        name="network-executor",
        type=probe_type,
        interval=60,
        timeout=3,
        options=options,
    )


def context(probe, secrets=None):
    return ExecContext(
        probe=probe,
        checked_at=datetime.now(UTC),
        timeout_seconds=probe.effective_timeout,
        secrets=secrets or {},
    )


async def test_port_success(tcp_banner_server):
    host, port = tcp_banner_server
    probe = make_probe(ProbeType.PORT, hostname=host, port=port, expected_banner="WELCOME")

    result = await get_executor(ProbeType.PORT).execute(context(probe))

    assert result.ok is True
    assert "WELCOME" in result.payload["banner"]


async def test_port_banner_mismatch(tcp_banner_server):
    host, port = tcp_banner_server
    probe = make_probe(ProbeType.PORT, hostname=host, port=port, expected_banner="HELLO")

    result = await get_executor(ProbeType.PORT).execute(context(probe))

    assert result.ok is False
    assert result.error_class == "assertion"


async def test_port_missing_options():
    probe = make_probe(ProbeType.PORT)

    result = await get_executor(ProbeType.PORT).execute(context(probe))

    assert result.ok is False
    assert result.error_class == "config"


class _Record:
    def __init__(self, value):
        self._value = value

    def __str__(self):
        return self._value


class _Response:
    def rcode(self):
        return dns.rcode.NOERROR


class _Answer:
    def __init__(self, values):
        self.rrset = [_Record(value) for value in values]
        self.response = _Response()


class _FakeResolver:
    def __init__(self, *args, **kwargs):
        self.timeout = None
        self.lifetime = None
        self.nameservers = []

    async def resolve(self, hostname, rdtype, raise_on_no_answer=False):
        values = ["127.0.0.1"] if hostname == "good.test" else ["10.0.0.1"]
        return _Answer(values)


@pytest.fixture
def fake_dns(monkeypatch):
    monkeypatch.setattr("dns.asyncresolver.Resolver", _FakeResolver)


async def test_dns_expected_value(fake_dns):
    probe = make_probe(ProbeType.DNS, hostname="good.test", expected_value="127.0.0.1")

    result = await get_executor(ProbeType.DNS).execute(context(probe))

    assert result.ok is True
    assert result.payload["answers"] == ["127.0.0.1"]


async def test_dns_expected_value_mismatch(fake_dns):
    probe = make_probe(ProbeType.DNS, hostname="other.test", expected_value="127.0.0.1")

    result = await get_executor(ProbeType.DNS).execute(context(probe))

    assert result.ok is False
    assert result.error_class == "assertion"


async def test_tls_reports_expiry_with_ignored_verification(tls_server):
    host, port = tls_server
    probe = make_probe(
        ProbeType.TLS,
        hostname=host,
        port=port,
        ignore_tls=True,
        min_cert_expiry_days=1,
    )

    result = await get_executor(ProbeType.TLS).execute(context(probe))

    assert result.ok is True
    assert result.payload["days_left"] >= 20
    assert "issuer" in result.payload


async def test_tls_verification_failure(tls_server):
    host, port = tls_server
    probe = make_probe(ProbeType.TLS, hostname=host, port=port)

    result = await get_executor(ProbeType.TLS).execute(context(probe))

    assert result.ok is False
    assert result.error_class == "tls"


async def test_postgres_executor_queries_test_database():
    database = settings.DATABASES["default"]
    probe = make_probe(
        ProbeType.POSTGRES,
        hostname=database["HOST"],
        port=int(database["PORT"]),
        database=database["NAME"],
        username=database["USER"],
        query="SELECT 1",
    )

    result = await get_executor(ProbeType.POSTGRES).execute(
        context(probe, secrets={"db_password": database["PASSWORD"] or ""})
    )

    assert result.ok is True
    assert result.latency_ms is not None
