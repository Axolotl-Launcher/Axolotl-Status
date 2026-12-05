"""External (third-party) probes: failures are "not our fault"."""

import pytest
from django.utils import timezone

from apps.incidents.models import AutoEscalationRule, Incident
from apps.probes.enums import EpisodeState, ProbeType, Status
from apps.probes.models import Episode, Probe
from apps.statuspage.enums import Visibility
from apps.statuspage.models import Component, Page
from engine.persist import record_beat
from engine.state_machine import BeatOutcome
from engine.statuspage import build_page_payload, daily_bars, derive_component_status
from tests.test_incidents import editor_client

pytestmark = pytest.mark.django_db


def make_probe(name, external=False, **kwargs):
    defaults = {
        "name": name,
        "type": ProbeType.HTTP,
        "interval": 60,
        "options": {"url": f"https://{name}.test"},
        "external": external,
        "last_heartbeat_at": timezone.now(),
    }
    defaults.update(kwargs)
    return Probe.objects.create(**defaults)


def open_episode(probe, now, confirmed=False):
    probe.status = Status.DOWN
    probe.save(update_fields=["status"])
    return Episode.objects.create(
        probe=probe,
        state=EpisodeState.OPEN,
        started_at=now,
        state_changed_at=now,
        cause_error_class="timeout",
        human_confirmed_at=now if confirmed else None,
    )


@pytest.fixture
def page_with_external():
    page = Page.objects.create(slug="ext", name="Ext", visibility=Visibility.PUBLIC)
    internal = make_probe("api")
    external = make_probe("cdn", external=True)
    component = Component.objects.create(page=page, name="Website", show_uptime=True)
    component.probes.add(internal, external)
    return page, component, internal, external


def test_external_outage_does_not_degrade_component_or_overall(page_with_external):
    page, component, _internal, external = page_with_external
    now = timezone.now().replace(microsecond=0)
    open_episode(external, now, confirmed=True)

    status, source, _ = derive_component_status(component, now)
    assert status == "operational"
    assert source == "system"

    payload = build_page_payload(page, now)
    assert payload["overall_status"] == "operational"
    entry = payload["components"][0]
    assert entry["status"] == "operational"
    assert entry["external_issue"] is True

    [dependency] = payload["external_dependencies"]
    assert (dependency["kind"], dependency["name"]) == ("probe", "cdn")
    assert dependency["status"] == "major_outage"
    assert dependency["not_our_fault"] is True
    assert dependency["components"] == ["Website"]
    assert dependency["since"] == now.isoformat()


def test_external_failure_shows_outage_without_human_confirmation(page_with_external):
    page, _component, _internal, external = page_with_external
    now = timezone.now().replace(microsecond=0)
    open_episode(external, now, confirmed=False)
    assert page.show_unconfirmed is False

    [dependency] = build_page_payload(page, now)["external_dependencies"]
    assert dependency["status"] == "major_outage"
    assert "pending_anomaly" not in dependency


def test_internal_outage_still_degrades_component(page_with_external):
    _page, component, internal, _external = page_with_external
    now = timezone.now().replace(microsecond=0)
    open_episode(internal, now)

    status, _, _ = derive_component_status(component, now)
    assert status == "unconfirmed"


def test_external_probe_without_data_is_unknown_not_operational(page_with_external):
    page, _component, _internal, external = page_with_external
    external.last_heartbeat_at = None
    external.save(update_fields=["last_heartbeat_at"])

    [dependency] = build_page_payload(page)["external_dependencies"]
    assert dependency["status"] == "unknown"


def test_external_downtime_is_excluded_from_uptime_bars(page_with_external):
    _page, component, _internal, external = page_with_external
    now = timezone.now()
    Episode.objects.create(
        probe=external,
        state=EpisodeState.CLOSED,
        started_at=now - timezone.timedelta(hours=2),
        state_changed_at=now - timezone.timedelta(hours=2),
        ended_at=now - timezone.timedelta(hours=1),
        cause_error_class="timeout",
    )
    today = daily_bars(component, days=1, now=now)[0]
    assert today["availability"]["value"] == 1.0


def test_days_before_monitoring_have_no_data(page_with_external):
    _page, component, internal, _external = page_with_external
    now = timezone.now()
    Probe.objects.filter(pk=internal.pk).update(created_at=now - timezone.timedelta(days=2))

    bars = daily_bars(component, days=5, now=now)

    assert [bar["availability"]["value"] for bar in bars[:2]] == [None, None]
    assert all(bar["availability"]["value"] == 1.0 for bar in bars[2:])


def test_component_made_only_of_external_probes_is_listed_once_as_a_dependency():
    page = Page.objects.create(slug="only-ext", name="Only", visibility=Visibility.PUBLIC)
    ours = Component.objects.create(page=page, name="Website", order=0)
    ours.probes.add(make_probe("site"))
    login = Component.objects.create(page=page, name="Minecraft login", order=1, show_uptime=True)
    login.probes.add(make_probe("mojang-auth", external=True))
    now = timezone.now().replace(microsecond=0)
    open_episode(login.probes.get(), now)

    payload = build_page_payload(page, now)

    # Not duplicated under system status, and it does not drag the page down.
    assert [entry["name"] for entry in payload["components"]] == ["Website"]
    assert payload["overall_status"] == "operational"
    [dependency] = payload["external_dependencies"]
    assert dependency["kind"] == "component"
    assert dependency["name"] == "Minecraft login"
    assert dependency["status"] == "major_outage"
    assert dependency["since"] == now.isoformat()
    # It affects no *other* component, so it does not list itself.
    assert dependency["components"] == []


