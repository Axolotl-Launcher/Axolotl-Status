"""Incidents, timelines, impact and follow-up tasks."""

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.statuspage.enums import PUBLIC_STATUS_CHOICES, ComponentStatus


class Severity(models.TextChoices):
    LOW = "Low", "Low"
    MEDIUM = "Medium", "Medium"
    HIGH = "High", "High"
    CRITICAL = "Critical", "Critical"


class Stage(models.TextChoices):
    INVESTIGATING = "investigating", "investigating"
    IDENTIFIED = "identified", "identified"
    MONITORING = "monitoring", "monitoring"
    RESOLVED = "resolved", "resolved"


class Incident(models.Model):
    title = models.CharField(max_length=200)
    summary = models.TextField(blank=True, default="")
    severity = models.CharField(max_length=16, choices=Severity.choices, default=Severity.MEDIUM)
    stage = models.CharField(max_length=16, choices=Stage.choices, default=Stage.INVESTIGATING)
    impact = models.TextField(blank=True, default="")
    started_at = models.DateTimeField(default=timezone.now)
    detected_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    is_public = models.BooleanField(default=False)
    published_at = models.DateTimeField(null=True, blank=True)
    postmortem = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_incidents",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "incidents_incident"
        ordering = ["-started_at"]

    def __str__(self) -> str:
        return self.title


class IncidentUpdate(models.Model):
    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="updates")
    stage = models.CharField(max_length=16, choices=Stage.choices)
    message = models.TextField()
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="incident_updates",
    )
    notify_subscribers = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "incidents_incident_update"
        ordering = ["created_at"]

    def __str__(self) -> str:
        return f"update {self.pk} of incident {self.incident_id}"


class IncidentComponent(models.Model):
    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="components")
    component = models.ForeignKey(
        "statuspage.Component",
        on_delete=models.CASCADE,
        related_name="incident_links",
    )
    status = models.CharField(max_length=32, choices=PUBLIC_STATUS_CHOICES)
    set_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "incidents_incident_component"
        constraints = [
            models.UniqueConstraint(
                fields=["incident", "component"], name="incident_component_unique"
            )
        ]

    def __str__(self) -> str:
        return f"incident {self.incident_id} -> component {self.component_id}"


class IncidentEpisode(models.Model):
    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="episodes")
    episode = models.ForeignKey(
        "probes.Episode",
        on_delete=models.CASCADE,
        related_name="incident_links",
    )

    class Meta:
        db_table = "incidents_incident_episode"
        constraints = [
            models.UniqueConstraint(fields=["incident", "episode"], name="incident_episode_unique")
        ]

    def __str__(self) -> str:
        return f"incident {self.incident_id} -> episode {self.episode_id}"


class IncidentRole(models.Model):
    class Role(models.TextChoices):
        COMMANDER = "commander", "commander"
        COMMS = "comms", "comms"
        OPS = "ops", "ops"

    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="roles")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="incident_roles"
    )
    role = models.CharField(max_length=16, choices=Role.choices)

    class Meta:
        db_table = "incidents_incident_role"
        constraints = [
            models.UniqueConstraint(
                fields=["incident", "user", "role"], name="incident_role_unique"
            )
        ]

    def __str__(self) -> str:
        return f"incident {self.incident_id}: {self.role}"


class IncidentTask(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "open"
        DONE = "done", "done"

    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="tasks")
    title = models.CharField(max_length=255)
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="incident_tasks",
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN)
    due_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "incidents_task"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.title


class AutoEscalationRule(models.Model):
    name = models.CharField(max_length=128)
    probe = models.ForeignKey(
        "probes.Probe",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="auto_escalation_rules",
    )
    condition = models.JSONField(default=dict, blank=True)
    severity = models.CharField(max_length=16, choices=Severity.choices, default=Severity.MEDIUM)
    enabled = models.BooleanField(default=False)

    class Meta:
        db_table = "incidents_auto_escalation_rule"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


DEFAULT_COMPONENT_STATUS = ComponentStatus.DEGRADED_PERFORMANCE
