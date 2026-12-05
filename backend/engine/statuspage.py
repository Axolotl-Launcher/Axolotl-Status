"""Status page derivation and snapshot generation."""

import hashlib
import json
import math
import os
from datetime import UTC, date, datetime, timedelta
from datetime import time as dt_time
from pathlib import Path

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


def _internal_probe_ids(component) -> list[int]:
    return list(
        component.probes.filter(archived_at__isnull=True, external=False).values_list(
            "id", flat=True
        )
    )


def component_availability(component, start, end) -> dict:
    probe_ids = _internal_probe_ids(component)
    if not probe_ids:
        return {"value": None, "display": "—"}
    entries = availability_for_probes(probe_ids, start, end)
    values = [item["value"] for item in entries.values() if item["value"] is not None]
    if not values:
        return {"value": None, "display": "—"}
    worst = min(values)
    return {"value": worst, "display": f"{worst * 100:.3f}%"}


def daily_bars(component, days: int = 90, now=None) -> list[dict]:
    now = now or timezone.now()
    end_day = now.astimezone(UTC).date()
    start_day = end_day - timedelta(days=days - 1)
    start = datetime.combine(start_day, dt_time.min, tzinfo=UTC)

    probe_ids = _internal_probe_ids(component)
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
        incident_days.add(started_at.date())

    bars: list[dict] = []
    for offset in range(days):
        day = start_day + timedelta(days=offset)
        day_start = datetime.combine(day, dt_time.min, tzinfo=UTC)
        day_end = min(day_start + timedelta(days=1), now)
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


def _external_dependencies(components) -> list[dict]:
    by_probe: dict[int, dict] = {}
    for component in components:
        for probe in component.probes.all():
            if not probe.external or probe.archived_at is not None:
                continue
            entry = by_probe.setdefault(probe.id, {"probe": probe, "components": []})
            entry["components"].append(component.name)
    if not by_probe:
        return []

    open_episodes = {
        episode.probe_id: episode
        for episode in Episode.objects.filter(
            probe_id__in=list(by_probe), state=EpisodeState.OPEN
        ).order_by("started_at")
    }
    blind = set(
        BlindSpot.objects.filter(probe_id__in=list(by_probe), ended_at__isnull=True).values_list(
            "probe_id", flat=True
        )
    )
    payload = []
    for probe_id, entry in by_probe.items():
        probe = entry["probe"]
        episode = open_episodes.get(probe_id)
        status = ComponentStatus.UNKNOWN if probe_id in blind else external_dependency_status(probe)
        since = None
        if status == ComponentStatus.MAJOR_OUTAGE:
            since = episode.started_at if episode is not None else probe.last_status_change_at
        payload.append(
            {
                "id": probe.id,
                "name": probe.name,
                "status": status,
                "not_our_fault": True,
                "since": since.isoformat() if since else None,
                "components": entry["components"],
            }
        )
    payload.sort(key=lambda item: item["name"])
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
    all_probes = []
    component_payload = []
    for component in components:
        status, _source, _episode_id = derive_component_status(component, now)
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
        component_payload.append(entry)
        all_probes.extend(component.probes.filter(archived_at__isnull=True))

    overall = (
        worst_status([ComponentStatus(entry["status"]) for entry in component_payload])
        if component_payload
        else ComponentStatus.UNKNOWN
    )

    external = _external_dependencies(components)
    down_dependencies = {
        dependency["id"]
        for dependency in external
        if dependency["status"] == ComponentStatus.MAJOR_OUTAGE
    }
    for component, entry in zip(components, component_payload, strict=True):
        entry["external_issue"] = any(
            probe.id in down_dependencies for probe in component.probes.all()
        )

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
