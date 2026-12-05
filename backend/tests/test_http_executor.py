"""Integration tests for the HTTP executor against a local server."""

from datetime import UTC, datetime

from apps.probes.enums import ProbeType
from apps.probes.models import Probe
from engine.executors import ExecContext, get_executor


def make_probe(base_url, path="/ok", probe_type=ProbeType.HTTP, **options):
    assertions = options.pop("assertions", [])
    return Probe(
        name="executor-test",
        type=probe_type,
        interval=60,
        timeout=5,
        options={"url": f"{base_url}{path}", **options},
        assertions=assertions,
    )


def context(probe, secrets=None):
    return ExecContext(
        probe=probe,
        checked_at=datetime.now(UTC),
        timeout_seconds=probe.effective_timeout,
        secrets=secrets or {},
    )


async def test_successful_http_probe(http_server_url):
    probe = make_probe(
        http_server_url,
        assertions=[
            {"source": "status_code", "operator": "in", "expected": ["200-299"]},
            {"source": "json_path($.status)", "operator": "equals", "expected": "ok"},
        ],
    )

    result = await get_executor(probe.type).execute(context(probe))

    assert result.ok is True
    assert result.http_status == 200
    assert result.error_class == "none"
    assert result.latency_ms is not None
    assert all(item["passed"] for item in result.payload["assertions"])


async def test_http_status_failure(http_server_url):
    probe = make_probe(http_server_url, path="/fail", accepted_statuscodes=["200-299"])

    result = await get_executor(probe.type).execute(context(probe))

    assert result.ok is False
    assert result.error_class == "http_status"
    assert result.is_status_code_failure is True
    assert "response_excerpt" in result.payload


async def test_keyword_probe_fails_when_keyword_missing(http_server_url):
    probe = make_probe(http_server_url, path="/text", probe_type=ProbeType.KEYWORD, keyword="nope")

    result = await get_executor(probe.type).execute(context(probe))

    assert result.ok is False
    assert result.error_class == "assertion"
    failed = [item for item in result.payload["assertions"] if not item["passed"]]
    assert failed


async def test_json_query_probe(http_server_url):
    probe = make_probe(
        http_server_url,
        probe_type=ProbeType.JSON_QUERY,
        json_path="$.value",
        expected_value=7,
    )

    result = await get_executor(probe.type).execute(context(probe))

    assert result.ok is True


async def test_observe_assertion_does_not_fail(http_server_url):
    probe = make_probe(
        http_server_url,
        assertions=[
            {
                "source": "latency_ms",
                "operator": "lt",
                "expected": 0,
                "severity": "observe",
            }
        ],
    )

    result = await get_executor(probe.type).execute(context(probe))

    assert result.ok is True


async def test_header_assertion(http_server_url):
    probe = make_probe(
        http_server_url,
        assertions=[{"source": "header(X-Test)", "operator": "equals", "expected": "yes"}],
    )

    result = await get_executor(probe.type).execute(context(probe))

    assert result.ok is True


async def test_bearer_auth_requires_secret(http_server_url):
    probe = make_probe(http_server_url, auth_method="bearer")

    result = await get_executor(probe.type).execute(context(probe, secrets={}))

    assert result.ok is False
    assert result.error_class == "config"


async def test_bearer_auth_is_applied(http_server_url):
    probe = make_probe(http_server_url, auth_method="bearer")

    result = await get_executor(probe.type).execute(
        context(probe, secrets={"http_bearer": "token-value"})
    )

    assert result.ok is True
