"""Status page derivation and snapshot generation."""

import hashlib
import json
import math
import os
from datetime import UTC, date, datetime, timedelta
from datetime import time as dt_time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from apps.probes.enums import EpisodeState
from apps.probes.enums import Status as ProbeStatus
from apps.probes.models import BlindSpot, Episode, Maintenance, Probe, WorkerHeartbeat
from apps.statuspage.enums import ComponentStatus, Visibility, worst_status
from apps.statuspage.models import Component, ComponentStatusHistory, Page, Snapshot
from engine.availability import availability_for_probes

INCIDENT_HISTORY_DAYS = 14


def derive_component_status(component: Component, now):
    """Return ``(status, source, episode_id)`` for a component."""
    if component.manual_override and (
        component.manual_status_until is None or component.manual_status_until > now
    ):
        return component.manual_status, "manual", None

    from apps.incidents.models import IncidentComponent

    link = (
        IncidentComponent.objects.filter(
            component=component,
            incident__is_public=True,
            incident__resolved_at__isnull=True,
        )
        .order_by("-set_at")
        .first()
    )
    if link is not None:
        return link.status, "incident", None

    probes = list(component.probes.filter(archived_at__isnull=True))
    if not probes:
        return ComponentStatus.UNKNOWN, "system", None

    probe_ids = [probe.id for probe in probes]
    # External (third-party) probes are "not our fault": their episodes never
    # degrade the component. Blind spots and maintenance still consider them.
    internal_ids = [probe.id for probe in probes if not probe.external]
    episode = (
        Episode.objects.filter(probe_id__in=internal_ids, state=EpisodeState.OPEN)
        .order_by("-started_at")
        .first()
    )
    if episode is not None:
        return ComponentStatus.UNCONFIRMED, "episode", episode.id

    blind_count = (
        BlindSpot.objects.filter(probe_id__in=probe_ids, ended_at__isnull=True)
        .values("probe_id")
        .distinct()
        .count()
    )
    if blind_count >= len(probes):
        return ComponentStatus.UNKNOWN, "system", None

    if all(ProbeStatus(probe.status) == ProbeStatus.MAINTENANCE for probe in probes):
        return ComponentStatus.UNDER_MAINTENANCE, "system", None

    return ComponentStatus.OPERATIONAL, "system", None


def record_component_status(component, status, source, now, episode_id=None):
    last = (
        ComponentStatusHistory.objects.filter(component=component).order_by("-started_at").first()
    )
    if last is not None and last.ended_at is None:
        if last.status == status:
            return last
        last.ended_at = now
        last.save(update_fields=["ended_at"])
    return ComponentStatusHistory.objects.create(
        component=component,
        status=status,
        source=source,
        episode_id=episode_id,
        started_at=now,
    )


def _clipped_seconds(start, end, window_start, window_end) -> float:
    lower = max(start, window_start)
    upper = min(end or window_end, window_end)
    return max(0.0, (upper - lower).total_seconds())


def _floor(value: float) -> float:
    return math.floor(value * 1000) / 1000


def _uptime_probe_ids(component) -> list[int]:
    """Probes an uptime figure is measured from.

    Our own probes only, so third-party outages never lower our uptime. A
    component made only of external probes is itself a dependency and is
    measured from those probes.
    """
    rows = list(component.probes.filter(archived_at__isnull=True).values_list("id", "external"))
    internal = [probe_id for probe_id, external in rows if not external]
    return internal or [probe_id for probe_id, _external in rows]


def component_availability(component, start, end) -> dict:
    probe_ids = _uptime_probe_ids(component)
    if not probe_ids:
        return {"value": None, "display": "—"}
    entries = availability_for_probes(probe_ids, start, end)
    values = [item["value"] for item in entries.values() if item["value"] is not None]
    if not values:
        return {"value": None, "display": "—"}
    worst = min(values)
    return {"value": worst, "display": f"{worst * 100:.3f}%"}


def _page_zone(name: str):
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return UTC


def _local_midnight(day: date, zone) -> datetime:
    """Start of ``day`` in ``zone``, as UTC so differences are real elapsed time."""
    return datetime.combine(day, dt_time.min, tzinfo=zone).astimezone(UTC)


