"""RDAP domain extraction and parsing tests."""

from datetime import UTC, datetime

import pytest

from apps.probes.models import Probe
from engine.rdap import domain_from_probe, parse_expiration, refresh_domain

pytestmark = pytest.mark.django_db


def test_domain_from_probe_variants():
    assert (
        domain_from_probe(Probe(options={"url": "https://API.Example.com/health"}))
        == "api.example.com"
    )
    assert domain_from_probe(Probe(options={"hostname": "127.0.0.1"})) is None
    assert domain_from_probe(Probe(options={"hostname": "localhost"})) is None
    assert domain_from_probe(Probe(options={"hostname": "db.internal"})) == "db.internal"


def test_parse_expiration_event():
    payload = {
        "events": [
            {"eventAction": "registration", "eventDate": "2020-01-01T00:00:00Z"},
            {"eventAction": "expiration", "eventDate": "2027-01-02T03:04:05Z"},
        ]
    }

    assert parse_expiration(payload) == datetime(2027, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert parse_expiration({}) is None


def test_refresh_domain_caches_expiry(monkeypatch):
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"events": [{"eventAction": "expiration", "eventDate": "2027-01-02T03:04:05Z"}]}

    monkeypatch.setattr("engine.rdap.httpx.get", lambda *args, **kwargs: FakeResponse())

    record = refresh_domain("example.com")

    assert record.expires_at == datetime(2027, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert record.error == ""
