"""Unmanaged model for the partitioned heartbeat table.

The physical table is created by migration 0001 with explicit ``RunSQL`` so
that partition and index definitions stay under our control.
"""

from django.db import models

from apps.probes.enums import ErrorClass, Status


class Heartbeat(models.Model):
    id = models.BigAutoField(primary_key=True)
    probe_id = models.BigIntegerField()
    checked_at = models.DateTimeField()
    status = models.SmallIntegerField(choices=Status.choices)
    important = models.BooleanField(default=False)
    msg = models.TextField(blank=True, default="")
    latency_ms = models.IntegerField(null=True, blank=True)
    dns_ms = models.IntegerField(null=True, blank=True)
    tcp_ms = models.IntegerField(null=True, blank=True)
    tls_ms = models.IntegerField(null=True, blank=True)
    ttfb_ms = models.IntegerField(null=True, blank=True)
    http_status = models.IntegerField(null=True, blank=True)
    error_class = models.CharField(
        max_length=32, choices=ErrorClass.choices, default=ErrorClass.NONE
    )
    retries = models.PositiveSmallIntegerField(default=0)
    confirmation_count = models.PositiveSmallIntegerField(default=0)
    recovery_count = models.PositiveSmallIntegerField(default=0)
    probe_node = models.CharField(max_length=64, default="local")
    script_version = models.PositiveIntegerField(null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True)
    artifact_ref = models.JSONField(null=True, blank=True)
    duration = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "heartbeats_heartbeat"
        ordering = ["-checked_at", "-id"]

    def __str__(self) -> str:
        return f"heartbeat {self.pk} probe {self.probe_id}"


class RetentionConfig(models.Model):
    """Singleton retention settings editable from the admin API."""

    singleton = models.PositiveSmallIntegerField(primary_key=True, default=1)
    heartbeat_days = models.PositiveIntegerField(default=30)
    rollup_minute_days = models.PositiveIntegerField(default=2)
    rollup_hour_days = models.PositiveIntegerField(default=90)
    rollup_day_days = models.PositiveIntegerField(default=730)
    artifact_days = models.PositiveIntegerField(default=90)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "heartbeats_retention_config"

    def __str__(self) -> str:
        return f"retention(heartbeat={self.heartbeat_days}d)"

    @classmethod
    def load(cls):
        from django.conf import settings

        config = settings.AXOLOTL
        instance, _created = cls.objects.get_or_create(
            pk=1,
            defaults={
                "heartbeat_days": config["HEARTBEAT_RETENTION_DAYS"],
                "rollup_minute_days": config["ROLLUP_MINUTE_RETENTION_DAYS"],
                "rollup_hour_days": config["ROLLUP_HOUR_RETENTION_DAYS"],
                "rollup_day_days": config["ROLLUP_DAY_RETENTION_DAYS"],
            },
        )
        return instance


class CleanupLog(models.Model):
    """Audit trail for retention runs, visible in the admin UI."""

    class Status(models.TextChoices):
        SUCCESS = "success", "success"
        FAILED = "failed", "failed"

    kind = models.CharField(max_length=32, default="daily")
    status = models.CharField(max_length=16, choices=Status.choices)
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField()
    duration_ms = models.IntegerField(default=0)
    range_from = models.DateTimeField(null=True, blank=True)
    range_to = models.DateTimeField(null=True, blank=True)
    rows_affected = models.BigIntegerField(default=0)
    partitions_dropped = models.JSONField(default=list, blank=True)
    partitions_skipped = models.JSONField(default=list, blank=True)
    error = models.TextField(blank=True, default="")
    triggered_by = models.CharField(max_length=16, default="schedule")

    class Meta:
        db_table = "heartbeats_cleanup_log"
        ordering = ["-started_at"]

    def __str__(self) -> str:
        return f"cleanup {self.started_at} ({self.status})"