def daily_bars(component, days: int = 90, now=None) -> list[dict]:
    """One bar per calendar day in the status page's timezone, oldest first.

    The last bar is "today" for page visitors; using UTC days made the bar of
    the previous date absorb today's data until 00:00 UTC.
    """
    now = now or timezone.now()
    zone = _page_zone(component.page.timezone)
    end_day = now.astimezone(zone).date()
    start_day = end_day - timedelta(days=days - 1)
    start = _local_midnight(start_day, zone)

    probe_ids = _uptime_probe_ids(component)
    # Days before a probe existed have no data rather than counting as uptime.
    created = dict(Probe.objects.filter(id__in=probe_ids).values_list("id", "created_at"))
    episodes = (
        list(
            Episode.objects.filter(probe_id__in=probe_ids, started_at__lt=now)
            .filter(Q(ended_at__isnull=True) | Q(ended_at__gt=start))
            .values_list("probe_id", "started_at", "ended_at", "maintenance_overlap_seconds")
        )
        if probe_ids
        else []
    )
    blind_spots = (
        list(
            BlindSpot.objects.filter(probe_id__in=probe_ids, started_at__lt=now)
            .filter(Q(ended_at__isnull=True) | Q(ended_at__gt=start))
            .values_list("probe_id", "started_at", "ended_at")
        )
        if probe_ids
        else []
    )

    incident_days: set[date] = set()
    from apps.incidents.models import IncidentComponent

    for started_at in IncidentComponent.objects.filter(
        component=component,
        incident__is_public=True,
        incident__started_at__gte=start,
        incident__started_at__lt=now,
    ).values_list("incident__started_at", flat=True):
        incident_days.add(started_at.astimezone(zone).date())

    bars: list[dict] = []
    for offset in range(days):
        day = start_day + timedelta(days=offset)
        day_start = _local_midnight(day, zone)
        # Next local midnight, not +24h: DST days are 23 or 25 hours long.
        day_end = min(_local_midnight(day + timedelta(days=1), zone), now)
        values: list[float] = []
        for probe_id in probe_ids:
            observed_from = max(day_start, created.get(probe_id, day_start))
            if observed_from >= day_end:
                continue
            down = 0.0
            for pid, started_at, ended_at, overlap in episodes:
                if pid != probe_id:
                    continue
                down += max(
                    0.0,
                    _clipped_seconds(started_at, ended_at, observed_from, day_end) - (overlap or 0),
                )
            blind = sum(
                _clipped_seconds(started_at, ended_at, observed_from, day_end)
                for pid, started_at, ended_at in blind_spots
                if pid == probe_id
            )
            observed = (day_end - observed_from).total_seconds() - blind
            if observed <= 0:
                continue
            values.append(max(0.0, min(1.0, 1 - down / observed)))
        value = _floor(min(values)) if values else None
        bars.append(
            {
                "date": day.isoformat(),
                "availability": {
                    "value": value,
                    "display": "—" if value is None else f"{value * 100:.3f}%",
                },
                "incidents": 1 if day in incident_days else 0,
            }
        )
    return bars


def _public_incidents(now) -> list[dict]:
    from apps.incidents.models import Incident

    recent = now - timedelta(days=INCIDENT_HISTORY_DAYS)
    incidents = (
        Incident.objects.filter(is_public=True)
        .filter(Q(resolved_at__isnull=True) | Q(resolved_at__gte=recent))
        .prefetch_related("components__component", "updates")
        .order_by("-started_at")[:20]
    )
    payload = []
    for incident in incidents:
        payload.append(
            {
                "id": incident.id,
                "title": incident.title,
                "severity": incident.severity,
                "stage": incident.stage,
                "started_at": incident.started_at.isoformat(),
                "resolved_at": (incident.resolved_at.isoformat() if incident.resolved_at else None),
                "components": [
                    {
                        "id": link.component_id,
                        "name": link.component.name,
                        "status": link.status,
                    }
                    for link in incident.components.all()
                ],
                "updates": [
                    {
                        "stage": update.stage,
                        "message": update.message,
                        "created_at": update.created_at.isoformat(),
                    }
                    for update in incident.updates.all()[:20]
                ],
            }
        )
    return payload


def _maintenances(component_probes, now) -> list[dict]:
    if not component_probes:
        return []
    probe_ids = [probe.id for probe in component_probes]
    items = []
    for maintenance in (
        Maintenance.objects.filter(probes__id__in=probe_ids, active=True)
        .distinct()
        .prefetch_related("probes__components")
    ):
        if maintenance.end_at is not None and maintenance.end_at < now:
            continue
        if maintenance.start_at is None:
            continue
        items.append(
            {
                "id": maintenance.id,
                "title": maintenance.name,
                "status": ("in_progress" if maintenance.start_at <= now else "scheduled"),
                "scheduled_from": maintenance.start_at.isoformat(),
                "scheduled_to": (maintenance.end_at.isoformat() if maintenance.end_at else None),
            }
        )
    return items[:20]


