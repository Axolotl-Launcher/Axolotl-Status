"""Automatic escalation of confirmed episodes into incidents."""

import logging

from django.db.models import Q

from apps.incidents.models import (
    AutoEscalationRule,
    Incident,
    IncidentEpisode,
    IncidentUpdate,
    Severity,
)

logger = logging.getLogger(__name__)

_SEVERITY_RANK = {
    Severity.LOW: 1,
    Severity.MEDIUM: 2,
    Severity.HIGH: 3,
    Severity.CRITICAL: 4,
}


def _matches(condition: dict, episode) -> bool:
    if not condition:
        return True
    error_classes = condition.get("error_class")
    if error_classes:
        wanted = {error_classes} if isinstance(error_classes, str) else set(error_classes)
        if episode.cause_error_class not in wanted:
            return False
    if "flapping" in condition and bool(condition["flapping"]) != episode.flapping:
        return False
    return True


def maybe_auto_escalate(probe, episode):
    """Create an incident when an enabled rule matches a freshly opened episode."""
    if probe.external:
        # Third-party outages are not our incidents; they surface as external dependencies.
        return None
    if episode.incident_id:
        existing = Incident.objects.filter(pk=episode.incident_id).first()
        if existing is not None and existing.resolved_at is None:
            return existing

    rules = AutoEscalationRule.objects.filter(enabled=True).filter(
        Q(probe__isnull=True) | Q(probe_id=probe.id)
    )
    matching = [rule for rule in rules if _matches(rule.condition or {}, episode)]
    if not matching:
        return None

    rule = max(matching, key=lambda item: _SEVERITY_RANK.get(item.severity, 0))
    incident = Incident.objects.create(
        title=f"{probe.name} is down",
        summary=(
            f"Automatically escalated from episode {episode.id} ({episode.cause_error_class})."
        ),
        severity=rule.severity,
        started_at=episode.started_at,
        detected_at=episode.state_changed_at,
    )
    IncidentEpisode.objects.get_or_create(incident=incident, episode=episode)
    episode.incident = incident
    episode.save(update_fields=["incident", "updated_at"])
    IncidentUpdate.objects.create(
        incident=incident,
        stage="investigating",
        message=f"Incident created by auto-escalation rule {rule.name!r}.",
    )
    logger.warning(
        "Auto-escalated probe %s into incident %s via rule %s",
        probe.id,
        incident.id,
        rule.id,
    )
    return incident
