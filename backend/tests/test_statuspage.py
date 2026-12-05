"""Status page derivation, snapshot and subscription tests."""

import pytest
from django.core import signing
from django.utils import timezone
from rest_framework.test import APIClient

from apps.incidents.models import Incident, IncidentComponent
from apps.probes.enums import EpisodeState, ProbeType
from apps.probes.models import Episode, Probe
from apps.statuspage.enums import Visibility
from apps.statuspage.models import Component, Page, Snapshot, Subscriber
from apps.statuspage.views import CONFIRM_SALT
from engine.statuspage import (
    build_page_payload,
    daily_bars,
    derive_component_status,
    generate_snapshots,
    read_snapshot_file,
)

pytestmark = pytest.mark.django_db


def make_page(**kwargs):
    defaults = {
        "slug": "internal",
        "name": "Internal Status",
        "visibility": Visibility.PUBLIC,
    }
    defaults.update(kwargs)
    return Page.objects.create(**defaults)


def make_component(page, **kwargs):
    defaults = {"page": page, "name": "Orders"}
    defaults.update(kwargs)
    return Component.objects.create(**defaults)


def test_unconfirmed_component_is_masked_on_public_payload():
    page = make_page()
    probe = Probe.objects.create(
        name="orders", type=ProbeType.HTTP, interval=60, options={"url": "https://orders.test"}
    )
    component = make_component(page)
    component.probes.add(probe)
    now = timezone.now().replace(microsecond=0)
    Episode.objects.create(
        probe=probe,
        state=EpisodeState.OPEN,
        started_at=now,
        state_changed_at=now,
        cause_error_class="timeout",
    )

    payload = build_page_payload(page, now)
    entry = payload["components"][0]
    assert entry["status"] == "operational"
    assert entry["pending_anomaly"] is True

    page.show_unconfirmed = True
    page.save(update_fields=["show_unconfirmed"])
    payload = build_page_payload(page, now)
    assert payload["components"][0]["status"] == "unconfirmed"


def test_published_incident_drives_component_status():
    page = make_page()
    component = make_component(page)
    incident = Incident.objects.create(
        title="Outage",
        severity="High",
        is_public=True,
        published_at=timezone.now(),
    )
    IncidentComponent.objects.create(
        incident=incident, component=component, status="partial_outage"
    )

    status_value, source, _episode_id = derive_component_status(component, timezone.now())

    assert status_value == "partial_outage"
    assert source == "incident"


def test_generate_snapshots_writes_file_and_public_view_serves_it():
    page = make_page()
    make_component(page)

    generated = generate_snapshots()

    assert generated >= 1
    payload = read_snapshot_file(page.slug)
    assert payload["page"]["slug"] == page.slug
    assert Snapshot.objects.filter(page=page).exists()

    response = APIClient().get(f"/api/public/v1/pages/{page.slug}")
    assert response.status_code == 200
    body = response.json()
    assert body["page"]["slug"] == page.slug
    assert body["stale"] is False


def test_public_page_is_404_for_private_pages():
    make_page(visibility=Visibility.PRIVATE, slug="private-page")

    response = APIClient().get("/api/public/v1/pages/private-page")

    assert response.status_code == 404


def test_subscription_confirm_flow():
    page = make_page()
    client = APIClient()

    response = client.post(
        f"/api/public/v1/pages/{page.slug}/subscribers",
        {"email": "ops@example.test"},
        format="json",
    )

    assert response.status_code == 204
    subscriber = Subscriber.objects.get(page=page, email="ops@example.test")
    assert subscriber.confirmed_at is None

    token = signing.dumps({"sid": subscriber.id}, salt=CONFIRM_SALT)
    confirm = client.get(f"/api/public/v1/subscriptions/confirm/{token}")

    assert confirm.status_code == 200
    subscriber.refresh_from_db()
    assert subscriber.confirmed_at is not None


def test_disabled_subscriptions_hide_button_and_reject_signups():
    page = make_page(slug="nosub", allow_subscriptions=False)

    assert build_page_payload(page)["page"]["allow_subscriptions"] is False
    response = APIClient().post(
        f"/api/public/v1/pages/{page.slug}/subscribers", {"email": "a@example.com"}, format="json"
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_state"
    assert not Subscriber.objects.filter(page=page).exists()


def test_subscriptions_are_allowed_by_default():
    page = make_page(slug="sub")
    assert page.allow_subscriptions is True
    assert build_page_payload(page)["page"]["allow_subscriptions"] is True


def _uptime_component(page, created_at):
    probe = Probe.objects.create(
        name=f"tz-{page.slug}", type=ProbeType.HTTP, interval=60, options={"url": "https://tz.test"}
    )
    Probe.objects.filter(pk=probe.pk).update(created_at=created_at)
    component = make_component(page, show_uptime=True)
    component.probes.add(probe)
    return component, probe


def _down(probe, start, end):
    Episode.objects.create(
        probe=probe,
        state=EpisodeState.CLOSED,
        started_at=start,
        state_changed_at=start,
        ended_at=end,
        cause_error_class="timeout",
    )


def test_daily_bars_use_the_page_timezone():
    from datetime import UTC, datetime

    page = make_page(slug="tz-sh", timezone="Asia/Shanghai")
    # 2026-12-05 17:19 UTC is already 2026-12-06 01:19 in Shanghai.
    now = datetime(2026, 12, 5, 17, 19, tzinfo=UTC)
    component, probe = _uptime_component(page, datetime(2026, 12, 1, tzinfo=UTC))
    _down(
        probe, datetime(2026, 12, 5, 16, 30, tzinfo=UTC), datetime(2026, 12, 5, 17, 0, tzinfo=UTC)
    )

    bars = daily_bars(component, days=2, now=now)

    assert [bar["date"] for bar in bars] == ["2026-12-05", "2026-12-06"]
    assert bars[0]["availability"]["value"] == 1.0  # Shanghai Dec 5 had no downtime
    # Dec 6 so far: 79 minutes observed, 30 of them down.
    assert bars[1]["availability"]["value"] == pytest.approx(1 - 30 / 79, abs=0.001)


def test_daily_bars_handle_a_25_hour_dst_day():
    from datetime import UTC, datetime

    page = make_page(slug="tz-ny", timezone="America/New_York")
    # DST ends on 2026-11-01 in New York: that local day lasts 25 hours.
    now = datetime(2026, 11, 2, 12, tzinfo=UTC)
    component, probe = _uptime_component(page, datetime(2026, 10, 1, tzinfo=UTC))
    _down(probe, datetime(2026, 11, 1, 15, tzinfo=UTC), datetime(2026, 11, 1, 16, tzinfo=UTC))

    bars = {bar["date"]: bar["availability"]["value"] for bar in daily_bars(component, 3, now)}

    assert bars["2026-11-01"] == pytest.approx(1 - 1 / 25, abs=0.001)