def external_dependency_status(probe) -> str:
    """Public status of an external probe.

    Third-party failures show as an outage as soon as the probe is DOWN: there
    is nothing for us to confirm, and they never become our incidents.
    """
    status = ProbeStatus(probe.status)
    if probe.paused or probe.last_heartbeat_at is None:
        return ComponentStatus.UNKNOWN
    if status == ProbeStatus.MAINTENANCE:
        return ComponentStatus.UNDER_MAINTENANCE
    if status == ProbeStatus.DOWN:
        return ComponentStatus.MAJOR_OUTAGE
    return ComponentStatus.OPERATIONAL


def _external_probe_states(probes) -> dict[int, tuple[str, datetime | None]]:
    """``{probe_id: (public status, outage start)}`` for external probes."""
    probes = list(probes)
    if not probes:
        return {}
    ids = [probe.id for probe in probes]
    open_episodes = {
        episode.probe_id: episode
        for episode in Episode.objects.filter(probe_id__in=ids, state=EpisodeState.OPEN).order_by(
            "started_at"
        )
    }
    blind = set(
        BlindSpot.objects.filter(probe_id__in=ids, ended_at__isnull=True).values_list(
            "probe_id", flat=True
        )
    )
    states = {}
    for probe in probes:
        status = ComponentStatus.UNKNOWN if probe.id in blind else external_dependency_status(probe)
        since = None
        if status == ComponentStatus.MAJOR_OUTAGE:
            episode = open_episodes.get(probe.id)
            since = episode.started_at if episode is not None else probe.last_status_change_at
        states[probe.id] = (status, since)
    return states


def _external_dependencies(components, active, external_only, derived, states, now) -> list[dict]:
    """Third-party dependencies shown separately from our own components.

    A component made only of external probes *is* a dependency: it is listed
    here under its own name instead of under system status. External probes
    inside mixed components are listed individually. ``components`` on each
    entry names the mixed components it may affect.
    """
    mixed_by_probe: dict[int, list[str]] = {}
    for component in components:
        if component.id in external_only:
            continue
        for probe in active[component.id]:
            if probe.external:
                mixed_by_probe.setdefault(probe.id, []).append(component.name)

    def entry(kind, item_id, name, status, since, probe_ids, uptime=None):
        affects = sorted({name for pid in probe_ids for name in mixed_by_probe.get(pid, [])})
        return {
            "kind": kind,
            "id": item_id,
            "name": name,
            "status": status,
            "not_our_fault": True,
            "since": since.isoformat() if since else None,
            "components": affects,
            "show_uptime": uptime is not None,
            "uptime_90d": uptime["uptime_90d"] if uptime else None,
            "daily_bars": uptime["daily_bars"] if uptime else [],
        }

    payload = []
    claimed: set[int] = set()
    for component in components:
        if component.id not in external_only:
            continue
        probe_ids = [probe.id for probe in active[component.id]]
        status, source = derived[component.id]
        if source not in {"manual", "incident"}:
            status = worst_status([states[pid][0] for pid in probe_ids])
        starts = [states[pid][1] for pid in probe_ids if states[pid][1] is not None]
        since = min(starts) if status == ComponentStatus.MAJOR_OUTAGE and starts else None
        uptime = None
        if component.show_uptime:
            uptime = {
                "uptime_90d": component_availability(component, now - timedelta(days=90), now),
                "daily_bars": daily_bars(component, 90, now),
            }
        payload.append(
            entry("component", component.id, component.name, status, since, probe_ids, uptime)
        )
        claimed.update(probe_ids)

    standalone = {
        probe.id: probe
        for component in components
        for probe in active[component.id]
        if probe.external and probe.id not in claimed
    }
    for probe in sorted(standalone.values(), key=lambda item: item.name):
        status, since = states[probe.id]
        payload.append(entry("probe", probe.id, probe.name, status, since, [probe.id]))
    return payload


def _node_payload(now) -> dict:
    node = (
        WorkerHeartbeat.objects.filter(node__startswith="probe_worker")
        .order_by("-last_seen_at")
        .first()
    )
    if node is None:
        return {"status": "down", "last_seen_at": None}
    healthy = (now - node.last_seen_at) <= timedelta(seconds=45)
    return {
        "status": "healthy" if healthy else "down",
        "last_seen_at": node.last_seen_at.isoformat(),
    }