def test_external_probe_shared_with_a_mixed_component_is_listed_once():
    page = Page.objects.create(slug="shared", name="Shared", visibility=Visibility.PUBLIC)
    cdn = make_probe("cdn-edge", external=True)
    dependency_component = Component.objects.create(page=page, name="CDN", order=0)
    dependency_component.probes.add(cdn)
    website = Component.objects.create(page=page, name="Website", order=1)
    website.probes.add(make_probe("origin"), cdn)
    open_episode(cdn, timezone.now())

    payload = build_page_payload(page)

    [dependency] = payload["external_dependencies"]
    assert (dependency["kind"], dependency["name"]) == ("component", "CDN")
    assert dependency["components"] == ["Website"]
    [entry] = payload["components"]
    assert (entry["name"], entry["status"], entry["external_issue"]) == (
        "Website",
        "operational",
        True,
    )


def test_external_only_component_shows_its_own_uptime_when_enabled():
    page = Page.objects.create(slug="dep-uptime", name="Uptime", visibility=Visibility.PUBLIC)
    login = Component.objects.create(page=page, name="Minecraft login", show_uptime=True)
    probe = make_probe("mojang-auth", external=True)
    login.probes.add(probe)
    now = timezone.now()
    Probe.objects.filter(pk=probe.pk).update(created_at=now - timezone.timedelta(days=3))
    Episode.objects.create(
        probe=probe,
        state=EpisodeState.CLOSED,
        started_at=now - timezone.timedelta(hours=2),
        state_changed_at=now - timezone.timedelta(hours=2),
        ended_at=now - timezone.timedelta(hours=1),
        cause_error_class="timeout",
    )

    [dependency] = build_page_payload(page, now)["external_dependencies"]

    assert dependency["show_uptime"] is True
    assert len(dependency["daily_bars"]) == 90
    values = [bar["availability"]["value"] for bar in dependency["daily_bars"]]
    assert values[:86] == [None] * 86  # before the probe existed
    assert values[-1] is not None and values[-1] < 1  # the third-party outage is shown
    assert dependency["uptime_90d"]["value"] < 1

    login.show_uptime = False
    login.save(update_fields=["show_uptime"])
    [dependency] = build_page_payload(page, now)["external_dependencies"]
    assert (dependency["show_uptime"], dependency["daily_bars"]) == (False, [])


def test_manual_status_on_an_external_only_component_is_kept():
    page = Page.objects.create(slug="manual-ext", name="Manual", visibility=Visibility.PUBLIC)
    component = Component.objects.create(
        page=page, name="Payments", manual_override=True, manual_status="degraded_performance"
    )
    component.probes.add(make_probe("psp", external=True))

    [dependency] = build_page_payload(page)["external_dependencies"]
    assert dependency["status"] == "degraded_performance"


def test_status_bar_counts_external_failures_separately():
    now = timezone.now().replace(microsecond=0)
    open_episode(make_probe("own"), now)
    open_episode(make_probe("vendor", external=True), now)

    body = editor_client().get("/api/v1/status-bar").json()
    assert body["failing_probes"] == 1
    assert body["external_failing_probes"] == 1
    flags = {item["name"]: item["external"] for item in body["top_failures"]}
    assert flags == {"own": False, "vendor": True}


def test_external_probe_never_auto_escalates():
    probe = make_probe("vendor-api", external=True, confirmation_k=1)
    AutoEscalationRule.objects.create(name="all", severity="High", enabled=True)

    record_beat(
        probe.id,
        BeatOutcome(
            checked_at=timezone.now().replace(microsecond=0), ok=False, error_class="timeout"
        ),
        msg="down",
    )

    assert probe.episodes.count() == 1
    assert Incident.objects.count() == 0


def test_probe_api_exposes_external_flag():
    client = editor_client()
    created = client.post(
        "/api/v1/probes",
        {
            "name": "stripe",
            "type": "http",
            "external": True,
            "options": {"url": "https://stripe.test"},
        },
        format="json",
    )
    assert created.status_code == 201, created.content
    assert created.json()["external"] is True

    probe = Probe.objects.get(pk=created.json()["id"])
    now = timezone.now()
    open_episode(probe, now)
    episodes = client.get("/api/v1/episodes").json()["results"]
    assert episodes[0]["probe_external"] is True


def test_external_episode_is_never_unconfirmed():
    now = timezone.now().replace(microsecond=0)
    open_episode(make_probe("own"), now)
    open_episode(make_probe("vendor", external=True), now)
    client = editor_client()

    assert client.get("/api/v1/status-bar").json()["unconfirmed_episodes"] == 1
    listed = client.get("/api/v1/episodes?unconfirmed=true").json()["results"]
    assert [item["probe_name"] for item in listed] == ["own"]
    vendor = next(
        e for e in client.get("/api/v1/episodes").json()["results"] if e["probe_external"]
    )
    assert vendor["unconfirmed"] is False


def test_external_episode_cannot_be_escalated_or_linked():
    episode = open_episode(make_probe("vendor", external=True), timezone.now())
    client = editor_client()

    escalate = client.post(f"/api/v1/episodes/{episode.id}/escalate", {"title": "x"}, format="json")
    assert escalate.status_code == 409
    assert escalate.json()["error"]["code"] == "invalid_state"

    incident = Incident.objects.create(title="ours", started_at=timezone.now())
    link = client.post(
        f"/api/v1/incidents/{incident.id}/episodes", {"episode_ids": [episode.id]}, format="json"
    )
    assert link.status_code == 409
    assert Incident.objects.count() == 1
    assert not incident.episodes.exists()