def build_page_payload(page: Page, now=None, revision: int = 0) -> dict:
    now = now or timezone.now()
    components = list(page.components.select_related("group").prefetch_related("probes"))
    active = {
        component.id: [probe for probe in component.probes.all() if probe.archived_at is None]
        for component in components
    }
    # Components made only of third-party probes are dependencies, not our systems.
    external_only = {
        component.id
        for component in components
        if active[component.id] and all(probe.external for probe in active[component.id])
    }
    states = _external_probe_states(
        {
            probe.id: probe for probes in active.values() for probe in probes if probe.external
        }.values()
    )
    all_probes = []
    component_payload = []
    derived: dict[int, tuple[str, str]] = {}
    for component in components:
        status, source, _episode_id = derive_component_status(component, now)
        derived[component.id] = (status, source)
        all_probes.extend(active[component.id])
        if component.id in external_only:
            continue
        pending_anomaly = status == ComponentStatus.UNCONFIRMED
        public_status = status
        if status == ComponentStatus.UNCONFIRMED and not page.show_unconfirmed:
            public_status = ComponentStatus.OPERATIONAL
        entry = {
            "id": component.id,
            "name": component.name,
            "group": component.group.name if component.group else None,
            "status": public_status,
            "pending_anomaly": pending_anomaly,
            "show_uptime": component.show_uptime,
            "uptime_90d": (
                component_availability(component, now - timedelta(days=90), now)
                if component.show_uptime
                else None
            ),
            "daily_bars": (daily_bars(component, 90, now) if component.show_uptime else []),
        }
        if status == ComponentStatus.UNKNOWN:
            entry["unknown_reason"] = "probe_blind_spot"
        entry["external_issue"] = any(
            probe.external and states[probe.id][0] == ComponentStatus.MAJOR_OUTAGE
            for probe in active[component.id]
        )
        component_payload.append(entry)

    overall = (
        worst_status([ComponentStatus(entry["status"]) for entry in component_payload])
        if component_payload
        else ComponentStatus.UNKNOWN
    )

    external = _external_dependencies(components, active, external_only, derived, states, now)

    return {
        "page": {
            "slug": page.slug,
            "name": page.name,
            "description": page.description,
            "timezone": page.timezone,
            "footer_text": page.footer_text,
            "allow_subscriptions": page.allow_subscriptions,
        },
        "revision": revision,
        "generated_at": now.isoformat(),
        "stale_after_seconds": settings.AXOLOTL["SNAPSHOT_STALE_SECONDS"],
        "stale": False,
        "overall_status": overall,
        "node": _node_payload(now),
        "components": component_payload,
        "external_dependencies": external,
        "incidents": _public_incidents(now),
        "maintenances": _maintenances(all_probes, now),
    }


def _snapshot_path(slug: str) -> Path:
    return Path(settings.AXOLOTL["DATA_DIR"]) / "snapshots" / f"{slug}.json"


def read_snapshot_file(slug: str) -> dict | None:
    path = _snapshot_path(slug)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_snapshot_file(slug: str, payload: dict) -> None:
    path = _snapshot_path(slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(payload, default=str), encoding="utf-8")
    os.replace(temp, path)


def generate_snapshots(now=None) -> int:
    """Refresh status history, cached snapshots and public files."""
    now = now or timezone.now()
    generated = 0
    for page in Page.objects.all():
        try:
            for component in page.components.select_related("group"):
                status, source, episode_id = derive_component_status(component, now)
                record_component_status(component, status, source, now, episode_id=episode_id)

            previous = Snapshot.objects.filter(page=page).first()
            revision = (previous.revision + 1) if previous else 1
            payload = build_page_payload(page, now, revision=revision)
            checksum = hashlib.sha256(
                json.dumps(payload, sort_keys=True, default=str).encode()
            ).hexdigest()
            Snapshot.objects.update_or_create(
                page=page,
                defaults={
                    "revision": revision,
                    "generated_at": now,
                    "payload": payload,
                    "checksum": checksum,
                    "last_attempt_at": now,
                    "last_attempt_error": "",
                },
            )
            if page.visibility == Visibility.PUBLIC:
                _write_snapshot_file(page.slug, payload)
            generated += 1
        except Exception as exc:
            Snapshot.objects.update_or_create(
                page=page,
                defaults={
                    "generated_at": now,
                    "last_attempt_at": now,
                    "last_attempt_error": str(exc)[:2000],
                },
            )
    return generated
